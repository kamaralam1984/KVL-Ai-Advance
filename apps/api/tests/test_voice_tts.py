"""Phase 8.6 — ElevenLabs streaming TTS adapter (spec §11). A local WebSocket server
plays the documented stream-input protocol (init " " + voice settings, text chunks,
flush, {"text": ""}; base64 audio chunks then isFinal), so the real client is
exercised without network access or an API key."""

from __future__ import annotations

import asyncio
import base64
import json
from http import HTTPStatus
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from websockets.asyncio.server import Server, ServerConnection, serve

from app.services.voice.adapters import elevenlabs as el
from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AudioChunk,
    AudioFormat,
    TtsConfig,
    VoiceProviderError,
)

pytestmark = pytest.mark.anyio
KEY = "test-eleven-key-456"
VOICE = "Voice123abc"
CONFIG = TtsConfig(voice_id=VOICE, language="hi", output=TELEPHONY_MULAW_8K)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeEleven:
    """Speaks one audio chunk per text chunk (bytes = len(text)), isFinal after end."""

    def __init__(self, *, mode: str = "ok") -> None:
        self.mode = mode
        self.received: list[dict[str, Any]] = []
        self.path = ""
        self.server: Server | None = None
        self.closed_by_client = asyncio.Event()

    def process_request(self, connection: ServerConnection, request: Any) -> Any:
        if request.headers.get("xi-api-key") != KEY:
            return connection.respond(HTTPStatus.UNAUTHORIZED, "invalid api key\n")
        return None

    async def handler(self, ws: ServerConnection) -> None:
        self.path = ws.request.path if ws.request else ""
        try:
            async for raw in ws:
                msg = json.loads(raw)
                self.received.append(msg)
                text = msg.get("text", "")
                if text.strip():
                    if self.mode == "error":
                        await ws.send(json.dumps({"message": "quota exceeded", "error": "x"}))
                        continue
                    if self.mode == "drop":
                        await ws.close(code=1011)
                        return
                    audio = base64.b64encode(b"\xff" * len(text.strip())).decode()
                    await ws.send(json.dumps({"audio": audio, "normalizedAlignment": None}))
                elif text == "":
                    await ws.send(json.dumps({"isFinal": True, "audio": None}))
                    await ws.close()
                    return
        finally:
            self.closed_by_client.set()

    @property
    def base(self) -> str:
        assert self.server is not None
        port = next(iter(self.server.sockets)).getsockname()[1]
        return f"ws://127.0.0.1:{port}"


async def start(fake: FakeEleven) -> FakeEleven:
    fake.server = await serve(fake.handler, "127.0.0.1", 0, process_request=fake.process_request)
    return fake


async def collect(stream: el.ElevenLabsStream) -> list[AudioChunk]:
    return [c async for c in stream.audio()]


def test_stream_url_and_validation() -> None:
    tts = el.ElevenLabsTts(KEY)
    url = tts.stream_url(CONFIG)
    parts = urlsplit(url)
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert parts.path == f"/v1/text-to-speech/{VOICE}/stream-input"
    assert q == {
        "model_id": "eleven_flash_v2_5",
        "output_format": "ulaw_8000",
        "inactivity_timeout": "30",
        "apply_text_normalization": "on",
        "language_code": "hi",
    }
    assert KEY not in url
    multi = tts.stream_url(TtsConfig(voice_id=VOICE, language="multi", output=TELEPHONY_MULAW_8K))
    assert "language_code" not in multi
    for bad in (
        TtsConfig(voice_id="../../admin", language="en", output=TELEPHONY_MULAW_8K),
        TtsConfig(voice_id=VOICE, language="en", output=AudioFormat("pcm16", 44100)),
    ):
        with pytest.raises(VoiceProviderError):
            tts.stream_url(bad)
    info = tts.info()
    assert "hi" in info.languages and info.tested_languages == () and info.cancellation
    with pytest.raises(ValueError):
        el.ElevenLabsTts("")


