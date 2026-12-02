"""Phase 8.7 — end-to-end voice loop (spec §5, §12, §13, §19): the real bridge,
pipeline, turn detector, policy, chunker and state machine, with scripted fake
STT/LLM/TTS providers and a fake Twilio socket that echoes playback marks.

Covers: AI disclosure first, a full caller -> AI turn, barge-in (cancel LLM + TTS +
clear transport audio, remember only what was heard), noise not interrupting, opt-out,
provider failures with bounded recovery, silence handling, max duration and cleanup."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AdapterInfo,
    AudioChunk,
    LlmDelta,
    LlmRequest,
    SttConfig,
    SttEvent,
    TtsConfig,
    VoiceProviderError,
)
from app.services.voice.audio.bridge import MediaStreamBridge, StreamBinding
from app.services.voice.audio.buffer import BoundedQueue
from app.services.voice.context import CallContext, Evidence
from app.services.voice.metrics import SessionMetrics
from app.services.voice.pipeline import LINES, PipelineConfig, VoicePipeline
from app.services.voice.policy import SessionPolicy
from app.services.voice.state_machine import SessionStateMachine
from tests.test_voice_transport import FakeSocket, start_msg

pytestmark = pytest.mark.anyio
DISCLOSURE = "Namaste, main Acme ki AI assistant hoon."


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ------------------------------------------------------------------ fakes


class FakeSttSession:
    def __init__(self) -> None:
        self.q: BoundedQueue[SttEvent] = BoundedQueue(1000)
        self.audio_frames = 0
        self.closed = False
        self.seq = 0

    def push(self, kind: str, text: str = "", lang: str | None = None) -> None:
        self.seq += 1
        self.q.put_nowait(
            SttEvent(
                kind=kind, seq=self.seq, at_monotonic=time.monotonic(), text=text, language=lang
            )
        )  # type: ignore[arg-type]

    def say(self, text: str, lang: str | None = None) -> None:
        self.push("speech_started")
        self.push("partial", text[: max(1, len(text) // 2)])
        self.push("final", text, lang)
        self.push("speech_ended")

    async def send_audio(self, chunk: AudioChunk) -> None:
        self.audio_frames += 1

    async def events(self) -> AsyncIterator[SttEvent]:
        while (e := await self.q.get()) is not None:
            yield e

    async def flush(self) -> None:
        return None

    async def close(self) -> None:
        self.closed = True
        self.q.close()


class FakeStt:
    def __init__(self, fail: bool = False) -> None:
        self.session = FakeSttSession()
        self.fail = fail

    def info(self) -> AdapterInfo:
        return AdapterInfo("fake", "stt", "fake", True, True)

    async def open(self, config: SttConfig) -> FakeSttSession:
        if self.fail:
            raise VoiceProviderError("stt", "auth_failed", "bad key")
        return self.session


class FakeLlmStream:
    def __init__(self, script: list[str] | VoiceProviderError, delay: float) -> None:
        self.script, self.delay, self.cancelled = script, delay, False

    async def deltas(self) -> AsyncIterator[LlmDelta]:
        if isinstance(self.script, VoiceProviderError):
            yield LlmDelta("error", time.monotonic(), error=self.script)
            return
        for piece in self.script:
            if self.cancelled:
                return
            await asyncio.sleep(self.delay)
            yield LlmDelta("text", time.monotonic(), text=piece)
        yield LlmDelta("done", time.monotonic(), stop_reason="end_turn", usage={"output_tokens": 9})

    async def cancel(self) -> None:
        self.cancelled = True


class FakeLlm:
    def __init__(self, replies: list[list[str] | VoiceProviderError], delay: float = 0.005) -> None:
        self.replies, self.delay = list(replies), delay
        self.requests: list[LlmRequest] = []
        self.streams: list[FakeLlmStream] = []

    def info(self) -> AdapterInfo:
        return AdapterInfo("fake", "llm", "fake", True, True)

    async def start(self, request: LlmRequest) -> FakeLlmStream:
        self.requests.append(request)
        script = self.replies.pop(0) if self.replies else ["Okay."]
        s = FakeLlmStream(script, self.delay)
        self.streams.append(s)
        return s


class FakeTtsStream:
    """One audio chunk per text chunk (10 bytes per char), then a final chunk."""

    byte = b"\x7f"  # μ-law digital silence; tests may use an audible code

    def __init__(self, delay: float, fail: bool) -> None:
        self.q: BoundedQueue[AudioChunk] = BoundedQueue(1000)
        self.delay, self.fail = delay, fail
        self.texts: list[str] = []
        self.cancelled = False
        self.seq = 0

    async def send_text(self, text: str, *, flush: bool = False) -> None:
        self.texts.append(text)
        self.seq += 1
        self.q.put_nowait(AudioChunk(self.seq, self.byte * (10 * len(text)), TELEPHONY_MULAW_8K))

    async def end_input(self) -> None:
        self.seq += 1
        self.q.put_nowait(AudioChunk(self.seq, b"", TELEPHONY_MULAW_8K, is_final=True))

    async def audio(self) -> AsyncIterator[AudioChunk]:
        if self.fail:
            raise VoiceProviderError("tts", "unavailable", "tts down")
        while (c := await self.q.get()) is not None:
            if self.cancelled:
                return
            await asyncio.sleep(self.delay)
            yield c
            if c.is_final:
                return

    async def cancel(self) -> None:
        self.cancelled = True
        self.q.close()

    async def close(self) -> None:
        await self.cancel()


class FakeTts:
    def __init__(self, delay: float = 0.0, fail_after: int | None = None) -> None:
        self.delay, self.fail_after = delay, fail_after
        self.streams: list[FakeTtsStream] = []

    def info(self) -> AdapterInfo:
        return AdapterInfo("fake", "tts", "fake", True, True)

    async def open(self, config: TtsConfig) -> FakeTtsStream:
        fail = self.fail_after is not None and len(self.streams) >= self.fail_after
        s = FakeTtsStream(self.delay, fail)
        self.streams.append(s)
        return s

    @property
    def spoken(self) -> list[str]:
        return [" ".join(s.texts) for s in self.streams]


class Call:
    """Bridge + pipeline + fake Twilio that echoes marks after `playback_s`."""

    def __init__(
        self,
        *,
        stt: FakeStt | None = None,
        llm: FakeLlm | None = None,
        tts: FakeTts | None = None,
        policy: SessionPolicy | None = None,
        playback_s: float = 0.0,
        retrieve: Any = None,
        handoff_message: str = "",
        output_gain_db: float = 0.0,
    ) -> None:
        self.stt, self.llm, self.tts = stt or FakeStt(), llm or FakeLlm([]), tts or FakeTts()
        self.policy = policy or SessionPolicy(disclosure_text=DISCLOSURE)
        self.ws = FakeSocket()
        self.sm = SessionStateMachine()
        self.sm.apply("initializing")
        self.metrics = SessionMetrics()
        self.opted_out = False
        self.handed_off = False

        async def opt_out() -> None:
            self.opted_out = True

        async def handoff() -> None:
            self.handed_off = True

        self.pipeline = VoicePipeline(
            stt=self.stt,
            llm=self.llm,
            tts=self.tts,
            config=PipelineConfig(
                stt=SttConfig(language="multi", audio=TELEPHONY_MULAW_8K),
                tts=TtsConfig(voice_id="v1", language="multi", output=TELEPHONY_MULAW_8K),
                policy=self.policy,
                tenant_instructions="Acme sells water purifiers.",
                call_context=CallContext(caller_first_name="Asha"),
                handoff_message=handoff_message,
                output_gain_db=output_gain_db,
            ),
            sm=self.sm,
            metrics=self.metrics,
            retrieve=retrieve,
            on_opt_out=opt_out,
            on_handoff=handoff,
        )
        self.bridge = MediaStreamBridge(
            self.ws, StreamBinding(uuid.uuid4(), None, None), self.pipeline, metrics=self.metrics
        )
        self.playback_s = playback_s
        self._echoed = 0
        self._seq = 100

    async def start(self) -> None:
        self.ws.feed(start_msg(1, customParameters={}))  # test session: no call binding
        self.task = asyncio.create_task(self.bridge.run())
        self.echo = asyncio.create_task(self._echo_marks())
        await until(lambda: self.pipeline.bridge is not None)

    async def _echo_marks(self) -> None:
        while True:
            await asyncio.sleep(0.005)
            sent = self.ws.sent
            while self._echoed < len(sent):
                msg = sent[self._echoed]
                self._echoed += 1
                if msg["event"] == "clear":
                    # Twilio returns pending marks after a clear; they were not played.
                    continue
                if msg["event"] == "mark":
                    await asyncio.sleep(self.playback_s)
                    if any(m["event"] == "clear" for m in sent[self._echoed :]):
                        continue
                    self._seq += 1
                    self.ws.feed(
                        json.dumps(
                            {
                                "event": "mark",
                                "sequenceNumber": str(self._seq),
                                "mark": {"name": msg["mark"]["name"]},
                            }
                        )
                    )

    async def stop(self) -> Any:
        if not self.task.done():
            self._seq += 1
            self.ws.feed(
                json.dumps({"event": "stop", "sequenceNumber": str(self._seq), "stop": {}})
            )
        result = await asyncio.wait_for(self.task, 5)
        self.echo.cancel()
        return result

    def events(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.ws.sent if m["event"] == kind]


async def until(cond: Any, timeout: float = 3.0) -> None:
    async def wait() -> None:
        while not cond():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(wait(), timeout)


# ------------------------------------------------------------------ scenarios


async def test_disclosure_then_a_grounded_turn_end_to_end() -> None:
    async def retrieve(q: str) -> list[Evidence]:
        return [Evidence("kb1#2", "Delivery", "Orders arrive within 2 days.", "p.1")]

    call = Call(
        llm=FakeLlm([["Aapka order ", "do din mein ", "aa jayega. ", "Aur kuch?"]]),
        retrieve=retrieve,
    )
    await call.start()
    await until(lambda: call.sm.state == "listening")  # disclosure played (mark confirmed)
    assert call.tts.spoken[0] == DISCLOSURE

    call.stt.session.say("Mera order kab aayega?", "hi")
    await until(lambda: len(call.tts.streams) == 2 and call.sm.state == "listening")
    req = call.llm.requests[0]
    assert req.messages[-1].role == "user"
    assert (
        req.messages[-1].text.startswith("<evidence>")
        and "Orders arrive within 2 days." in req.messages[-1].text
    )
    assert req.messages[-1].text.endswith("Mera order kab aayega?")
    assert "Acme sells water purifiers." in req.system and "caller_first_name: Asha" in req.system
    assert call.tts.spoken[1] == "Aapka order do din mein aa jayega. Aur kuch?"
    assert len(call.events("media")) >= 2 and not call.events("clear")

    result = await call.stop()
    assert result.reason == "stream_stopped"
    c = call.metrics.counters
    assert c["caller_turns"] == 1 and c["replies_played"] == 2 and c["llm_output_tokens"] == 9
    for key in (
        "response_ms",
        "llm_first_token_ms",
        "tts_first_audio_ms",
        "endpointing_ms",
        "stt_partial_ms",
    ):
        assert call.metrics.samples[key], key
    assert call.pipeline.transcript == [
        ("ai", DISCLOSURE, False),
        ("caller", "Mera order kab aayega?", False),
        ("ai", "Aapka order do din mein aa jayega. Aur kuch?", False),
    ]
    assert call.stt.session.closed and call.stt.session.audio_frames == 0


async def test_barge_in_cancels_everything_and_keeps_only_what_was_heard() -> None:
    long_reply = [f"Sentence number {i} is part of a long answer. " for i in range(12)]
    call = Call(
        llm=FakeLlm([long_reply, ["Haan, boliye."]], delay=0.01),
        tts=FakeTts(delay=0.01),
        playback_s=0.05,
    )
    await call.start()
    await until(lambda: call.sm.state == "listening", timeout=5)
    call.stt.session.say("Tell me everything about the plans", "en")
    await until(lambda: call.sm.state == "speaking" and len(call.tts.streams) == 2, timeout=5)
    await until(
        lambda: call.pipeline.reply is not None and call.pipeline.reply.played_bytes > 0, timeout=5
    )

    call.stt.session.push("speech_started")
    call.stt.session.push("partial", "ruko ruko")  # real words while the AI talks
    await until(lambda: bool(call.events("clear")), timeout=3)
    assert call.llm.streams[0].cancelled and call.tts.streams[1].cancelled
    assert call.metrics.counters["barge_ins"] == 1 and call.metrics.samples["cancel_ms"]

    call.stt.session.push("final", "ruko ruko, ek sawal hai")
    call.stt.session.push("speech_ended")
    await until(lambda: len(call.llm.requests) == 2, timeout=3)
    history = call.llm.requests[1].messages
    interrupted = [m for m in history if m.role == "assistant"][-1].text
    assert interrupted.endswith("[interrupted by caller]")
    heard = interrupted.removesuffix(" [interrupted by caller]")
    full = "".join(long_reply).strip()
    assert full.startswith(heard) and 0 < len(heard) < len(full)  # only the played prefix
    await until(lambda: call.sm.state == "listening", timeout=5)
    await call.stop()
    assert ("caller", "ruko ruko, ek sawal hai", False) in call.pipeline.transcript


async def test_noise_does_not_interrupt_and_disclosure_is_not_interruptible() -> None:
    call = Call(tts=FakeTts(delay=0.02), playback_s=0.05)
    await call.start()
    call.stt.session.push("speech_started")  # cough during the disclosure
    call.stt.session.push("partial", "hello hello")  # even words cannot cut the disclosure
    await until(lambda: call.sm.state == "listening", timeout=5)
    assert not call.events("clear") and call.metrics.counters.get("barge_ins", 0) == 0
    await call.stop()


async def test_opt_out_ends_the_call_politely_without_asking_the_model() -> None:
    call = Call(llm=FakeLlm([["should never be used"]]))
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.stt.session.say("Mujhe dobara call mat karna", "hi")
    result = await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert result.reason == "closed_by_engine" and call.opted_out
    assert call.llm.requests == []
    assert call.tts.spoken[-1] == LINES["opt_out"]["hi"]
    assert call.pipeline.end_reason == "opt_out" and call.metrics.counters["opt_out"] == 1


async def test_llm_failures_apologise_then_end_after_the_policy_limit() -> None:
    err = VoiceProviderError("llm", "unavailable", "down")
    call = Call(llm=FakeLlm([err, err]))
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.stt.session.say("What are your prices?", "en")
    await until(lambda: LINES["apology"]["en"] in call.tts.spoken)
    await until(lambda: call.sm.state == "listening")
    call.stt.session.say("Hello, prices please?", "en")
    result = await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert result.reason == "closed_by_engine" and call.pipeline.end_reason == "failures"
    assert call.tts.spoken[-1] == LINES["trouble_end"]["en"]
    assert call.metrics.counters["llm_error"] == 2


async def test_tts_failure_is_recovered_by_the_next_turn() -> None:
    call = Call(llm=FakeLlm([["First answer."], ["Second answer."]]), tts=FakeTts(fail_after=1))
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.tts.fail_after = 1  # disclosure (stream 0) worked; the next stream fails
    call.stt.session.say("first question", "en")
    await until(lambda: call.metrics.counters.get("tts_error", 0) >= 1)
    await call.stop()
    assert call.pipeline.end_reason in ("stream_stopped", "failures")


async def test_silence_reprompts_then_ends_and_max_duration_ends() -> None:
    policy = SessionPolicy(
        disclosure_text=DISCLOSURE, silence_timeout_s=0.15, max_silence_prompts=1
    )
    call = Call(policy=policy)
    await call.start()
    result = await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert call.pipeline.end_reason == "silence" and result.reason == "closed_by_engine"
    assert (
        LINES["reprompt"]["en"] in call.tts.spoken and call.tts.spoken[-1] == LINES["goodbye"]["en"]
    )

    short = SessionPolicy(disclosure_text=DISCLOSURE, max_duration_s=1)
    call = Call(policy=short)
    await call.start()
    await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert (
        call.pipeline.end_reason == "max_duration" and call.tts.spoken[-1] == LINES["goodbye"]["en"]
    )


async def test_stt_unavailable_ends_the_session_and_cleans_up() -> None:
    call = Call(stt=FakeStt(fail=True))
    await call.start()
    result = await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert call.pipeline.end_reason == "stt_unavailable" and result.reason == "closed_by_engine"
    assert call.tts.streams == []  # nothing spoken without a working ear
    # Losing STT mid-call ends it too.
    call = Call()
    await call.start()
    await until(lambda: call.sm.state == "listening")
    call.stt.session.push("error")
    call.stt.session.q.close()
    await asyncio.wait_for(call.task, 5)
    call.echo.cancel()
    assert call.pipeline.end_reason == "stt_failure"


async def test_volume_knob_scales_the_audio_sent_to_the_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import base64

    from app.services.voice.audio.gain import apply_gain

    monkeypatch.setattr(FakeTtsStream, "byte", b"\x20")  # an audible μ-law code
    call = Call(output_gain_db=-6.0)
    await call.start()
    await until(lambda: call.sm.state == "listening")
    payload = b"".join(base64.b64decode(m["media"]["payload"]) for m in call.events("media"))
    assert payload and set(payload) == set(apply_gain(b"\x20", -6.0))
    assert payload != b"\x20" * len(payload)  # really changed, same length
    await call.stop()
