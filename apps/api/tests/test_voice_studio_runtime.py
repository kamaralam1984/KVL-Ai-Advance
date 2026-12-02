# ruff: noqa: E501
"""Phase 11.7 — voice profiles in agents and the Phase 8 runtime: an agent binds a
published profile *version*; its published version pins it; AI test calls use the
profile's voice, model, settings and gain and record the pinned version on the
session; newer profile versions never change a published agent; disabled profiles
refuse new calls (no fallback voice); language mismatches block publishing."""

from __future__ import annotations

import copy
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf
from tests.test_agents import GOOD, a
from tests.test_agents_runtime import publish as publish_agent
from tests.test_telephony import connected_provider, from_number
from tests.test_telephony import tel as _tel_fixture
from tests.test_voice_calls import CUSTOMER, body, v
from tests.test_voice_calls import keys as _keys_fixture
from tests.test_voice_studio import PROFILE, FakeElevenLabs, new_profile, s
from tests.test_voice_studio import publish as publish_profile

tel = _tel_fixture
keys = _keys_fixture
pytestmark = pytest.mark.db


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, keys: None) -> FakeElevenLabs:
    from app.services.voice_studio import catalog

    f = FakeElevenLabs()
    monkeypatch.setitem(catalog._TEST_TRANSPORT, "elevenlabs", httpx.MockTransport(f))
    return f


def checks(agent: dict[str, Any]) -> dict[str, str]:
    return {c["id"]: c["severity"] for c in agent["validation_report"]["checks"]}


def test_agent_binding_pins_profile_version_into_calls(
    tel: dict[str, Any], fake: FakeElevenLabs, db_session: Session
) -> None:
    t, o = tel["t"], tel["owner"]
    o.get(s(t, "/catalog"))
    prof = new_profile(o, t, cfg={**PROFILE, "language": "multi", "model": "eleven_turbo_v2_5"})
    pv1 = publish_profile(o, t, prof["id"]).json()
    bindable = o.get(s(t, "/bindable")).json()
    assert bindable[0]["version_id"] == pv1["id"]

    cfg = copy.deepcopy(GOOD)
    cfg["voice"] = {"profile_id": prof["id"], "version_id": pv1["id"]}
    agent = o.post(a(t), json={"name": "Voice agent"}, headers=csrf(o)).json()
    av1 = publish_agent(o, t, agent["id"], cfg)
    assert av1["configuration"]["voice"]["version_id"] == pv1["id"]
    assert av1["validation_report"]["status"] != "blocked"

    p, num = connected_provider(o, t), from_number(o, t)
    req = body(p, num, to=CUSTOMER, agent_id=agent["id"], voice_id="", voice_speed=0.7)
    req.pop("disclosure_text")
    res = o.post(v(t, "/test-calls"), json=req, headers=csrf(o))
    assert res.status_code == 201, res.text
    row = db_session.execute(
        text(
            "SELECT voice_profile_version_id, runtime_config, tts_model_key FROM voice_sessions WHERE id = :i"
        ),
        {"i": res.json()["session_id"]},
    ).one()
    assert str(row[0]) == pv1["id"] and row[2] == "eleven_turbo_v2_5"
    rc = row[1]
    assert rc["voice_id"] == "VoiceAsha1" and rc["tts_model"] == "eleven_turbo_v2_5"
    assert rc["voice_speed"] == 1.0 and rc["output_gain_db"] == 1.5  # profile wins over knobs
    assert rc["voice_profile_version_id"] == pv1["id"]

    # A new profile version does not change the published agent.
    cur = o.get(s(t, f"/profiles/{prof['id']}")).json()
    o.put(s(t, f"/profiles/{prof['id']}/configuration"),
          json={"revision": cur["draft_revision"], "configuration": {**PROFILE, "language": "multi", "gain_db": -3}},
          headers=csrf(o))  # fmt: skip
    pv2 = publish_profile(o, t, prof["id"]).json()
    again = o.post(v(t, "/test-calls"), json={**req, "idempotency_key": "x" * 20}, headers=csrf(o))
    pinned = db_session.execute(
        text("SELECT voice_profile_version_id, runtime_config FROM voice_sessions WHERE id = :i"),
        {"i": again.json()["session_id"]},
    ).one()
    assert str(pinned[0]) == pv1["id"] and pinned[1]["output_gain_db"] == 1.5
    val = o.post(a(t, f"/{agent['id']}/validate"), headers=csrf(o)).json()
    assert checks(val)["voice.newer"] == "warning"

    # Ad-hoc calls may use a profile's current version directly.
    adhoc = body(p, num, to=CUSTOMER, voice_id="", voice_profile_id=prof["id"])
    res = o.post(v(t, "/test-calls"), json=adhoc, headers=csrf(o))
    assert res.status_code == 201, res.text
    got = db_session.execute(
        text("SELECT voice_profile_version_id FROM voice_sessions WHERE id = :i"),
        {"i": res.json()["session_id"]},
    ).scalar()
    assert str(got) == pv2["id"]

    # Disabled profile: new calls are refused (no silent fallback voice).
    o.post(s(t, f"/profiles/{prof['id']}/disable"), headers=csrf(o))
    refused = o.post(
        v(t, "/test-calls"), json={**req, "idempotency_key": "y" * 20}, headers=csrf(o)
    )
    assert refused.json()["error"]["code"] == "voice_profile_unavailable"
    assert "disabled" in refused.json()["error"]["message"]
    val = o.post(a(t, f"/{agent['id']}/validate"), headers=csrf(o)).json()
    assert checks(val)["voice.status"] == "blocked"


def test_language_mismatch_blocks_agent_publish(tel: dict[str, Any], fake: FakeElevenLabs) -> None:
    t, o = tel["t"], tel["owner"]
    o.get(s(t, "/catalog"))
    prof = new_profile(o, t, cfg={**PROFILE, "language": "en"})
    pv = publish_profile(o, t, prof["id"]).json()
    cfg = copy.deepcopy(GOOD)
    cfg["language"] = {"primary": "hi", "allowed": ["hi"]}
    cfg["voice"] = {"profile_id": prof["id"], "version_id": pv["id"]}
    agent = o.post(a(t), json={"name": "Hindi agent"}, headers=csrf(o)).json()
    o.put(
        a(t, f"/{agent['id']}/configuration"),
        json={"revision": 1, "configuration": cfg},
        headers=csrf(o),
    )
    val = o.post(a(t, f"/{agent['id']}/validate"), headers=csrf(o)).json()
    assert checks(val)["voice.language"] == "blocked"
    res = o.post(a(t, f"/{agent['id']}/publish"),
                 json={"revision": val["draft_revision"], "acknowledge_warnings": True}, headers=csrf(o))  # fmt: skip
    assert res.json()["error"]["code"] == "agent_validation_blocked"
    # A version id from another profile is rejected.
    cfg["language"] = {"primary": "multi", "allowed": ["en", "hi"]}
    cfg["voice"]["version_id"] = "00000000-0000-4000-8000-000000000000"
    o.put(a(t, f"/{agent['id']}/configuration"),
          json={"revision": val["draft_revision"], "configuration": cfg}, headers=csrf(o))  # fmt: skip
    assert (
        checks(o.post(a(t, f"/{agent['id']}/validate"), headers=csrf(o)).json())["voice.version"]
        == "blocked"
    )
