# ruff: noqa: E501
"""Self-hosted TTS ("KVL Local", services/tts): provider registry, catalog with licence
flags, validation warning for evaluation-only voices, free telephone preview, the
streaming call adapter (order, final chunk, cancel, errors), provider-aware engine
readiness and the dialer's commercial-licence gate. The kvl-tts service is emulated with
httpx MockTransport using its documented API."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app.services.voice.adapters.base import TELEPHONY_MULAW_8K, TtsConfig, VoiceSettings
from tests.auth_helpers import csrf
from tests.test_kb_api import kb as _kb_fixture
from tests.test_voice_studio import checks, new_profile, s, validated

kb = _kb_fixture
TOKEN = "local-test-token-0123456789"
VOICES = [
    {"id": "piperhirohan", "name": "Rohan (Hindi)", "language": "hi", "gender": "male", "licence": "Dataset: research licence",
     "commercial": False, "source": "builtin", "description": "Male Hindi voice.", "sample_rate": 22050},
    {"id": "kvlmyvoice01", "name": "My voice", "language": "hi", "gender": None, "licence": "Owner's own recordings, with recorded consent",
     "commercial": True, "source": "custom", "description": "", "sample_rate": 22050},
]  # fmt: skip


class FakeLocalTts:
    """kvl-tts emulation: /v1/voices and /v1/synthesize (one 'sentence' = 800 bytes)."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.fail = False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"detail": "Invalid token."})
        if req.url.path == "/v1/voices":
            return httpx.Response(200, json={"voices": VOICES})
        if req.url.path == "/v1/synthesize":
            body = json.loads(req.content)
            self.bodies.append(body)
            if self.fail:
                return httpx.Response(503, json={"detail": "busy"})
            if body["voice_id"] not in {v["id"] for v in VOICES}:
                return httpx.Response(404, json={"detail": "Unknown voice."})
            if body["format"] == "wav_full":
                return httpx.Response(
                    200, content=b"RIFF" + b"\0" * 100, headers={"content-type": "audio/wav"}
                )
            marker = bytes([len(self.bodies) % 250 + 1])
            return httpx.Response(
                200, content=marker * 800, headers={"content-type": "audio/basic"}
            )
        return httpx.Response(404)


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLocalTts]:
    from app.core.config import get_settings
    from app.services.voice.adapters import kvl_local
    from app.services.voice_studio import catalog

    monkeypatch.setenv("KVL_TTS_URL", "http://kvl-tts:8100")
    monkeypatch.setenv("KVL_TTS_TOKEN", TOKEN)
    for k in ("DEEPGRAM_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, f"test-{k.lower()}")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    get_settings.cache_clear()
    fake = FakeLocalTts()
    monkeypatch.setitem(catalog._TEST_TRANSPORT, "kvl_local", httpx.MockTransport(fake))
    monkeypatch.setitem(kvl_local._TEST_TRANSPORT, "kvl_local", httpx.MockTransport(fake))
    yield fake
    get_settings.cache_clear()


LOCAL_PROFILE = {"provider": "kvl_local", "model": "piper", "voice_id": "piperhirohan", "voice_name": "Rohan (Hindi)",
                 "language": "hi", "settings": {"speed": 1.1, "stability": 0.6, "similarity_boost": 0.75, "style": 0.0},
                 "gain_db": 0.0}  # fmt: skip


# ------------------------------------------------------------------ engine readiness (no DB)


def test_engine_readiness_follows_the_voice_provider(local: FakeLocalTts) -> None:
    from app.services.voice import runtime as rt

    assert rt.engine_status("kvl_local")["ready"] is True  # no ElevenLabs key needed
    assert rt.engine_status("elevenlabs")["ready"] is False
    assert rt.engine_status("kvl_local")["components"]["tts"]["provider"] == "kvl_local"
    with pytest.raises(ValueError, match="does not belong"):
        rt.RuntimeConfig(
            voice_id="piperhirohan", tts_model="eleven_flash_v2_5", tts_provider="kvl_local"
        ).validate()
    cfg = rt.RuntimeConfig(
        voice_id="piperhirohan", tts_model="piper", tts_provider="kvl_local"
    ).validate()
    assert type(rt._tts_adapter(cfg)).__name__ == "LocalTts"


# ------------------------------------------------------------------ streaming adapter (no DB)


def _cfg() -> TtsConfig:
    return TtsConfig(
        voice_id="piperhirohan",
        language="hi",
        output=TELEPHONY_MULAW_8K,
        voice=VoiceSettings(speed=1.1, stability=0.8),
    )


def test_adapter_streams_sentences_in_order_then_final(local: FakeLocalTts) -> None:
    from app.services.voice.adapters.kvl_local import LocalTts

    async def run() -> list[Any]:
        stream = await LocalTts("http://kvl-tts:8100", TOKEN).open(_cfg())
        await stream.send_text("नमस्ते।", flush=True)
        await stream.send_text("आप कैसे हैं?", flush=True)
        await stream.end_input()
        out = [c async for c in stream.audio()]
        await stream.close()
        return out

    chunks = asyncio.run(run())
    assert [c.is_final for c in chunks] == [False, False, True]
    assert [c.seq for c in chunks] == [1, 2, 3]
    assert chunks[0].data[0] == 2 and chunks[1].data[0] == 3  # 1st and 2nd request, in order
    assert local.bodies[0] == {
        "voice_id": "piperhirohan",
        "format": "ulaw_8000",
        "speed": 1.1,
        "steadiness": 0.8,
        "text": "नमस्ते।",
    }


def test_adapter_errors_and_cancel(local: FakeLocalTts) -> None:
    from app.services.voice.adapters.base import VoiceProviderError
    from app.services.voice.adapters.kvl_local import LocalTts

    async def failing() -> None:
        local.fail = True
        stream = await LocalTts("http://kvl-tts:8100", TOKEN).open(_cfg())
        await stream.send_text("hi", flush=True)
        await stream.end_input()
        try:
            async for _ in stream.audio():
                pass
        finally:
            await stream.close()

    with pytest.raises(VoiceProviderError) as exc:
        asyncio.run(failing())
    assert exc.value.code == "unavailable"
    local.fail = False

    async def cancelled() -> list[Any]:
        stream = await LocalTts("http://kvl-tts:8100", TOKEN).open(_cfg())
        await stream.send_text("hello", flush=True)
        await stream.cancel()  # barge-in
        await stream.send_text("ignored after cancel", flush=True)
        return [c async for c in stream.audio()]

    assert asyncio.run(cancelled()) == []
    with pytest.raises(VoiceProviderError):
        asyncio.run(
            LocalTts("http://kvl-tts:8100", TOKEN).open(
                TtsConfig(voice_id="Bad Id!", language="hi", output=TELEPHONY_MULAW_8K)
            )
        )


# ------------------------------------------------------------------ Voice Studio (DB)


@pytest.mark.db
def test_local_catalog_profile_and_free_preview(kb: dict[str, Any], local: FakeLocalTts) -> None:
    t, o = kb["t"], kb["owner"]
    prov = {p["key"]: p for p in o.get(s(t, "/providers")).json()}
    assert (
        prov["kvl_local"]["configured"] is True
        and prov["kvl_local"]["models"][0]["model_key"] == "piper"
    )
    assert prov["elevenlabs"]["configured"] is False

    cat = o.get(s(t, "/catalog?provider=kvl_local")).json()
    voices = {v["voice_id"]: v for v in cat["items"]}
    assert voices["piperhirohan"]["commercial"] is False and voices["piperhirohan"]["licence"]
    # Custom (own-voice) models are workspace-scoped: never listed from the service catalog.
    assert "kvlmyvoice01" not in voices
    assert cat["providers"]["kvl_local"]["ok"] is True

    p = new_profile(o, t, "Local Rohan", cfg=LOCAL_PROFILE)
    rep = validated(o, t, p["id"])["validation_report"]
    ch = checks(rep)
    assert (
        ch["voice.licence"] == "warning" and "provider.key" not in ch and rep["status"] != "blocked"
    ), rep

    res = o.post(
        s(t, "/preview"),
        json={"text": "नमस्ते, ये टेस्ट है।", "output": "telephone", "profile_id": p["id"]},
        headers=csrf(o),
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "audio/wav" and res.content[:4] == b"RIFF"
    assert local.bodies[-1]["format"] == "ulaw_8000" and local.bodies[-1]["speed"] == 1.1
    studio = o.post(
        s(t, "/preview"),
        json={"text": "hello", "output": "studio", "profile_id": p["id"]},
        headers=csrf(o),
    )
    assert studio.status_code == 200 and studio.headers["content-type"] == "audio/wav"
    assert local.bodies[-1]["format"] == "wav_full"

    bad = o.post(s(t, "/preview"), json={"text": "x", "output": "telephone", "provider": "kvl_local", "model": "piper",
                                         "voice_id": "nosuchvoice", "language": "hi"}, headers=csrf(o))  # fmt: skip
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "voice_not_in_catalog"


def test_dialer_licence_gate() -> None:
    """Evaluation-only self-hosted voices: blocked for live modes, warning in sandbox."""
    from app.services.execution.service import licence_gate

    assert licence_gate("sequential", "kvl_local", False) == "blocked"
    assert licence_gate("parallel", "kvl_local", None) == "blocked"  # unknown licence fails closed
    assert licence_gate("sandbox", "kvl_local", False) == "warning"
    assert licence_gate("parallel", "kvl_local", True) is None  # own trained voice
    assert licence_gate("parallel", "elevenlabs", None) is None
