"""Phase 8.3 — Deepgram streaming STT adapter (spec §7). A local WebSocket server
plays Deepgram's documented protocol (Results / SpeechStarted / UtteranceEnd /
Metadata / Error; KeepAlive / Finalize / CloseStream), so the real client, headers and
close handshakes are exercised without network access or an API key."""

from __future__ import annotations

import asyncio
import itertools
import json
from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from websockets.asyncio.server import Server, ServerConnection, serve

from app.services.voice.adapters import deepgram as dg
from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AudioChunk,
    AudioFormat,
    SttConfig,
    SttEvent,
    VoiceProviderError,
)

pytestmark = pytest.mark.anyio
KEY = "test-deepgram-key-123"
CONFIG = SttConfig(language="multi", audio=TELEPHONY_MULAW_8K)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def results(text: str, *, final: bool, speech_final: bool = False, lang: str | None = None) -> str:
    alt: dict[str, Any] = {"transcript": text, "confidence": 0.91, "words": []}
    if lang:
        alt["languages"] = [lang]
        alt["languages_hinted"] = []
    return json.dumps(
        {
            "type": "Results",
            "channel_index": [0, 1],
            "is_final": final,
            "speech_final": speech_final,
            "from_finalize": False,
            "channel": {"alternatives": [alt]},
            "metadata": {"request_id": "r1"},
        }
    )


class FakeDeepgram:
    """Replies with `script` once the first audio frame arrives; records everything."""

    def __init__(self, script: list[str], *, close_after_script: bool = False) -> None:
        self.script = script
        self.close_after_script = close_after_script
        self.audio = b""
        self.control: list[str] = []
        self.path = ""
        self.auth = ""
        self.server: Server | None = None

    def process_request(self, connection: ServerConnection, request: Any) -> Any:
        if request.headers.get("Authorization") != f"Token {KEY}":
            return connection.respond(HTTPStatus.UNAUTHORIZED, "Unauthorized\n")
        return None

    async def handler(self, ws: ServerConnection) -> None:
        self.path = ws.request.path if ws.request else ""
        self.auth = ws.request.headers.get("Authorization", "") if ws.request else ""
        await ws.send(json.dumps({"type": "Metadata", "request_id": "r1"}))
        sent_script = False
        async for msg in ws:
            if isinstance(msg, bytes):
                self.audio += msg
                if not sent_script:
                    sent_script = True
                    for m in self.script:
                        await ws.send(m)
                    if self.close_after_script:
                        await ws.close(code=1011)
                        return
                continue
            kind = json.loads(msg)["type"]
            self.control.append(kind)
            if kind == "CloseStream":
                await ws.send(json.dumps({"type": "Metadata", "duration": 1.0}))
                await ws.close()
                return

    @property
    def url(self) -> str:
        assert self.server is not None
        port = next(iter(self.server.sockets)).getsockname()[1]
        return f"ws://127.0.0.1:{port}/v1/listen"


async def start(fake: FakeDeepgram) -> FakeDeepgram:
    fake.server = await serve(fake.handler, "127.0.0.1", 0, process_request=fake.process_request)
    return fake


async def collect(events: AsyncIterator[SttEvent], timeout: float = 3.0) -> list[SttEvent]:
    out: list[SttEvent] = []

    async def run() -> None:
        async for e in events:
            out.append(e)

    await asyncio.wait_for(run(), timeout)
    return out


def chunk(seq: int, fmt: AudioFormat = TELEPHONY_MULAW_8K) -> AudioChunk:
    return AudioChunk(seq=seq, data=bytes([seq]) * 160, format=fmt)


def test_stream_url_requests_documented_features() -> None:
    url = dg.DeepgramStt(KEY).stream_url(CONFIG)
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert url.startswith("wss://api.deepgram.com/v1/listen?")
    assert q == {
        "model": "nova-3",
        "language": "multi",
        "encoding": "mulaw",
        "sample_rate": "8000",
        "channels": "1",
        "interim_results": "true",
        "endpointing": "300",
        "vad_events": "true",
        "punctuate": "true",
        "smart_format": "true",
        "utterance_end_ms": "1000",
    }
    assert KEY not in url  # the key travels only in the Authorization header
    info = dg.DeepgramStt(KEY).info()
    assert "hi" in info.languages and info.tested_languages == () and not info.verified
    with pytest.raises(ValueError):
        dg.DeepgramStt("")