async def test_speaks_chunks_in_order_and_finishes() -> None:
    fake = await start(FakeEleven())
    stream = await el.ElevenLabsTts(KEY, base_url=fake.base).open(CONFIG)
    await stream.send_text("Namaste.")
    await stream.send_text("Aapka order kal aayega.", flush=True)
    await stream.send_text("   ")  # whitespace-only: not sent
    await stream.end_input()
    chunks = await collect(stream)
    assert [c.seq for c in chunks] == [1, 2, 3]
    assert [len(c.data) for c in chunks] == [8, 23, 0] and chunks[-1].is_final
    assert all(c.format == TELEPHONY_MULAW_8K for c in chunks)

    first, *texts = fake.received
    assert first["text"] == " " and first["generation_config"]["chunk_length_schedule"][0] == 50
    assert texts == [
        {"text": "Namaste. ", "flush": False},  # every chunk ends with a space
        {"text": "Aapka order kal aayega. ", "flush": True},
        {"text": ""},
    ]
    assert stream.chars_sent == len("Namaste. ") + len("Aapka order kal aayega. ")
    assert fake.server is not None
    fake.server.close()


async def test_cancel_stops_audio_without_error() -> None:
    fake = await start(FakeEleven())
    stream = await el.ElevenLabsTts(KEY, base_url=fake.base).open(CONFIG)
    await stream.send_text("First sentence.")
    got: list[AudioChunk] = []
    async for chunk in stream.audio():
        got.append(chunk)
        await stream.cancel()  # caller barged in
        await stream.send_text("Never sent.")
    assert len(got) == 1 and not got[0].is_final
    await asyncio.wait_for(fake.closed_by_client.wait(), 2)
    assert all(m.get("text") != "Never sent. " for m in fake.received)
    assert fake.server is not None
    fake.server.close()


async def test_provider_failures_raise_normalised_errors() -> None:
    for mode, code in (("error", "protocol_error"), ("drop", "unavailable")):
        fake = await start(FakeEleven(mode=mode))
        stream = await el.ElevenLabsTts(KEY, base_url=fake.base).open(CONFIG)
        await stream.send_text("Hello there.")
        with pytest.raises(VoiceProviderError) as exc:
            await asyncio.wait_for(collect(stream), 2)
        assert exc.value.code == code and exc.value.component == "tts"
        assert "quota" not in exc.value.message  # provider text is not echoed
        await stream.close()
        assert fake.server is not None
        fake.server.close()


async def test_auth_and_connection_failures() -> None:
    fake = await start(FakeEleven())
    with pytest.raises(VoiceProviderError) as exc:
        await el.ElevenLabsTts("bad-key", base_url=fake.base).open(CONFIG)
    assert exc.value.code == "auth_failed" and "bad-key" not in str(exc.value)
    assert fake.server is not None
    fake.server.close()
    await fake.server.wait_closed()
    with pytest.raises(VoiceProviderError) as exc:
        await el.ElevenLabsTts(KEY, base_url="ws://127.0.0.1:9").open(CONFIG)
    assert exc.value.code == "unavailable"
    assert el._status_error(429).code == "rate_limited"


async def test_invalid_audio_payload_is_rejected() -> None:
    stream = el.ElevenLabsStream(ws=None, config=CONFIG)  # type: ignore[arg-type]
    with pytest.raises(VoiceProviderError):
        stream._chunk("%%%not base64%%%")
    with pytest.raises(VoiceProviderError):
        stream._chunk(123)
    pcm = el.ElevenLabsStream(
        ws=None,  # type: ignore[arg-type]
        config=TtsConfig(voice_id=VOICE, language="en", output=AudioFormat("pcm16", 16000)),
    )
    with pytest.raises(VoiceProviderError):
        pcm._chunk(base64.b64encode(b"\x01\x02\x03").decode())  # odd length PCM
