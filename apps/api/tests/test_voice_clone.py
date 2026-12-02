# ruff: noqa: E501
"""Own-voice studio (ADR-1103): consent first (immutable record), speaker-only
recording/playback/export, server-measured quality (clipping, noise, level), retakes,
the Piper/LJSpeech dataset export and revocation (files deleted)."""

from __future__ import annotations

import array
import io
import json
import math
import random
import wave
import zipfile
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.services.voice_clone import audio as au
from tests.auth_helpers import csrf
from tests.test_kb_api import kb as _kb_fixture

kb = _kb_fixture
SR = 22050
ATTEST = json.dumps(
    {"own_voice": True, "voluntary": True, "understands_use": True, "can_revoke": True}
)


def wav(
    seconds: float = 3.0,
    *,
    amp: float = 0.25,
    noise: float = 0.0005,
    rate: int = SR,
    clip: bool = False,
) -> bytes:
    """Speech-like test signal: 180 Hz voice with syllable bursts over quiet room noise."""
    rnd = random.Random(7)  # noqa: S311 - deterministic test noise, not security
    n = int(seconds * rate)
    s = array.array("h")
    for i in range(n):
        t = i / rate
        lead = 0.25 < t < seconds - 0.25
        env = (0.6 + 0.4 * math.sin(2 * math.pi * 3 * t)) if lead else 0.0
        v = amp * env * (math.sin(2 * math.pi * 180 * t) + 0.4 * math.sin(2 * math.pi * 360 * t))
        v += rnd.uniform(-noise, noise)
        if clip:
            v *= 6
        s.append(max(-32768, min(32767, int(v * 32767))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(s.tobytes())
    return buf.getvalue()


def v(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/voice-studio/my-voice{path}"


@pytest.fixture
def studio(kb: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    from app.core.config import get_settings

    monkeypatch.setenv("VOICE_DATA_DIR", str(tmp_path / "voice"))
    get_settings.cache_clear()
    return {**kb, "root": tmp_path / "voice"}


def test_quality_measurement() -> None:
    good = au.measure(au.parse_wav(wav()), text_chars=40)
    assert good.verdict == "pass", good.issues
    assert -30 < good.rms_dbfs < -10 and good.noise_dbfs < -55 and good.snr_db > 30
    clipped = au.measure(au.parse_wav(wav(clip=True)))
    assert clipped.verdict == "fail" and any("Clipping" in x for x in clipped.issues)
    noisy = au.measure(au.parse_wav(wav(noise=0.05)))
    assert noisy.verdict == "fail" and any("noise" in x.lower() for x in noisy.issues)
    with pytest.raises(au.AudioError, match="22050"):
        au.parse_wav(wav(rate=16000))
    with pytest.raises(au.AudioError):
        au.parse_wav(b"not a wav")


@pytest.mark.db
def test_consent_recording_export_and_revoke(studio: dict[str, Any], db_session: Session) -> None:
    t, o, m, ag = studio["t"], studio["owner"], studio["manager"], studio["agent"]
    res = o.post(v(t), json={"name": "My call voice"}, headers=csrf(o))
    assert res.status_code == 201, res.text
    pid = res.json()["id"]
    code = res.json()["consent_code"]
    assert len(code) == 6 and res.json()["status"] == "consent_pending"
    st = o.get(v(t, f"/{pid}/consent-statement?name=Asha%20Verma")).json()
    assert "Asha Verma" in st["statement"] and " ".join(code) in st["statement"]

    # Lines cannot be recorded before consent.
    early = o.put(
        v(t, f"/{pid}/lines/hi1-001"),
        files={"audio": ("a.wav", wav(), "audio/wav")},
        headers=csrf(o),
    )
    assert early.json()["error"]["code"] == "voice_consent_required"
    bad = o.post(v(t, f"/{pid}/consent"), data={"speaker_name": "Asha Verma", "attestation": json.dumps({"own_voice": True})},
                 files={"audio": ("c.wav", wav(6), "audio/wav")}, headers=csrf(o))  # fmt: skip
    assert bad.json()["error"]["code"] == "voice_consent_attestation"
    short = o.post(v(t, f"/{pid}/consent"), data={"speaker_name": "Asha Verma", "attestation": ATTEST},
                   files={"audio": ("c.wav", wav(2), "audio/wav")}, headers=csrf(o))  # fmt: skip
    assert short.json()["error"]["code"] == "voice_consent_too_short"
    # Someone else cannot record consent for the speaker.
    other = m.post(v(t, f"/{pid}/consent"), data={"speaker_name": "Someone", "attestation": ATTEST},
                   files={"audio": ("c.wav", wav(6), "audio/wav")}, headers=csrf(m))  # fmt: skip
    assert other.status_code == 403
    ok = o.post(v(t, f"/{pid}/consent"), data={"speaker_name": "Asha Verma", "attestation": ATTEST},
                files={"audio": ("c.wav", wav(6), "audio/wav")}, headers=csrf(o))  # fmt: skip
    assert ok.status_code == 201, ok.text
    d = ok.json()
    assert (
        d["status"] == "recording"
        and d["consent"]["verification"] == "self_attested"
        and d["consent_code"] is None
    )
    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(text("UPDATE voice_clone_consents SET speaker_name = 'x'"))
    db_session.rollback()

    # Recording: measured quality, retakes replace the file, failures are kept as fail.
    r = o.put(
        v(t, f"/{pid}/lines/hi1-001"),
        files={"audio": ("a.wav", wav(3), "audio/wav")},
        headers=csrf(o),
    ).json()
    assert r["recording"]["verdict"] == "pass" and r["progress"]["usable"] == 1
    first = sorted((studio["root"]).rglob("lines/*.wav"))
    r = o.put(
        v(t, f"/{pid}/lines/hi1-001"),
        files={"audio": ("a.wav", wav(3.2), "audio/wav")},
        headers=csrf(o),
    ).json()
    assert r["recording"]["attempts"] == 2
    assert (
        sorted(studio["root"].rglob("lines/*.wav")) != first
        and len(list(studio["root"].rglob("lines/*.wav"))) == 1
    )
    clipped = o.put(
        v(t, f"/{pid}/lines/hi1-002"),
        files={"audio": ("b.wav", wav(clip=True), "audio/wav")},
        headers=csrf(o),
    ).json()
    assert clipped["recording"]["verdict"] == "fail" and clipped["progress"]["usable"] == 1
    assert (
        o.put(
            v(t, f"/{pid}/lines/xx9-999"),
            files={"audio": ("a.wav", wav(), "audio/wav")},
            headers=csrf(o),
        ).status_code
        == 404
    )
    assert (
        m.put(
            v(t, f"/{pid}/lines/hi1-003"),
            files={"audio": ("a.wav", wav(), "audio/wav")},
            headers=csrf(m),
        ).status_code
        == 403
    )
    play = o.get(v(t, f"/{pid}/lines/hi1-001/audio"))
    assert play.status_code == 200 and play.headers["content-type"] == "audio/wav"
    assert m.get(v(t, f"/{pid}/lines/hi1-001/audio")).status_code == 403  # not the manager's voice
    assert ag.get(v(t, f"/{pid}")).status_code == 404  # not visible to other members

    # Manager sees progress only (no lines, no code).
    seen = m.get(v(t, f"/{pid}")).json()
    assert "lines" not in seen and seen["progress"]["recorded"] == 2

    # Export needs 20 usable lines; then a Piper/LJSpeech dataset.
    assert o.get(v(t, f"/{pid}/dataset")).json()["error"]["code"] == "voice_dataset_too_small"
    for i in range(3, 23):
        o.put(
            v(t, f"/{pid}/lines/hi1-{i:03d}"),
            files={"audio": ("x.wav", wav(2.5), "audio/wav")},
            headers=csrf(o),
        )
    z = o.get(v(t, f"/{pid}/dataset"))
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        names = zf.namelist()
        meta = zf.read("metadata.csv").decode()
        consent = json.loads(zf.read("consent.json"))
    assert (
        "README.txt" in names and len([n for n in names if n.startswith("wavs/")]) == 21
    )  # 1 + 20 (the clipped one excluded)
    assert meta.splitlines()[0].startswith("hi1-001.wav|नमस्ते") and "hi1-002" not in meta
    assert consent["speaker_name"] == "Asha Verma" and consent["verification"] == "self_attested"
    assert m.get(v(t, f"/{pid}/dataset")).status_code == 403

    # Revoke: recordings and files are deleted; nothing more can be recorded.
    rv = o.post(v(t, f"/{pid}/revoke"), json={"reason": "Changed my mind"}, headers=csrf(o)).json()
    assert rv["status"] == "revoked" and rv["progress"]["recorded"] == 0
    assert list(studio["root"].rglob("*.wav")) == []
    again = o.put(
        v(t, f"/{pid}/lines/hi1-001"),
        files={"audio": ("a.wav", wav(), "audio/wav")},
        headers=csrf(o),
    )
    assert again.json()["error"]["code"] == "voice_project_revoked"
    audit = {
        r[0]
        for r in db_session.execute(
            text("SELECT event_type FROM tenant_audit_events WHERE event_type LIKE 'voice_clone.%'")
        )
    }
    assert audit == {
        "voice_clone.project_created",
        "voice_clone.consent_recorded",
        "voice_clone.dataset_exported",
        "voice_clone.revoked",
    }
    assert studio["other"].get(v(studio["other_t"], f"/{pid}")).status_code == 404


def _model_zip(consent_sha: str | None, base: str = "ljspeech") -> bytes:
    import hashlib

    onnx = b"ONNX-model-bytes" * 100
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("model.onnx", onnx)
        z.writestr("model.onnx.json", json.dumps({"audio": {"sample_rate": 22050}}))
        z.writestr("kvl-voice.json", json.dumps({"kind": "kvl-voice-model", "version": 1, "language": "hi", "base": base,
                                                 "epoch": 3000, "audio_minutes": 14.2, "consent_audio_sha256": consent_sha,
                                                 "onnx_sha256": hashlib.sha256(onnx).hexdigest()}))  # fmt: skip
    return buf.getvalue()


@pytest.mark.db
def test_trained_model_install_is_consent_bound_and_workspace_scoped(
    studio: dict[str, Any], monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> None:
    import hashlib

    import httpx

    from app.core.config import get_settings
    from app.services.voice.adapters import kvl_local
    from app.services.voice_studio import catalog

    calls: list[tuple[str, str]] = []

    def fake(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path))
        if req.url.path == "/v1/voices":
            return httpx.Response(200, json={"voices": [{"id": "piperhirohan", "name": "Rohan (Hindi)", "language": "hi", "licence": "x",
                                                         "commercial": False, "source": "builtin"},
                                                        {"id": "kvlleakedvoice01", "name": "Other tenant", "language": "hi", "licence": "x",
                                                         "commercial": True, "source": "custom"}]})  # fmt: skip
        if req.method == "PUT":
            return httpx.Response(200, json={"voice": {"id": req.url.path.rsplit("/", 1)[1]}})
        return httpx.Response(200, json={"deleted": True})

    monkeypatch.setenv("KVL_TTS_URL", "http://kvl-tts:8100")
    monkeypatch.setenv("KVL_TTS_TOKEN", "test-token-0123456789abcdef")
    get_settings.cache_clear()
    monkeypatch.setitem(kvl_local._SYNC_TEST_TRANSPORT, "kvl_local", httpx.MockTransport(fake))
    monkeypatch.setitem(catalog._TEST_TRANSPORT, "kvl_local", httpx.MockTransport(fake))

    t, o, m = studio["t"], studio["owner"], studio["manager"]
    pid = o.post(v(t), json={"name": "Asha call voice"}, headers=csrf(o)).json()["id"]
    consent_wav = wav(6)
    o.post(v(t, f"/{pid}/consent"), data={"speaker_name": "Asha Verma", "attestation": ATTEST},
           files={"audio": ("c.wav", consent_wav, "audio/wav")}, headers=csrf(o))  # fmt: skip
    good_sha = hashlib.sha256(consent_wav).hexdigest()

    def up(c: Any, data: bytes) -> Any:
        return c.post(
            v(t, f"/{pid}/model"),
            files={"model": ("m.zip", data, "application/zip")},
            headers=csrf(c),
        )

    assert up(o, _model_zip("0" * 64)).json()["error"]["code"] == "voice_model_consent_mismatch"
    assert up(o, b"not a zip").json()["error"]["code"] == "voice_model_invalid"
    assert up(m, _model_zip(good_sha)).status_code == 403  # only the speaker
    res = up(o, _model_zip(good_sha))
    assert res.status_code == 200, res.text
    model = res.json()["model"]
    assert (
        model["commercial"] is True
        and model["base"] == "ljspeech"
        and model["voice_id"].startswith("kvl")
    )
    assert ("PUT", f"/v1/voices/{model['voice_id']}") in calls

    # Visible to this workspace (as a KVL Local voice), never to another workspace.
    mine = o.get(f"/api/v1/tenants/{t}/voice-studio/catalog?provider=kvl_local").json()["items"]
    ids = {x["voice_id"]: x for x in mine}
    assert (
        ids[model["voice_id"]]["source"] == "custom"
        and ids[model["voice_id"]]["commercial"] is True
    )
    assert (
        "kvlleakedvoice01" not in ids
    )  # service-side custom voices never enter the platform catalog
    ot = studio["other_t"]
    theirs = (
        studio["other"]
        .get(f"/api/v1/tenants/{ot}/voice-studio/catalog?provider=kvl_local")
        .json()["items"]
    )
    assert model["voice_id"] not in {x["voice_id"] for x in theirs}
    assert (
        studio["other"]
        .get(f"/api/v1/tenants/{ot}/voice-studio/catalog/{model['voice_id']}")
        .status_code
        == 404
    )

    rohan = up(o, _model_zip(good_sha, base="rohan")).json()["model"]
    assert rohan["commercial"] is False  # non-commercial base → evaluation only

    o.post(v(t, f"/{pid}/revoke"), json={}, headers=csrf(o))
    assert ("DELETE", f"/v1/voices/{model['voice_id']}") in calls
    assert model["voice_id"] not in {
        x["voice_id"]
        for x in o.get(f"/api/v1/tenants/{t}/voice-studio/catalog?provider=kvl_local").json()[
            "items"
        ]
    }
    get_settings.cache_clear()
