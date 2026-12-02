# ruff: noqa: E501
"""Phase 11 — Voice Design Studio on PostgreSQL (spec §18): provider registry and
secret safety, premade-only catalog with filters/favourites/samples, user-triggered
previews (telephone WAV / studio MP3) with quotas and no side effects, profile
lifecycle (validate, publish with acknowledgement, immutable versions, rollback,
disable), workspace provider settings, RBAC and tenant isolation."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf
from tests.test_kb_api import kb as _kb_fixture

kb = _kb_fixture
pytestmark = pytest.mark.db

SAMPLE_URL = "https://storage.googleapis.com/eleven-public-prod/premade/asha.mp3"
VOICES = [
    {
        "voice_id": "VoiceAsha1",
        "name": "Asha",
        "category": "premade",
        "description": "Warm, clear",
        "labels": {
            "accent": "indian",
            "gender": "female",
            "age": "young",
            "use_case": "conversational",
        },
        "verified_languages": [
            {
                "language": "hi",
                "model_id": "eleven_flash_v2_5",
                "accent": "standard",
                "locale": "hi-IN",
            },
            {
                "language": "en",
                "model_id": "eleven_flash_v2_5",
                "accent": "indian",
                "locale": "en-IN",
            },
        ],
        "high_quality_base_model_ids": ["eleven_flash_v2_5", "eleven_multilingual_v2"],
        "preview_url": SAMPLE_URL,
    },
    {
        "voice_id": "VoiceRavi2",
        "name": "Ravi",
        "category": "premade",
        "labels": {"gender": "male"},
        "verified_languages": [{"language": "en", "model_id": "eleven_flash_v2_5"}],
        "preview_url": "https://evil.example.com/x.mp3",  # not an allowed sample host
    },
    {"voice_id": "Cloned3", "name": "My clone", "category": "cloned", "labels": {}},
]


class FakeElevenLabs:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.tts_status = 200

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.path == "/v2/voices":
            assert req.headers["xi-api-key"] == "test-elevenlabs_api_key"
            return httpx.Response(200, json={"voices": VOICES, "has_more": False})
        if str(req.url) == SAMPLE_URL:
            return httpx.Response(200, content=b"ID3-provider-sample")
        if req.url.path.startswith("/v1/text-to-speech/"):
            if self.tts_status != 200:
                return httpx.Response(self.tts_status, json={"detail": "nope"})
            if req.url.params["output_format"] == "ulaw_8000":
                return httpx.Response(200, content=b"\x80\x00" * 400)
            return httpx.Response(200, content=b"ID3-mp3-preview")
        return httpx.Response(404)

    def tts_bodies(self) -> list[dict[str, Any]]:
        return [
            json.loads(r.content)
            for r in self.requests
            if r.url.path.startswith("/v1/text-to-speech/")
        ]


@pytest.fixture
def eleven(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeElevenLabs]:
    from app.core.config import get_settings
    from app.services.voice_studio import catalog

    for k in ("DEEPGRAM_API_KEY", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(k, f"test-{k.lower()}")
    get_settings.cache_clear()
    fake = FakeElevenLabs()
    monkeypatch.setitem(catalog._TEST_TRANSPORT, "elevenlabs", httpx.MockTransport(fake))
    yield fake


def s(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/voice-studio{path}"


PROFILE = {
    "model": "eleven_flash_v2_5",
    "voice_id": "VoiceAsha1",
    "voice_name": "Asha",
    "language": "hi",
    "settings": {"speed": 1.0, "stability": 0.6, "similarity_boost": 0.8, "style": 0.0},
    "gain_db": 1.5,
    "preview_text": "Namaste, main Asha hoon.",
}


def new_profile(
    c: Any, t: str, name: str = "Asha formal", cfg: dict[str, Any] | None = None
) -> dict[str, Any]:
    res = c.post(s(t, "/profiles"), json={"name": name}, headers=csrf(c))
    assert res.status_code == 201, res.text
    p = res.json()
    res = c.put(
        s(t, f"/profiles/{p['id']}/configuration"),
        json={"revision": p["draft_revision"], "configuration": cfg or PROFILE},
        headers=csrf(c),
    )
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]


def validated(c: Any, t: str, pid: str) -> dict[str, Any]:
    res = c.post(s(t, f"/profiles/{pid}/validate"), headers=csrf(c))
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]


def publish(c: Any, t: str, pid: str, ack: bool = True) -> Any:
    p = validated(c, t, pid)
    return c.post(
        s(t, f"/profiles/{pid}/publish"),
        json={"revision": p["draft_revision"], "acknowledge_warnings": ack},
        headers=csrf(c),
    )


def checks(report: dict[str, Any]) -> dict[str, str]:
    return {c["id"]: c["severity"] for c in report["checks"]}


def test_without_a_key_nothing_is_faked(kb: dict[str, Any]) -> None:
    t, o = kb["t"], kb["owner"]
    cat = o.get(s(t, "/catalog")).json()
    assert cat["items"] == [] and cat["refresh"]["configured"] is False
    assert "ELEVENLABS_API_KEY" in cat["refresh"]["reason"]
    prov = o.get(s(t, "/providers")).json()[0]
    assert prov["configured"] is False and prov["verified"] is False
    assert prov["secret_reference"] == "ELEVENLABS_API_KEY"
    model = next(m for m in prov["models"] if m["model_key"] == "eleven_flash_v2_5")
    assert model["pitch"] is False and model["pronunciation"] is False
    assert set(model["settings"]) == {"speed", "stability", "similarity_boost", "style"}
    res = o.post(
        s(t, "/preview"), json={"text": "Hello", "voice_id": "VoiceAsha1"}, headers=csrf(o)
    )
    assert res.status_code == 503 and res.json()["error"]["code"] == "voice_provider_unconfigured"
    p = new_profile(o, t)
    rep = validated(o, t, p["id"])["validation_report"]
    assert checks(rep)["provider.key"] == "warning" and checks(rep)["voice.unverified"] == "warning"


def test_catalog_is_premade_only_with_real_filters(
    kb: dict[str, Any], eleven: FakeElevenLabs
) -> None:
    t, o, ag, v, other = kb["t"], kb["owner"], kb["agent"], kb["viewer"], kb["other"]
    cat = o.get(s(t, "/catalog")).json()
    assert [x["name"] for x in cat["items"]] == ["Asha", "Ravi"]  # the clone is never offered
    assert cat["refresh"]["ok"] is True and cat["facets"]["languages"] == ["en", "hi"]
    asha = cat["items"][0]
    assert asha["has_sample"] is True and "sample_url" not in asha
    assert cat["items"][1]["has_sample"] is False  # untrusted sample host dropped
    assert "test-elevenlabs" not in json.dumps(cat) + json.dumps(o.get(s(t, "/providers")).json())

    assert [x["name"] for x in o.get(s(t, "/catalog?language=hi")).json()["items"]] == ["Asha"]
    assert [x["name"] for x in o.get(s(t, "/catalog?gender=male")).json()["items"]] == ["Ravi"]
    assert [x["name"] for x in o.get(s(t, "/catalog?q=warm")).json()["items"]] == ["Asha"]
    assert o.get(s(t, "/catalog/Cloned3")).status_code == 404

    assert o.put(s(t, "/catalog/VoiceAsha1/favorite"), headers=csrf(o)).status_code == 204
    assert [x["name"] for x in o.get(s(t, "/catalog?favorites=true")).json()["items"]] == ["Asha"]
    assert ag.get(s(t, "/catalog?favorites=true")).json()["items"] == []  # per user
    assert ag.get(s(t, "/catalog/VoiceAsha1/sample")).content == b"ID3-provider-sample"
    assert o.get(s(t, "/catalog/VoiceRavi2/sample")).status_code == 404
    assert v.get(s(t, "/catalog")).status_code == 403
    assert other.get(s(t, "/catalog")).status_code in (403, 404)
    # Only one provider request despite several reads (TTL cache).
    assert sum(r.url.path == "/v2/voices" for r in eleven.requests) == 1
    assert ag.post(s(t, "/catalog/refresh"), headers=csrf(ag)).status_code == 403
    assert o.post(s(t, "/catalog/refresh"), headers=csrf(o)).json()["voice_count"] == 2


def test_preview_formats_quota_and_no_side_effects(
    kb: dict[str, Any], eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("VOICE_PREVIEW_MAX_REQUESTS", "2")
    get_settings.cache_clear()
    t, o, m, ag = kb["t"], kb["owner"], kb["manager"], kb["agent"]
    o.get(s(t, "/catalog"))
    req = {"text": "Namaste ji", "voice_id": "VoiceAsha1", "language": "hi", "gain_db": 3,
           "settings": {"speed": 1.1, "stability": 0.4, "similarity_boost": 0.9, "style": 0.2}}  # fmt: skip
    tel = m.post(s(t, "/preview"), json=req, headers=csrf(m))
    assert tel.status_code == 200, tel.text
    assert tel.headers["content-type"] == "audio/wav" and tel.content[:4] == b"RIFF"
    assert tel.headers["x-preview-remaining"] == "1" and tel.headers["cache-control"] == "no-store"
    sent = eleven.tts_bodies()[0]
    assert sent["voice_settings"] == {
        "stability": 0.4,
        "similarity_boost": 0.9,
        "style": 0.2,
        "speed": 1.1,
    }
    assert sent["language_code"] == "hi" and sent["model_id"] == "eleven_flash_v2_5"

    studio = m.post(s(t, "/preview"), json={**req, "output": "studio"}, headers=csrf(m))
    assert studio.headers["content-type"] == "audio/mpeg" and studio.content == b"ID3-mp3-preview"
    over = m.post(s(t, "/preview"), json=req, headers=csrf(m))
    assert over.status_code == 429 and over.json()["error"]["code"] == "voice_preview_quota"
    assert ag.post(s(t, "/preview"), json=req, headers=csrf(ag)).status_code == 403
    long = o.post(s(t, "/preview"), json={**req, "text": "x" * 301}, headers=csrf(o))
    assert long.status_code == 400
    bad = o.post(s(t, "/preview"), json={**req, "settings": {"speed": 1.5}}, headers=csrf(o))
    assert bad.status_code == 400 and "Speed" in bad.json()["error"]["message"]

    jobs = o.get(s(t, "/preview/jobs")).json()
    assert len(jobs) == 2 and "Namaste" not in json.dumps(jobs)
    assert db_session.execute(text("SELECT count(*) FROM telephony_calls")).scalar() == 0
    usage = o.get(s(t, "/preview/usage")).json()
    assert usage["used_24h"] == 2 and usage["remaining"] == 0 and usage["retention_s"] == 0


def test_provider_failure_is_reported_not_hidden(
    kb: dict[str, Any], eleven: FakeElevenLabs
) -> None:
    t, o = kb["t"], kb["owner"]
    o.get(s(t, "/catalog"))
    eleven.tts_status = 429
    res = o.post(s(t, "/preview"), json={"text": "Hi", "voice_id": "VoiceAsha1"}, headers=csrf(o))
    assert res.status_code == 503 and res.json()["error"]["code"] == "voice_preview_rate_limited"
    assert o.get(s(t, "/preview/jobs")).json()[0]["status"] == "failed"
    assert o.get(s(t, "/preview/usage")).json()["used_24h"] == 0  # failures do not use quota


def test_profile_lifecycle_versions_and_rollback(
    kb: dict[str, Any], eleven: FakeElevenLabs, db_session: Session
) -> None:
    t, o, m, ag, other = kb["t"], kb["owner"], kb["manager"], kb["agent"], kb["other"]
    o.get(s(t, "/catalog"))
    p = new_profile(m, t)
    assert p["status"] == "draft" and p["voice_name"] == "Asha"
    assert ag.post(s(t, "/profiles"), json={"name": "Nope"}, headers=csrf(ag)).status_code == 403
    assert [x["name"] for x in ag.get(s(t, "/profiles")).json()] == ["Asha formal"]
    stale = m.put(s(t, f"/profiles/{p['id']}/configuration"),
                  json={"revision": 1, "configuration": PROFILE}, headers=csrf(m))  # fmt: skip
    assert stale.status_code == 409
    bad = m.put(s(t, f"/profiles/{p['id']}/configuration"),
                json={"revision": p["draft_revision"], "configuration": {**PROFILE, "pitch": 3}},
                headers=csrf(m))  # fmt: skip
    assert bad.status_code == 400  # no pitch field exists

    rep = validated(m, t, p["id"])["validation_report"]
    assert rep["status"] == "passed", rep
    assert checks(rep)["controls.pitch"] == "info"
    assert publish(m, t, p["id"]).status_code == 403  # managers cannot publish
    v1 = publish(o, t, p["id"]).json()
    assert v1["version_number"] == 1 and v1["capability_snapshot"]["model"]["pitch"] is False

    slow = copy.deepcopy(PROFILE)
    slow["settings"]["speed"] = 0.75
    cur = o.get(s(t, f"/profiles/{p['id']}")).json()
    o.put(s(t, f"/profiles/{p['id']}/configuration"),
          json={"revision": cur["draft_revision"], "configuration": slow}, headers=csrf(o))  # fmt: skip
    assert (
        checks(validated(o, t, p["id"])["validation_report"])["controls.speed_extreme"] == "warning"
    )
    noack = publish(o, t, p["id"], ack=False)
    assert noack.json()["error"]["code"] == "voice_profile_warnings_unacknowledged"
    v2 = publish(o, t, p["id"]).json()
    assert v2["version_number"] == 2 and v2["change_count"] == 1

    mp3 = {**PROFILE, "output": {"format": "mp3_44100_128"}}
    cur = o.get(s(t, f"/profiles/{p['id']}")).json()
    o.put(s(t, f"/profiles/{p['id']}/configuration"),
          json={"revision": cur["draft_revision"], "configuration": mp3}, headers=csrf(o))  # fmt: skip
    assert checks(validated(o, t, p["id"])["validation_report"])["output.transport"] == "blocked"
    assert publish(o, t, p["id"]).json()["error"]["code"] == "voice_profile_validation_blocked"

    rb = o.post(
        s(t, f"/profiles/{p['id']}/rollback"), json={"version_id": v1["id"]}, headers=csrf(o)
    ).json()
    assert rb["version_number"] == 3 and rb["source_version_id"] == v1["id"]
    assert rb["configuration"]["settings"]["speed"] == 1.0
    versions = o.get(s(t, f"/profiles/{p['id']}/versions")).json()
    assert [x["version_number"] for x in versions] == [3, 2, 1] and versions[0]["current"]
    assert (
        o.get(s(t, f"/profiles/{p['id']}/diff?from={v1['id']}&to={v2['id']}")).json()["count"] == 1
    )

    with pytest.raises(DBAPIError, match="immutable"):
        db_session.execute(text("UPDATE voice_profile_versions SET version_number = 9"))
    db_session.rollback()

    assert other.get(s(t, f"/profiles/{p['id']}")).status_code in (403, 404)
    assert other.get(s(kb["other_t"], f"/profiles/{p['id']}")).status_code == 404
    assert (
        o.delete(s(t, f"/profiles/{p['id']}"), headers=csrf(o)).json()["error"]["code"]
        == "voice_profile_has_versions"
    )
    assert (
        o.post(s(t, f"/profiles/{p['id']}/disable"), headers=csrf(o)).json()["status"] == "disabled"
    )
    assert [x["profile_id"] for x in o.get(s(t, "/bindable")).json()] == []
    assert (
        o.post(s(t, f"/profiles/{p['id']}/enable"), headers=csrf(o)).json()["status"] == "published"
    )
    assert (
        o.post(s(t, f"/profiles/{p['id']}/archive"), headers=csrf(o)).json()["status"] == "archived"
    )


def test_workspace_provider_settings(kb: dict[str, Any], eleven: FakeElevenLabs) -> None:
    t, o, m = kb["t"], kb["owner"], kb["manager"]
    o.get(s(t, "/catalog"))
    body = {
        "enabled": True,
        "allowed_models": ["eleven_flash_v2_5"],
        "default_model": "eleven_flash_v2_5",
    }
    assert (
        m.put(s(t, "/providers/elevenlabs/settings"), json=body, headers=csrf(m)).status_code == 403
    )
    res = o.put(s(t, "/providers/elevenlabs/settings"), json=body, headers=csrf(o)).json()
    assert res["allowed_models"] == ["eleven_flash_v2_5"]
    unknown = o.put(s(t, "/providers/elevenlabs/settings"),
                    json={**body, "allowed_models": ["eleven_v9"]}, headers=csrf(o))  # fmt: skip
    assert unknown.json()["error"]["code"] == "voice_model_not_allowed"

    turbo = new_profile(o, t, cfg={**PROFILE, "model": "eleven_turbo_v2_5"})
    assert (
        checks(validated(o, t, turbo["id"])["validation_report"])["model.not_allowed"] == "blocked"
    )
    multi = {**PROFILE, "model": "eleven_multilingual_v2"}
    o.put(s(t, "/providers/elevenlabs/settings"),
          json={**body, "allowed_models": ["eleven_flash_v2_5", "eleven_multilingual_v2"]}, headers=csrf(o))  # fmt: skip
    p2 = new_profile(o, t, "Slow model", multi)
    assert checks(validated(o, t, p2["id"])["validation_report"])["model.latency"] == "warning"
    o.put(s(t, "/providers/elevenlabs/settings"), json={**body, "enabled": False}, headers=csrf(o))
    assert checks(validated(o, t, p2["id"])["validation_report"])["provider.disabled"] == "blocked"
    prev = o.post(s(t, "/preview"), json={"text": "Hi", "voice_id": "VoiceAsha1"}, headers=csrf(o))
    assert prev.json()["error"]["code"] == "voice_provider_disabled"