async def test_transcribes_hinglish_turn_with_ordered_events() -> None:
    fake = await start(
        FakeDeepgram(
            [
                json.dumps({"type": "SpeechStarted", "channel": [0], "timestamp": 0.4}),
                results("namaste", final=False),
                results("", final=False),  # empty interim: ignored
                results("namaste, mujhe order status chahiye", final=True, lang="hi"),
                results("", final=True, speech_final=True),
                json.dumps({"type": "UtteranceEnd", "channel": [0, 1], "last_word_end": 2.1}),
            ]
        )
    )
    stt = dg.DeepgramStt(KEY, url=fake.url)
    session = await stt.open(CONFIG)
    for i in range(1, 4):
        await session.send_audio(chunk(i))
    await asyncio.sleep(0.2)
    await session.close()
    events = await collect(session.events())

    assert [e.kind for e in events] == ["speech_started", "partial", "final", "speech_ended"]
    final = events[2]
    assert final.text == "namaste, mujhe order status chahiye"
    assert final.language == "hi" and final.confidence == 0.91
    assert [e.seq for e in events] == [1, 2, 3, 4]
    assert all(b.at_monotonic >= a.at_monotonic for a, b in itertools.pairwise(events))
    assert fake.audio == bytes([1]) * 160 + bytes([2]) * 160 + bytes([3]) * 160
    assert fake.auth == f"Token {KEY}" and "language=multi" in fake.path
    assert fake.control[-1] == "CloseStream"
    assert fake.server is not None
    fake.server.close()


async def test_text_before_vad_and_utterance_end_without_speech_final() -> None:
    fake = await start(
        FakeDeepgram(
            [
                results("hello", final=True),  # no SpeechStarted first
                json.dumps({"type": "UtteranceEnd", "channel": [0, 1], "last_word_end": 1.0}),
                json.dumps({"type": "Error", "variant": "SchemaError", "description": "x"}),
                results("are you there", final=True, speech_final=True),
            ]
        )
    )
    session = await dg.DeepgramStt(KEY, url=fake.url).open(CONFIG)
    await session.send_audio(chunk(1))
    await asyncio.sleep(0.2)
    await session.close()
    kinds = [e.kind for e in await collect(session.events())]
    assert kinds == [
        "speech_started",
        "final",
        "speech_ended",  # from UtteranceEnd
        "error",  # SchemaError keeps the stream open
        "speech_started",
        "final",
        "speech_ended",  # from speech_final
    ]
    assert fake.server is not None
    fake.server.close()


async def test_unexpected_close_ends_events_with_an_error() -> None:
    fake = await start(FakeDeepgram([results("hi", final=False)], close_after_script=True))
    session = await dg.DeepgramStt(KEY, url=fake.url).open(CONFIG)
    await session.send_audio(chunk(1))
    events = await collect(session.events())  # must terminate on its own
    assert events[-1].kind == "error"
    assert events[-1].error is not None and events[-1].error.code == "unavailable"
    await session.close()
    await session.close()  # idempotent
    assert fake.server is not None
    fake.server.close()


async def test_keepalive_finalize_and_format_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dg, "KEEPALIVE_EVERY_S", 0.1)
    fake = await start(FakeDeepgram([]))
    session = await dg.DeepgramStt(KEY, url=fake.url).open(CONFIG)
    await asyncio.sleep(0.4)  # silence: keepalives keep the stream open
    await session.flush()
    with pytest.raises(VoiceProviderError) as exc:
        await session.send_audio(chunk(1, AudioFormat("pcm16", 16000)))
    assert exc.value.code == "invalid_request"
    await asyncio.sleep(0.1)
    await session.close()
    assert "KeepAlive" in fake.control and "Finalize" in fake.control
    assert fake.control[-1] == "CloseStream"
    assert fake.server is not None
    fake.server.close()


async def test_connection_failures_are_normalised_without_leaking_the_key() -> None:
    fake = await start(FakeDeepgram([]))
    with pytest.raises(VoiceProviderError) as exc:
        await dg.DeepgramStt("wrong-key", url=fake.url).open(CONFIG)
    assert exc.value.code == "auth_failed" and exc.value.provider_code == "401"
    assert "wrong-key" not in str(exc.value)
    assert fake.server is not None
    fake.server.close()
    await fake.server.wait_closed()

    with pytest.raises(VoiceProviderError) as exc:
        await dg.DeepgramStt(KEY, url="ws://127.0.0.1:9/v1/listen").open(CONFIG)
    assert exc.value.code == "unavailable" and exc.value.retryable

    assert dg._status_error(429).code == "rate_limited"
    assert dg._status_error(400).code == "invalid_request"
    assert dg._status_error(503).code == "unavailable"
