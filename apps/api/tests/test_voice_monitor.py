"""Phase 8.8 — voice session monitor & diagnostics (spec §17, §18, §20): session list
and filters, detail with redacted events, transcript access gated by permission,
tenant isolation, terminate (provider hangup), pooled latency percentiles from real
samples only, live provider checks and transcript retention."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.models_telephony import TelephonyCall
from app.db.models_voice import VoiceSession, VoiceTurn
from app.services.voice import metrics as m
from app.services.voice import runtime as rt
from app.services.voice import sessions as vs
from app.services.voice.policy import SessionPolicy
from tests.auth_helpers import csrf, workspace_id
from tests.test_telephony import connected_provider, from_number
from tests.test_telephony import tel as _tel_fixture

tel = _tel_fixture
POLICY = SessionPolicy(
    disclosure_text="Hello, this is an AI assistant for Tel Co.", persist_transcripts=True
)


def v(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}/voice{path}"


def _session(
    db: Session, tel_: dict[str, Any], *, state: str, samples: list[float] | None = None
) -> VoiceSession:
    t, o = tel_["t"], tel_["owner"]
    if "provider" not in tel_:  # one provider per test; each session gets its own call
        tel_["provider"] = connected_provider(o, t)
        tel_["number"] = from_number(o, t)
    call = o.post(
        f"/api/v1/tenants/{t}/telephony/calls",
        json={
            "provider_id": tel_["provider"]["id"],
            "from_number_id": tel_["number"],
            "to": "+14155550123",
            "idempotency_key": uuid.uuid4().hex,
        },
        headers=csrf(o),
    ).json()
    c = db.get(TelephonyCall, uuid.UUID(call["id"]))
    assert c is not None
    s, _ = vs.issue_session(
        db, tenant_id=c.tenant_id, call=c, created_by=None, environment="test", policy=POLICY
    )
    s.state = state
    if state in ("completed", "failed"):
        s.started_at = datetime.now(UTC) - timedelta(seconds=42)
        s.ended_at = datetime.now(UTC)
        s.termination_reason = "stream_stopped" if state == "completed" else "failures"
        s.counters = {"llm_error": 2} if state == "failed" else {"caller_turns": 3}
    if samples:
        s.latency_summary = {"response_ms": {**m.summarise(samples).as_dict(), "samples": samples}}
    db.add(VoiceTurn(tenant_id=s.tenant_id, session_id=s.id, seq=1, speaker="caller",
                     text_redacted="my number is [number]", turn_state="final"))  # fmt: skip
    db.commit()
    return s


@pytest.mark.db
def test_list_detail_transcript_permission_and_isolation(
    tel: dict[str, Any], db_session: Session
) -> None:
    t, o, mgr = tel["t"], tel["owner"], tel["manager"]
    done = _session(
        db_session, tel, state="completed", samples=[800.0, 900.0, 1000.0, 1100.0, 1200.0]
    )
    live = _session(db_session, tel, state="listening")
    failed = _session(db_session, tel, state="failed")

    all_ = o.get(v(t, "/sessions")).json()
    assert all_["total"] == 3 and all_["items"][0]["id"] == str(failed.id)  # newest first
    assert [i["id"] for i in o.get(v(t, "/sessions?state=active")).json()["items"]] == [
        str(live.id)
    ]
    assert o.get(v(t, "/sessions?state=failed")).json()["items"][0]["error"] is None
    row = next(i for i in all_["items"] if i["id"] == str(done.id))
    assert row["duration_s"] == 42 and row["response_ms_p50"] == 1000.0
    assert row["llm"] == "anthropic/claude-opus-5-5" and row["active"] is False

    detail = o.get(v(t, f"/sessions/{done.id}")).json()
    assert detail["latency"]["response_ms"]["p50"] == 1000.0
    assert "samples" not in detail["latency"]["response_ms"]  # raw samples stay internal
    assert detail["transcript_stored"] is True
    assert detail["transcript"] == [
        {"seq": 1, "speaker": "caller", "text": "my number is [number]", "interrupted": False}
    ]
    assert detail["events"][0]["event_type"] == "session.created"
    # Managers see sessions, never transcripts.
    mdetail = mgr.get(v(t, f"/sessions/{done.id}")).json()
    assert mdetail["transcript"] is None and mdetail["session"]["id"] == str(done.id)

    other_t = workspace_id(o, "Voice Other", "voice-other")
    assert o.get(v(other_t, f"/sessions/{done.id}")).status_code == 404
    assert o.get(v(other_t, "/sessions")).json()["total"] == 0


@pytest.mark.db
def test_terminate_hangs_up_live_sessions_only(tel: dict[str, Any], db_session: Session) -> None:
    t, o, fake = tel["t"], tel["owner"], tel["fake"]
    live = _session(db_session, tel, state="speaking")
    res = o.post(v(t, f"/sessions/{live.id}/terminate"), headers=csrf(o))
    assert res.status_code == 200, res.text
    call = db_session.get(TelephonyCall, live.call_id)
    assert call is not None and fake.calls[call.provider_call_id]["status"] in (
        "canceled",
        "completed",
    )
    audit = {r[0] for r in db_session.execute(text("SELECT event_type FROM tenant_audit_events"))}
    assert "voice.session.terminated" in audit

    done = _session(db_session, tel, state="completed")
    assert (
        o.post(v(t, f"/sessions/{done.id}/terminate"), headers=csrf(o)).json()["error"]["code"]
        == "voice_session_ended"
    )
    assert o.post(v(t, f"/sessions/{uuid.uuid4()}/terminate"), headers=csrf(o)).status_code == 404


@pytest.mark.db
def test_diagnostics_pool_real_samples_only(tel: dict[str, Any], db_session: Session) -> None:
    t, o = tel["t"], tel["owner"]
    _session(db_session, tel, state="completed", samples=[100.0, 200.0, 300.0])
    _session(db_session, tel, state="failed", samples=[400.0, 500.0, 600.0, 700.0])
    _session(db_session, tel, state="listening")
    d = o.get(v(t, "/diagnostics?hours=24")).json()
    assert d["sessions"] == 3 and d["by_state"] == {"completed": 1, "failed": 1, "listening": 1}
    assert d["by_reason"] == {"stream_stopped": 1, "failures": 1}
    lat = d["latency"]["response_ms"]
    assert lat["count"] == 7 and lat["p50"] == 400.0 and lat["p95"] == 700.0  # pooled, not averaged
    assert d["errors"] == {"llm_error": 2}


def test_aggregate_never_invents_percentiles() -> None:
    assert m.aggregate([]) == {}
    few = m.aggregate([{"response_ms": {"samples": [100.0, 200.0]}}, {"bogus": {"samples": [1.0]}}])
    assert few == {"response_ms": {"count": 2, "p50": None, "p90": None, "p95": None, "max": 200.0}}


@pytest.mark.db
def test_engine_check_and_verified_status(
    tel: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    t, o, mgr = tel["t"], tel["owner"], tel["manager"]
    res = o.post(v(t, "/engine/check"), json={"voice_id": "Voice1"}, headers=csrf(o))
    assert res.status_code == 503  # no keys: nothing to check
    for k in ("DEEPGRAM_API_KEY", "ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY"):
        monkeypatch.setenv(k, "x")
    get_settings.cache_clear()
    monkeypatch.setattr(rt, "_LAST_CHECK", {})
    assert o.get(v(t, "/engine")).json()["components"]["stt"]["verified"] is False

    async def fake_check(voice_id: str) -> dict[str, Any]:
        now = 1_000_000.0
        rt._LAST_CHECK.update(
            {
                "stt": {"ok": True, "code": None, "message": None, "checked_at": now},
                "llm": {
                    "ok": False,
                    "code": "auth_failed",
                    "message": "The language model rejected the API key.",
                    "checked_at": now,
                },
                "tts": {"ok": True, "code": None, "message": None, "checked_at": now},
            }
        )
        return rt._LAST_CHECK

    monkeypatch.setattr(rt, "check_providers", fake_check)
    out = o.post(v(t, "/engine/check"), json={"voice_id": "Voice1"}, headers=csrf(o)).json()
    assert out["llm"] == {
        "ok": False,
        "code": "auth_failed",
        "message": "The language model rejected the API key.",
    }
    assert (
        mgr.post(v(t, "/engine/check"), json={"voice_id": "Voice1"}, headers=csrf(mgr)).status_code
        == 403
    )
    assert rt.verified("stt", now=1_000_100.0) and not rt.verified("llm", now=1_000_100.0)
    assert not rt.verified("stt", now=1_000_000.0 + rt.CHECK_VALID_FOR + 1)  # checks expire


@pytest.mark.db
def test_transcript_retention_purge(tel: dict[str, Any], db_session: Session) -> None:
    s = _session(db_session, tel, state="completed")
    db_session.execute(text("UPDATE voice_turns SET created_at = now() - interval '40 days'"))
    db_session.add(
        VoiceTurn(
            tenant_id=s.tenant_id,
            session_id=s.id,
            seq=2,
            speaker="ai",
            text_redacted="recent",
            turn_state="final",
        )
    )
    db_session.commit()
    from tests.test_telephony import _app_session

    app_db = _app_session()
    try:
        assert vs.purge_transcripts(app_db, older_than_days=30) == 1
    finally:
        app_db.close()
    left = [r[0] for r in db_session.execute(text("SELECT text_redacted FROM voice_turns"))]
    assert left == ["recent"]
    with pytest.raises(ValueError):
        vs.purge_transcripts(db_session, older_than_days=0)
