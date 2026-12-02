"""End-to-end voice loop with barge-in (Phase 8.7, spec §5, §12, §13, §19), ADR-801.

`VoicePipeline` is the bridge's `AudioSink`. Per call it owns one STT stream and, per AI
reply, one LLM stream + one TTS stream:

    caller audio ─► STT ─► TurnDetector ──turn──► [opt-out?] ─► LLM ─► chunker ─► TTS ─► bridge
                              └──barge-in──► cancel LLM + TTS + clear transport audio

- Opening line is the policy's AI disclosure (spoken before anything else).
- Fixed system lines (re-prompt, apology, goodbye) are deterministic text, not LLM output.
- "Played" is measured from transport marks; an interrupted reply is remembered only up
  to the audio the caller actually heard (estimated from confirmed playback bytes).
- Every failure path is bounded: STT loss ends the call; LLM/TTS failures apologise and
  retry on the next turn until `max_consecutive_failures`, then end politely.
- The policy (duration, silence, opt-out, reply length, tool allowlist) is applied here,
  outside the model.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Final

from app.services.voice import metrics as m
from app.services.voice.adapters.base import (
    AudioChunk,
    LlmAdapter,
    SttAdapter,
    SttConfig,
    TtsAdapter,
    TtsConfig,
    VoiceProviderError,
)
from app.services.voice.audio.bridge import MediaStreamBridge
from app.services.voice.audio.gain import apply_gain
from app.services.voice.context import CallContext, Evidence, build_request, build_system
from app.services.voice.conversation import Conversation
from app.services.voice.policy import (
    SessionPolicy,
    check_tool_call,
    detect_human_request,
    detect_opt_out,
    termination_reason,
)
from app.services.voice.response_coordinator import SpeechChunker
from app.services.voice.state_machine import SessionStateMachine
from app.services.voice.turn_detector import (
    BargeIn,
    Silence,
    TurnComplete,
    TurnConfig,
    TurnDetector,
)

logger = logging.getLogger("kvl.voice")

TICK_S: Final = 0.05
UNINTERRUPTIBLE: Final = frozenset({"disclosure", "opt_out", "goodbye", "trouble_end"})
GOODBYE_PLAY_TIMEOUT_S: Final = 15.0
_DEVANAGARI: Final = re.compile(r"[ऀ-ॿ]")
_HINGLISH_HINTS: Final = re.compile(
    r"\b(hai|haan|nahi|kya|aap|mujhe|mera|kaise|kab|theek|thik|ji|accha|acha)\b", re.I
)

LINES: Final = {
    "reprompt": {
        "en": "Are you still there?",
        "hi": "Kya aap line par hain?",
    },
    "apology": {
        "en": "Sorry, I had trouble with that. Could you say it again?",
        "hi": "Maaf kijiye, mujhe thodi dikkat hui. Kya aap dobara bol sakte hain?",
    },
    "opt_out": {
        "en": "Understood. We will not call you again. Goodbye.",
        "hi": "Theek hai, hum aapko dobara call nahi karenge. Dhanyavaad.",
    },
    "goodbye": {
        "en": "Thank you for your time. Goodbye.",
        "hi": "Aapke samay ke liye dhanyavaad. Namaste.",
    },
    "trouble_end": {
        "en": "Sorry, we are having technical trouble. We will get back to you. Goodbye.",
        "hi": "Maaf kijiye, abhi technical dikkat hai. Hum aapse baad mein sampark karenge.",
    },
}

Retriever = Callable[[str], Awaitable[list[Evidence]]]


def line_language(text: str, detected: str | None) -> str:
    if detected and detected.startswith("hi"):
        return "hi"
    if _DEVANAGARI.search(text) or _HINGLISH_HINTS.search(text):
        return "hi"
    return "en"


@dataclass
class PipelineConfig:
    stt: SttConfig
    tts: TtsConfig
    policy: SessionPolicy
    tenant_instructions: str = ""
    call_context: CallContext = field(default_factory=CallContext)
    turn: TurnConfig = field(default_factory=TurnConfig)
    llm_timeout_s: float = 10.0
    default_line_language: str = "en"
    handoff_message: str = ""  # Phase 10 agent handoff; empty = not configured
    output_gain_db: float = 0.0  # Phase 11 device "Volume" knob, applied to μ-law output


@dataclass
class Reply:
    n: int
    kind: str  # "llm" or a LINES key
    text_sent: str = ""
    audio_bytes: int = 0
    played_bytes: int = 0
    marks: dict[str, int] = field(default_factory=dict)  # mark -> cumulative bytes
    done_mark: str | None = None
    first_text_at: float | None = None
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    cancelled: bool = False
    llm: Any = None
    tts: Any = None
    task: asyncio.Task[None] | None = None
    chunker: SpeechChunker | None = None


class VoicePipeline:
    def __init__(
        self,
        *,
        stt: SttAdapter,
        llm: LlmAdapter,
        tts: TtsAdapter,
        config: PipelineConfig,
        sm: SessionStateMachine,
        metrics: m.SessionMetrics,
        retrieve: Retriever | None = None,
        on_opt_out: Callable[[], Awaitable[None]] | None = None,
        on_handoff: Callable[[], Awaitable[None]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.stt_adapter, self.llm_adapter, self.tts_adapter = stt, llm, tts
        self.config, self.sm, self.metrics = config, sm, metrics
        self.retrieve, self.on_opt_out, self.clock = retrieve, on_opt_out, clock
        self.on_handoff = on_handoff
        self.policy = config.policy
        # Silence handling follows the session policy, not a separate setting.
        self.detector = TurnDetector(
            dataclasses.replace(config.turn, silence_timeout_s=config.policy.silence_timeout_s)
        )
        self.conversation = Conversation()
        self.system = build_system(self.policy, config.tenant_instructions, config.call_context)
        self.bridge: MediaStreamBridge | None = None
        self.stt: Any = None
        self.reply: Reply | None = None
        self._replies = 0
        self._tasks: list[asyncio.Task[None]] = []
        self._started_at = clock()
        self._silence_prompts = 0
        self._failures = 0
        self._ending = False
        self._language = config.default_line_language
        self.end_reason: str | None = None
        self.transcript: list[tuple[str, str, bool]] = []  # (speaker, text, interrupted)

    # ---------------------------------------------------------------- sink API

    async def on_start(self, bridge: MediaStreamBridge) -> None:
        self.bridge = bridge
        self._started_at = self.clock()
        self.sm.apply("ready", reason="stream_started")
        try:
            self.stt = await self.stt_adapter.open(self.config.stt)
        except VoiceProviderError as exc:
            self._fail("stt_unavailable", exc)
            await self._end("stt_unavailable", line=None)
            return
        self._tasks = [
            asyncio.create_task(self._stt_loop()),
            asyncio.create_task(self._tick_loop()),
        ]
        await self._speak_fixed(self.policy.disclosure_text, kind="disclosure")

    async def on_audio(self, chunk: AudioChunk) -> None:
        if self.stt is not None and not self._ending:
            await self.stt.send_audio(chunk)

    async def on_dtmf(self, digit: str) -> None:
        self.metrics.incr("dtmf_received")

    async def on_mark(self, name: str, played_after_ms: float) -> None:
        r = self.reply
        if r is None or name not in r.marks:
            return
        r.played_bytes = max(r.played_bytes, r.marks[name])
        if name == r.done_mark:
            self.metrics.incr("replies_played")
            self._settle_reply(r, interrupted=False)

    async def on_stop(self, reason: str) -> None:
        self._ending = True
        self.end_reason = self.end_reason or reason
        await self._cancel_reply(record=True)
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        if self.stt is not None:
            with contextlib.suppress(Exception):
                await self.stt.close()

    # ---------------------------------------------------------------- loops

    async def _stt_loop(self) -> None:
        if self.stt is None:
            return
        first_partial_pending = True
        speech_at: float | None = None
        async for event in self.stt.events():
            now = self.clock()
            if event.kind == "error":
                self._fail("stt_error", event.error)
                if event.error and event.error.code == "unavailable":
                    await self._end("stt_failure", line="trouble_end")
                    return
                continue
            if event.kind == "speech_started":
                speech_at, first_partial_pending = event.at_monotonic, True
            elif event.kind in ("partial", "final") and first_partial_pending and speech_at:
                self.metrics.observe_ms(m.STT_PARTIAL_MS, speech_at, event.at_monotonic)
                first_partial_pending = False
            for action in self.detector.on_event(event, now):
                await self._act(action)
        if not self._ending:  # stream ended without our asking
            await self._end("stt_failure", line="trouble_end")

    async def _tick_loop(self) -> None:
        while not self._ending:
            await asyncio.sleep(TICK_S)
            now = self.clock()
            for action in self.detector.tick(now):
                await self._act(action)
            reason = termination_reason(
                self.policy,
                elapsed_s=now - self._started_at,
                silence_prompts=self._silence_prompts,
                consecutive_failures=self._failures,
            )
            if reason and not self._ending:
                line = {"max_duration": "goodbye", "silence": "goodbye"}.get(reason, "trouble_end")
                await self._end(reason, line=line)

    async def _act(self, action: Any) -> None:
        if self._ending:
            return
        if isinstance(action, BargeIn):
            await self._barge_in(action)
        elif isinstance(action, TurnComplete):
            await self._on_turn(action)
        elif isinstance(action, Silence):
            self._silence_prompts += 1
            self.metrics.incr("silence_prompts")
            if self._silence_prompts <= self.policy.max_silence_prompts:
                await self._speak_fixed(self._line("reprompt"), kind="reprompt")

    # ---------------------------------------------------------------- turns

    async def _on_turn(self, turn: TurnComplete) -> None:
        self._silence_prompts = 0
        self.metrics.incr("caller_turns")
        self.metrics.observe_ms(
            m.ENDPOINTING_MS, turn.completed_at - turn.endpointing_ms / 1000, turn.completed_at
        )
        self._language = line_language(turn.text, turn.language)
        self.conversation.add_caller(turn.text)
        self.transcript.append(("caller", turn.text, False))
        if self.reply is not None:  # a new turn supersedes anything still pending
            await self._cancel_reply(record=True)
        if detect_opt_out(turn.text):
            self.metrics.incr("opt_out")
            if self.on_opt_out is not None:
                with contextlib.suppress(Exception):
                    await self.on_opt_out()
            await self._end("opt_out", line="opt_out")
            return
        if self.config.handoff_message and detect_human_request(turn.text):
            self.metrics.incr("handoff_requested")
            if self.on_handoff is not None:
                with contextlib.suppress(Exception):
                    await self.on_handoff()
            await self._end("handoff_requested", line=None, text=self.config.handoff_message)
            return
        self.sm.apply("processing", reason="turn_complete")
        self._start_reply(Reply(n=self._next(), kind="llm"), self._llm_reply(turn))

    async def _llm_reply(self, turn: TurnComplete) -> None:
        r = self.reply
        if r is None:
            return
        evidence = None
        if self.retrieve is not None:
            started = self.clock()
            try:
                evidence = await self.retrieve(turn.text)
                self.metrics.incr("retrieval_hits" if evidence else "retrieval_empty")
            except Exception:
                self.metrics.incr("retrieval_errors")
                evidence = []  # no evidence -> the model is told not to invent
            self.metrics.observe_ms(m.RETRIEVAL_MS, started, self.clock())
        request = build_request(
            system=self.system,
            conversation=self.conversation,
            policy=self.policy,
            evidence=evidence,
            timeout_s=self.config.llm_timeout_s,
        )
        r.chunker = SpeechChunker(max_total_chars=self.policy.max_response_chars)
        llm_at = self.clock()
        try:
            r.llm, r.tts = await asyncio.gather(
                self.llm_adapter.start(request), self.tts_adapter.open(self._tts_config())
            )
        except VoiceProviderError as exc:
            await self._reply_failed(r, exc)
            return
        consumer = asyncio.create_task(self._play(r, turn.completed_at))
        first_token = True
        tool_calls = 0
        error: VoiceProviderError | None = None
        async for delta in r.llm.deltas():
            if r.cancelled:
                break
            if delta.kind == "text":
                if first_token:
                    self.metrics.observe_ms(m.LLM_FIRST_TOKEN_MS, llm_at, delta.at_monotonic)
                    first_token = False
                for chunk in r.chunker.feed(delta.text):
                    await self._send_tts(r, chunk)
                if r.chunker.truncated:
                    self.metrics.incr("replies_truncated")
                    await r.llm.cancel()
                    break
            elif delta.kind == "tool_call":
                decision = check_tool_call(
                    self.policy,
                    delta.tool_name or "",
                    calls_this_turn=tool_calls,
                    calls_this_session=self.metrics.counters.get("tool_calls", 0),
                )
                self.metrics.incr("tool_calls_denied" if not decision.allowed else "tool_calls")
                tool_calls += 1  # no tool executes in Phase 8 (none are allowlisted)
            elif delta.kind == "done":
                self.metrics.observe_ms(m.LLM_COMPLETE_MS, llm_at, delta.at_monotonic)
                if delta.usage:
                    for k, v in delta.usage.items():
                        self.metrics.incr(f"llm_{k}", v)
            elif delta.kind == "error":
                error = delta.error
        if r.cancelled:
            consumer.cancel()
            return
        if error is not None and not r.chunker.emitted:
            consumer.cancel()
            await self._reply_failed(r, error)
            return
        for chunk in r.chunker.finish():
            await self._send_tts(r, chunk)
        if not r.chunker.emitted:  # model produced nothing speakable
            consumer.cancel()
            await self._reply_failed(r, VoiceProviderError("llm", "protocol_error", "Empty reply."))
            return
        self._failures = 0
        await r.tts.end_input()
        await consumer

    async def _send_tts(self, r: Reply, chunk: str) -> None:
        if r.first_text_at is None:
            r.first_text_at = self.clock()
        await r.tts.send_text(chunk, flush=True)
        r.text_sent = f"{r.text_sent} {chunk}".strip()

    async def _play(self, r: Reply, turn_done_at: float | None) -> None:
        """TTS audio -> transport, with marks so playback is confirmed."""
        if self.bridge is None:
            return
        first = True
        try:
            async for audio in r.tts.audio():
                if r.cancelled:
                    return
                if audio.is_final:
                    r.done_mark = f"r{r.n}-end"
                    r.marks[r.done_mark] = r.audio_bytes
                    self.bridge.mark(r.done_mark)
                    return
                if first:
                    now = self.clock()
                    first = False
                    if r.first_text_at is not None:
                        self.metrics.observe_ms(m.TTS_FIRST_AUDIO_MS, r.first_text_at, now)
                    if turn_done_at is not None:
                        self.metrics.observe_ms(m.RESPONSE_MS, turn_done_at, now)
                    self.sm.apply("speaking", reason=r.kind)
                    self.detector.ai_started(now)
                self.bridge.send_audio(apply_gain(audio.data, self.config.output_gain_db))
                r.audio_bytes += len(audio.data)
                name = f"r{r.n}-{audio.seq}"
                r.marks[name] = r.audio_bytes
                self.bridge.mark(name)
        except VoiceProviderError as exc:
            if not r.cancelled:
                await self._reply_failed(r, exc)

    # ---------------------------------------------------------------- fixed lines

    def _line(self, key: str) -> str:
        return LINES[key].get(self._language, LINES[key]["en"])

    async def _speak_fixed(self, text: str, *, kind: str) -> Reply | None:
        if self.reply is not None:
            await self._cancel_reply(record=True)
        r = Reply(n=self._next(), kind=kind)

        async def run() -> None:
            try:
                r.tts = await self.tts_adapter.open(self._tts_config())
                consumer = asyncio.create_task(self._play(r, None))
                await self._send_tts(r, text)
                await r.tts.end_input()
                await consumer
            except VoiceProviderError as exc:
                await self._reply_failed(r, exc, apologise=False)

        self.detector.ai_started(self.clock())
        self._start_reply(r, run())
        return r

    # ---------------------------------------------------------------- reply control

    def _next(self) -> int:
        self._replies += 1
        return self._replies

    def _start_reply(self, r: Reply, coro: Awaitable[None]) -> None:
        self.reply = r
        self.detector.ai_started(self.clock())
        r.task = asyncio.create_task(coro)  # type: ignore[arg-type]

    def _tts_config(self) -> TtsConfig:
        lang = self._language if self._language in ("hi", "en") else self.config.tts.language
        return TtsConfig(
            voice_id=self.config.tts.voice_id,
            language=lang,
            output=self.config.tts.output,
            timeout_s=self.config.tts.timeout_s,
            voice=self.config.tts.voice,
        )

    def _spoken_estimate(self, r: Reply) -> str:
        """Prefix of the reply text the caller heard, from confirmed playback bytes.
        An estimate (audio is not aligned to text); cut at a word boundary."""
        if not r.text_sent or r.audio_bytes == 0 or r.played_bytes == 0:
            return ""
        ratio = min(1.0, r.played_bytes / r.audio_bytes)
        cut = int(len(r.text_sent) * ratio)
        if cut >= len(r.text_sent):
            return r.text_sent
        space = r.text_sent.rfind(" ", 0, cut)
        return r.text_sent[:space] if space > 0 else ""

    def _settle_reply(self, r: Reply, *, interrupted: bool) -> None:
        if r.finished.is_set():
            return
        r.finished.set()
        if r.kind == "llm":
            if interrupted:
                spoken = self._spoken_estimate(r)
                self.conversation.add_ai(r.text_sent, spoken=spoken)
                self.transcript.append(("ai", spoken, True))
            else:
                self.conversation.add_ai(r.text_sent)
                self.transcript.append(("ai", r.text_sent, False))
        elif r.text_sent:
            self.transcript.append(("ai", r.text_sent, interrupted))
        if self.reply is r:
            self.reply = None
            now = self.clock()
            self.detector.ai_finished(now)
            if not self._ending:
                self.sm.apply("listening", reason="reply_done")

    async def _cancel_reply(self, *, record: bool) -> None:
        r = self.reply
        if r is None:
            return
        r.cancelled = True
        if r.chunker is not None:
            r.chunker.cancel()
        for stream in (r.llm, r.tts):
            if stream is not None:
                with contextlib.suppress(Exception):
                    await stream.cancel()
        if r.task is not None and r.task is not asyncio.current_task():
            r.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await r.task
        if self.bridge is not None and r.audio_bytes:
            await self.bridge.clear()
        if record:
            self._settle_reply(r, interrupted=True)

    async def _barge_in(self, action: BargeIn) -> None:
        r = self.reply
        if r is None or self._ending:
            return
        if r.kind in UNINTERRUPTIBLE:
            return  # the AI disclosure and closing lines are always played in full
        self.metrics.incr("barge_ins")
        if action.speech_started_at is not None:
            self.metrics.observe_ms(
                m.INTERRUPT_DETECT_MS, action.speech_started_at, action.detected_at
            )
        self.sm.apply("interrupted", reason="barge_in")
        await self._cancel_reply(record=True)
        self.metrics.observe_ms(m.CANCEL_MS, action.detected_at, self.clock())
        self.sm.apply("transcribing", reason="caller_speaking")

    async def _reply_failed(
        self, r: Reply, exc: VoiceProviderError | None, *, apologise: bool = True
    ) -> None:
        self._fail(f"{exc.component if exc else 'llm'}_error", exc)
        self._settle_reply(r, interrupted=bool(r.audio_bytes))
        if self._failures >= self.policy.max_consecutive_failures:
            await self._end("failures", line="trouble_end")
        elif apologise and not self._ending:
            self.sm.apply("recovering", reason="provider_error")
            await self._speak_fixed(self._line("apology"), kind="apology")

    def _fail(self, key: str, exc: VoiceProviderError | None) -> None:
        self._failures += 1
        self.metrics.incr(key)
        logger.warning(
            "voice_provider_error",
            extra={
                "key": key,
                "code": exc.code if exc else None,
                "component": exc.component if exc else None,
            },
        )

    # ---------------------------------------------------------------- end

    async def _end(self, reason: str, *, line: str | None, text: str | None = None) -> None:
        if self._ending:
            return  # first caller wins: one goodbye, one reason
        self._ending = True
        self.end_reason = reason
        spoken = text if text else (self._line(line) if line is not None else None)
        if spoken and self.bridge is not None and self.bridge.streaming:
            r = await self._speak_fixed(spoken, kind=line or "goodbye")
            if r is not None:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(r.finished.wait(), GOODBYE_PLAY_TIMEOUT_S)
        self._ending = True
        if self.bridge is not None:
            self.bridge.close()
