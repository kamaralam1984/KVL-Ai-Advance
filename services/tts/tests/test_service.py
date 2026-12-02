"""kvl-tts service tests (run inside the image: `python -m pytest -q tests`)."""

from __future__ import annotations

import io
import json
import os
import wave

import numpy as np
import pytest

os.environ.setdefault("KVL_TTS_TOKEN", "test-token-123")

from fastapi.testclient import TestClient  # noqa: E402

from kvl_tts import audio  # noqa: E402
from kvl_tts.main import app  # noqa: E402

H = {"Authorization": "Bearer test-token-123"}
client = TestClient(app)


def test_ulaw_matches_g711_reference_points() -> None:
    pcm = np.array([0, 1000, -1000, 32767, -32768], dtype=np.int16)
    enc = audio.lin2ulaw(pcm)
    assert enc[0] == 0xFF and enc[3] == 0x80 and enc[4] == 0x00  # silence, +max, -max
    back = audio.ulaw2lin(enc)
    assert abs(int(back[1]) - 1000) < 40 and abs(int(back[2]) + 1000) < 40


def test_resample_keeps_duration_and_removes_aliasing() -> None:
    t = np.arange(22050) / 22050
    tone = (np.sin(2 * np.pi * 440 * t) * 10000).astype(np.int16)
    y = audio.resample(tone, 22050, 8000)
    assert len(y) == 8000
    high = (np.sin(2 * np.pi * 6000 * t) * 10000).astype(np.int16)  # above 4 kHz Nyquist
    filtered = audio.resample(high, 22050, 8000)[200:-200]  # skip filter edge transients
    assert np.abs(filtered).max() < 1000


def test_auth_and_voice_list_with_licences() -> None:
    assert client.get("/health").json()["ok"] is True
    assert client.get("/v1/voices").status_code == 401
    assert client.get("/v1/voices", headers={"Authorization": "Bearer wrong"}).status_code == 401
    voices = client.get("/v1/voices", headers=H).json()["voices"]
    ids = {v["id"] for v in voices}
    assert {"piperhirohan", "piperenlessac"} <= ids
    assert all(v["commercial"] is False for v in voices if v["source"] == "builtin")
    assert all(v["licence"] for v in voices)


@pytest.mark.parametrize("fmt", ["ulaw_8000", "pcm_16000"])
def test_streamed_formats(fmt: str) -> None:
    res = client.post("/v1/synthesize", headers=H,
                      json={"voice_id": "piperhirohan", "text": "नमस्ते। आप कैसे हैं?", "format": fmt})  # fmt: skip
    assert res.status_code == 200
    data = res.content
    secs = len(data) / (8000 if fmt == "ulaw_8000" else 32000)
    assert 0.8 < secs < 6


def test_wav_preview_and_speed_control() -> None:
    def dur(speed: float) -> float:
        res = client.post("/v1/synthesize", headers=H, json={"voice_id": "piperenlessac", "text": "Hello, this is a test of the speed control.", "format": "wav_8000", "speed": speed})  # fmt: skip
        assert res.status_code == 200 and res.headers["content-type"] == "audio/wav"
        with wave.open(io.BytesIO(res.content)) as w:
            assert w.getframerate() == 8000
            return w.getnframes() / 8000

    assert dur(1.3) < dur(0.7) * 0.75  # faster speech is really shorter


def test_validation() -> None:
    assert client.post("/v1/synthesize", headers=H, json={"voice_id": "nope123", "text": "hi"}).status_code == 404
    assert client.post("/v1/synthesize", headers=H, json={"voice_id": "piperhirohan", "text": "hi", "speed": 3}).status_code == 422
    assert client.post("/v1/synthesize", headers=H, json={"voice_id": "piperhirohan", "text": "x" * 5000}).status_code == 413


def test_install_custom_voice_validates_and_deletes(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from pathlib import Path

    from kvl_tts import main

    monkeypatch.setattr(main.REG, "custom_dir", tmp_path)
    src = Path("/opt/voices/hi_IN-rohan-medium.onnx")
    meta = json.dumps({"name": "My voice", "language": "hi", "licence": "own recordings", "commercial": True, "tenant_id": "t1"})
    files = {"model": ("model.onnx", src.read_bytes(), "application/octet-stream"),
             "config": ("model.onnx.json", Path(str(src) + ".json").read_bytes(), "application/json")}  # fmt: skip
    assert client.put("/v1/voices/kvlabcdef0123", files=files, data={"meta": meta}).status_code == 401
    bad = client.put("/v1/voices/BAD", headers=H, files=files, data={"meta": meta})
    assert bad.status_code == 422
    junk = {"model": ("model.onnx", b"not a model", "application/octet-stream"), "config": files["config"]}
    assert client.put("/v1/voices/kvlabcdef0123", headers=H, files=junk, data={"meta": meta}).status_code == 422
    assert not (tmp_path / "kvlabcdef0123").exists()  # nothing half-installed
    ok = client.put("/v1/voices/kvlabcdef0123", headers=H, files=files, data={"meta": meta})
    assert ok.status_code == 200, ok.text
    v = ok.json()["voice"]
    assert v["source"] == "custom" and v["commercial"] is True and v["tenant_id"] == "t1"
    res = client.post("/v1/synthesize", headers=H, json={"voice_id": "kvlabcdef0123", "text": "नमस्ते", "format": "ulaw_8000"})
    assert res.status_code == 200 and len(res.content) > 2000
    assert client.delete("/v1/voices/kvlabcdef0123", headers=H).json() == {"deleted": True}
    assert client.post("/v1/synthesize", headers=H, json={"voice_id": "kvlabcdef0123", "text": "x"}).status_code == 404
