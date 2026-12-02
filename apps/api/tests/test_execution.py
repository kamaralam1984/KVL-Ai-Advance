# ruff: noqa: E501
"""Phase 14 — Auto Dialing Engine (spec §24). Twilio is emulated (FakeTwilio /
httpx.MockTransport, signed callbacks); the AI runtime's session outcome is written the
way the Phase 8 media-stream handler writes it. No real network, account or phone.

Covers: policy unit rules (state machine, contact windows, retry, outcome mapping),
dry-run preview (no calls), start authorization + idempotency + one live run, queue
creation with live revalidation, dispatch through the provider adapter with the pinned
agent/voice version, callbacks → attempt outcomes → bounded retries, opt-out, DNC
revalidation right before dispatch, concurrency limit, pause/resume, workspace emergency
stop (permissioned clear, no auto resume), cancel (late callbacks never reopen jobs),
lease recovery without double dispatch, ambiguous provider result (never re-sent),
limits RBAC/validation, append-only event log, Phase 13 guard and tenant isolation."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.services.campaigns.schema import AttemptPolicy, Policy, Schedule
from app.services.execution import policy as pol
from tests.auth_helpers import csrf
from tests.test_agents import GOOD, a
from tests.test_agents_runtime import publish as publish_agent
from tests.test_campaigns import set_lead
from tests.test_telephony import _hook, connected_provider, from_number
from tests.test_telephony import tel as _tel_fixture
from tests.test_voice_calls import keys as _keys_fixture
from tests.test_voice_studio import PROFILE, FakeElevenLabs, new_profile, s
from tests.test_voice_studio import publish as publish_profile

tel = _tel_fixture
keys = _keys_fixture

IST = "Asia/Kolkata"


# ------------------------------------------------------------------ unit: policy (no DB)


def test_run_state_machine() -> None:
    assert pol.run_transition("pause", "running") == "pausing"
    assert pol.run_transition("resume", "paused") == "running"
    assert pol.run_transition("resume", "running") is None
    assert pol.run_transition("cancel", "completed") is None
    assert pol.run_transition("emergency_stop", "draining") == "paused"
    assert pol.run_transition("drain", "paused") == "draining"


def test_contact_windows() -> None:
    sch = Schedule(
        timezone=IST,
        days=["mon", "tue", "wed", "thu", "fri"],
        windows=[{"start": "10:00", "end": "18:00"}],
    )
    wp = Policy(earliest="09:00", latest="21:00")
    # Monday 2026-11-30 11:00 IST = 05:30 UTC → open
    mon_11 = datetime(2026, 11, 30, 5, 30, tzinfo=UTC)
    assert pol.window_state(mon_11, sch, wp, IST).open
    # 19:00 IST → closed, next opens Tuesday 10:00 IST
    w = pol.window_state(datetime(2026, 11, 30, 13, 30, tzinfo=UTC), sch, wp, IST)
    assert not w.open and w.reason == "OUTSIDE_CONTACT_WINDOW"
    assert w.next_open == datetime(2026, 12, 1, 4, 30, tzinfo=UTC)
    # Friday evening → Monday (weekend skipped)
    w = pol.window_state(datetime(2026, 12, 4, 13, 30, tzinfo=UTC), sch, wp, IST)
    assert w.next_open == datetime(2026, 12, 7, 4, 30, tzinfo=UTC)
    # Contact-local: the same instant is 22:00 in Los Angeles the day before → closed
    assert not pol.window_state(mon_11, sch, wp, "America/Los_Angeles").open
    # Unknown time zone never dispatches
    assert pol.window_state(mon_11, sch, wp, None).reason == "UNKNOWN_TIMEZONE"
    # Workspace policy narrows the window (12:00 earliest) and blackout dates skip a day
    narrow = Policy(earliest="12:00", latest="21:00")
    assert not pol.window_state(mon_11, sch, narrow, IST).open
    black = sch.model_copy(update={"blackout_dates": [date(2026, 11, 30)]})
    assert pol.window_state(mon_11, black, wp, IST).next_open == datetime(
        2026, 12, 1, 4, 30, tzinfo=UTC
    )
    ended = sch.model_copy(update={"end_date": date(2026, 11, 29)})
    assert pol.window_state(mon_11, ended, wp, IST).reason == "SCHEDULE_ENDED"


def test_retry_decision_and_outcome_mapping() -> None:
    ap = AttemptPolicy(max_attempts=2, min_interval_hours=4, retryable=["no_answer", "busy"])
    end = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
    d = pol.decide_retry("no_answer", 1, ap, end)
    assert d["retry"] and d["next_eligible_at"] == (end + timedelta(hours=4)).isoformat()
    assert not pol.decide_retry("no_answer", 2, ap, end)["retry"]  # bounded
    assert not pol.decide_retry("provider_failure", 1, ap, end)[
        "retry"
    ]  # 'failed' not in this policy
    for never in (
        "opt_out",
        "answered",
        "technical_failure",
        "unknown",
        "handoff",
        "invalid_number",
    ):
        assert not pol.decide_retry(never, 1, ap, end)["retry"]

    class S:
        def __init__(self, started: bool, reason: str | None = None, state: str = "ended") -> None:
            self.started_at = datetime.now(UTC) if started else None
            self.termination_reason, self.state = reason, state

    assert pol.map_call("ringing", None, None, None).status == "ringing"
    assert pol.map_call("in_progress", None, S(False), None).status == "runtime_connecting"
    assert pol.map_call("in_progress", None, S(True), None).status == "in_call"
    assert pol.map_call("completed", None, S(True, "opt_out"), None).outcome == "opt_out"
    assert (
        pol.map_call("completed", None, S(False), None).outcome == "technical_failure"
    )  # answered, AI never connected
    assert (
        pol.map_call("completed", None, S(True, "stream_stopped"), "qualified").outcome
        == "completed_goal"
    )
    assert pol.map_call("failed", "invalid_destination", None, None).outcome == "invalid_number"
    assert pol.map_call("unknown", None, None, None).status == "unknown"  # never assumed


def test_lead_revalidation_codes() -> None:
    class L:
        archived_at = None
        phone_e164 = "+919876543210"
        do_not_contact = False
        consent_status = "granted"
        contact_eligibility = "eligible"

    lead = L()
    assert pol.lead_problem(lead, "+919876543210") is None
    lead.consent_status = "unknown"
    assert pol.lead_problem(lead, "+919876543210") == "NO_VALID_CONSENT"  # never inferred
    lead.consent_status, lead.do_not_contact = "granted", True
    assert pol.lead_problem(lead, "+919876543210") == "DNC_SUPPRESSED"
    lead.do_not_contact = False
    assert (
        pol.lead_problem(lead, "+919800000000") == "CONTACT_NOT_ELIGIBLE"
    )  # phone changed since snapshot
    assert pol.lead_problem(None, "+919876543210") == "INVALID_CONTACT"


# ------------------------------------------------------------------ API + worker (DB)


def x(t: str, path: str) -> str:
    return f"/api/v1/tenants/{t}{path}"


def tick(n: int = 1) -> list[str | None]:
    from app.db.session import _session_factory
    from app.services.execution import engine

    return [engine.run_once(_session_factory()) for _ in range(n)]


def hook(
    tel: dict[str, Any], p: dict[str, Any], sid: str, status: str, seq: int, **kw: str
) -> None:
    res = _hook(
        tel,
        p["id"],
        {
            "CallSid": sid,
            "CallStatus": status,
            "SequenceNumber": str(seq),
            "To": "+919876543210",
            "From": "+14155550100",
            **kw,
        },
    )
    assert res.status_code in (200, 204), res.text


def lead(c: Any, t: str, first: str, phone: str) -> str:
    res = c.post(
        x(t, "/crm/leads?allow_duplicate=true"),
        json={"first_name": first, "phone": phone},
        headers=csrf(c),
    )
    assert res.status_code in (200, 201), res.text
    return str(res.json()["id"] if "id" in res.json() else res.json()["lead"]["id"])


@pytest.fixture
def dial(
    tel: dict[str, Any], keys: None, monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> dict[str, Any]:
    """Approved AI campaign (agent + pinned voice), three consented Indian leads, an
    active production provider. Contact windows are forced open (the clock is real)."""
    from app.services.voice_studio import catalog

    monkeypatch.setitem(
        catalog._TEST_TRANSPORT, "elevenlabs", httpx.MockTransport(FakeElevenLabs())
    )
    monkeypatch.setattr(
        pol, "window_state", lambda now, *a_, **k: pol.WindowState(True, None, None, now.date())
    )
    t, o, m = tel["t"], tel["owner"], tel["manager"]
    o.get(s(t, "/catalog"))
    prof = new_profile(o, t, cfg={**PROFILE, "language": "multi"})
    pv = publish_profile(o, t, prof["id"]).json()
    cfg = copy.deepcopy(GOOD)
    cfg["voice"] = {"profile_id": prof["id"], "version_id": pv["id"]}
    agent = o.post(a(t), json={"name": "Dialer agent"}, headers=csrf(o)).json()
    av = publish_agent(o, t, agent["id"], cfg)
    people = {"asha": lead(o, t, "Asha", "+919876543210"), "ravi": lead(o, t, "Ravi", "+919812345678"),
              "chitra": lead(o, t, "Chitra", "+919811111111")}  # fmt: skip
    for lid in people.values():
        set_lead(db_session, lid, consent_status="granted")
    camp = o.post(
        x(t, "/campaigns"),
        json={"name": "Demo dialer", "campaign_type": "ai_outbound", "objective": "Book demos"},
        headers=csrf(o),
    ).json()
    cur = o.get(x(t, f"/campaigns/{camp['id']}")).json()
    conf = {"goals": {"primary": "Book a free demo", "outcomes": [{"key": "booked", "label": "Booked", "success": True}]},
            "agent": {"agent_id": agent["id"], "version_id": av["id"]},
            "audience": {"type": "lead_ids", "lead_ids": list(people.values())},
            "schedule": {"timezone": IST, "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "windows": [{"start": "09:00", "end": "21:00"}]},
            "attempt_policy": {"max_attempts": 2, "attempts_per_day": 2, "min_interval_hours": 1, "retryable": ["no_answer", "busy"]}}  # fmt: skip
    r = o.patch(
        x(t, f"/campaigns/{camp['id']}"),
        json={"revision": cur["revision"], "configuration": conf},
        headers=csrf(o),
    )
    assert r.status_code == 200, r.text
    o.post(x(t, f"/campaigns/{camp['id']}/audience/snapshot"), json={}, headers=csrf(o))
    d = o.post(x(t, f"/campaigns/{camp['id']}/validate"), headers=csrf(o)).json()
    assert d["status"] == "ready", [
        c for c in d["last_validation"]["checks"] if c["severity"] == "blocked"
    ]
    m.post(
        x(t, f"/campaigns/{camp['id']}/submit-approval"),
        json={"acknowledge_warnings": True},
        headers=csrf(m),
    )
    d = o.post(x(t, f"/campaigns/{camp['id']}/approve"), json={}, headers=csrf(o)).json()
    assert d["status"] == "approved", d
    p = connected_provider(o, t)
    return {
        **tel,
        "cid": camp["id"],
        "p": p,
        "num": from_number(o, t),
        "people": people,
        "agent_version": av["id"],
        "voice_version": pv["id"],
    }


def start_body(d: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"provider_id": d["p"]["id"], "from_number_id": d["num"], "mode": "sequential", "max_duration_hours": 8,
            "idempotency_key": "run-" + uuid.uuid4().hex[:12], "confirm": True, "acknowledge_warnings": True, **kw}  # fmt: skip


def calls(db: Session) -> int:
    return int(db.execute(text("SELECT count(*) FROM telephony_calls")).scalar() or 0)


@pytest.mark.db
def test_preview_start_dispatch_outcomes_and_controls(
    dial: dict[str, Any], db_session: Session
) -> None:
    t, o, m, cid, fake = dial["t"], dial["owner"], dial["manager"], dial["cid"], dial["fake"]
    ex = x(t, f"/campaigns/{cid}/execution")

    # Dry run: blocked without a route; with a route it lists live eligibility. No call.
    pv = m.post(ex + "/preview", json={}, headers=csrf(m)).json()
    assert (
        pv["blocked"]
        and pv["calls_placed"] == 0
        and any(c["key"] == "provider" for c in pv["checks"])
    )
    pv = m.post(
        ex + "/preview",
        json={"provider_id": dial["p"]["id"], "from_number_id": dial["num"], "mode": "parallel"},
        headers=csrf(m),
    ).json()
    st = {c["key"]: c["status"] for c in pv["checks"]}
    assert not pv["blocked"], pv["checks"]
    assert st["runtime"] == "ok" and st["provider"] == "ok" and st["agent.version"] == "ok"
    assert (
        pv["audience"]["eligible_now"] == 3
        and pv["agent"]["version"] == 1
        and pv["estimate"] is None
    )
    sandbox = m.post(
        ex + "/preview",
        json={"provider_id": dial["p"]["id"], "from_number_id": dial["num"], "mode": "sandbox"},
        headers=csrf(m),
    ).json()
    assert sandbox["blocked"]  # production credentials + no sandbox destinations
    assert calls(db_session) == 0 and fake.creates == 0

    # Start: confirmation + warnings acknowledgement + idempotency + one live run.
    body = start_body(dial)
    assert (
        m.post(ex + "/start", json={**body, "acknowledge_warnings": False}, headers=csrf(m)).json()[
            "error"
        ]["code"]
        == "execution_warnings_unacknowledged"
    )
    viewer_like = o.post(
        ex + "/start", json={k: v for k, v in body.items() if k != "confirm"}, headers=csrf(o)
    )
    assert viewer_like.status_code == 422  # confirm is required
    res = m.post(ex + "/start", json=body, headers=csrf(m))
    assert res.status_code == 201, res.text
    run = res.json()["run"]
    again = m.post(ex + "/start", json=body, headers=csrf(m))
    assert again.status_code == 200 and again.json()["run"]["id"] == run["id"]
    second = m.post(ex + "/start", json=start_body(dial), headers=csrf(m))
    assert second.status_code == 409 and second.json()["error"]["code"] == "execution_blocked"
    assert o.get(x(t, f"/campaigns/{cid}")).json()["status"] == "active"
    # The Phase 13 controls defer to the run while it is live.
    assert (
        m.post(x(t, f"/campaigns/{cid}/pause"), json={}, headers=csrf(m)).json()["error"]["code"]
        == "execution_live"
    )
    jobs = m.get(x(t, f"/campaigns/{cid}/jobs")).json()["items"]
    assert (
        len(jobs) == 3
        and {j["status"] for j in jobs} == {"queued"}
        and all("•" in j["phone"] for j in jobs)
    )

    # Ravi is flagged DNC after start: revalidated right before his dispatch.
    set_lead(db_session, dial["people"]["ravi"], do_not_contact=True)

    tick()  # starting → running and the first dispatch
    con = m.get(ex).json()
    assert con["run"]["status"] == "running" and con["summary"]["attempts"]["dispatched"] == 1
    assert fake.creates == 1 and "<Stream" in fake.last_create["Twiml"][0]
    att = m.get(x(t, f"/campaigns/{cid}/attempts")).json()["items"]
    first = att[0]
    assert first["status"] == "provider_pending" and first["attempt_number"] == 1
    sess = db_session.execute(
        text(
            "SELECT agent_version_id, voice_profile_version_id, environment, runtime_config->>'caller_first_name' FROM voice_sessions"
        )
    ).one()
    assert (str(sess[0]), str(sess[1]), sess[2]) == (
        dial["agent_version"],
        dial["voice_version"],
        "campaign",
    )
    first_name = sess[3]

    tick()  # sequential: one at a time
    assert fake.creates == 1 and m.get(ex).json()["run"]["waiting_reason"] == "CAMPAIGN_LIMIT"

    # Provider callbacks: ringing → no-answer → completed attempt + retry decision.
    sid = db_session.execute(text("SELECT provider_call_id FROM telephony_calls")).scalar()
    hook(dial, dial["p"], sid, "ringing", 1)
    tick()
    assert m.get(x(t, f"/attempts/{first['id']}")).json()["status"] == "ringing"
    hook(dial, dial["p"], sid, "no-answer", 2)
    hook(dial, dial["p"], sid, "no-answer", 2)  # duplicate callback: deduplicated
    tick()
    done = m.get(x(t, f"/attempts/{first['id']}")).json()
    assert (
        done["status"] == "completed"
        and done["outcome"] == "no_answer"
        and done["retry_decision"]["retry"] is True
    )
    j1 = m.get(x(t, f"/campaigns/{cid}/jobs/{done['job_id']}")).json()
    assert j1["status"] == "retry_pending" and j1["attempt_count"] == 1 and len(j1["attempts"]) == 1

    # Next dispatches: Ravi is excluded (DNC), Chitra is called.
    tick(3)
    by_name = {j["first_name"]: j for j in m.get(x(t, f"/campaigns/{cid}/jobs")).json()["items"]}
    assert (
        by_name["Ravi"]["status"] == "excluded"
        and by_name["Ravi"]["exclusion_reason"] == "DNC_SUPPRESSED"
    )
    assert fake.creates == 2 and calls(db_session) == 2
    sid2 = db_session.execute(
        text("SELECT provider_call_id FROM telephony_calls ORDER BY created_at DESC LIMIT 1")
    ).scalar()
    # Answered; the AI runtime connects, the caller opts out, the runtime ends the session.
    hook(dial, dial["p"], sid2, "in-progress", 1)
    tick()
    db_session.execute(
        text(
            "UPDATE voice_sessions SET started_at = now(), state = 'listening' WHERE call_id = (SELECT id FROM telephony_calls WHERE provider_call_id = :s)"
        ),
        {"s": sid2},
    )
    db_session.commit()
    tick()
    chitra_attempt = next(
        a_
        for a_ in m.get(x(t, f"/campaigns/{cid}/attempts")).json()["items"]
        if a_["contact"]["first_name"] == "Chitra"
    )
    assert chitra_attempt["status"] == "in_call"
    db_session.execute(
        text(
            "UPDATE voice_sessions SET ended_at = now(), state = 'completed', termination_reason = 'opt_out' WHERE call_id = (SELECT id FROM telephony_calls WHERE provider_call_id = :s)"
        ),
        {"s": sid2},
    )
    db_session.commit()
    hook(dial, dial["p"], sid2, "completed", 2, CallDuration="21")
    tick()
    opt = m.get(x(t, f"/attempts/{chitra_attempt['id']}")).json()
    assert (
        opt["outcome"] == "opt_out"
        and opt["retry_decision"]["retry"] is False
        and opt["duration_ms"] == 21000
    )
    assert first_name in ("Asha", "Ravi", "Chitra")

    # Pause / resume, workspace emergency stop (manager cannot clear it), cancel.
    con = m.get(ex).json()
    assert con["run"]["status"] == "running" and con["summary"]["contacts"]["retry_pending"] == 1
    assert m.post(ex + "/pause", json={"reason": "Lunch"}, headers=csrf(m)).json()["run"][
        "status"
    ] in ("pausing", "paused")
    tick()
    dbg = db_session.execute(
        text("SELECT status, count(*) FROM call_attempts GROUP BY status")
    ).all()
    dbg2 = db_session.execute(
        text("SELECT status, count(*) FROM campaign_execution_jobs GROUP BY status")
    ).all()
    assert m.get(ex).json()["run"]["status"] == "paused", (dbg, dbg2)
    assert m.post(ex + "/resume", json={}, headers=csrf(m)).json()["run"]["status"] == "running"
    stop = m.post(
        x(t, "/execution/emergency-stop"),
        json={"reason": "Complaint received", "confirm": True},
        headers=csrf(m),
    ).json()
    assert stop["emergency_stop"] is True and stop["runs_paused"] == 1
    blocked = m.post(ex + "/resume", json={}, headers=csrf(m))
    assert (
        blocked.status_code == 409 and blocked.json()["error"]["code"] == "execution_resume_blocked"
    )
    assert (
        m.post(
            x(t, "/execution/emergency-stop/clear"), json={"confirm": True}, headers=csrf(m)
        ).status_code
        == 403
    )
    cleared = o.post(
        x(t, "/execution/emergency-stop/clear"), json={"confirm": True}, headers=csrf(o)
    ).json()
    assert cleared["emergency_stop"] is False
    tick()
    assert (
        m.get(ex).json()["run"]["status"] == "paused"
    )  # no automatic resume after an emergency stop
    assert (
        m.post(ex + "/cancel", json={"reason": "Done for today"}, headers=csrf(m)).json()["run"][
            "status"
        ]
        == "stopping"
    )
    tick()
    con = m.get(ex).json()
    assert con["run"]["status"] == "cancelled" and con["campaign"]["status"] == "cancelled"
    asha = next(
        j
        for j in m.get(x(t, f"/campaigns/{cid}/jobs")).json()["items"]
        if j["first_name"] == "Asha"
    )
    assert asha["status"] == "cancelled"
    # A late callback for an old call never reopens a cancelled job.
    hook(dial, dial["p"], sid, "completed", 9)
    tick()
    assert (
        next(
            j
            for j in m.get(x(t, f"/campaigns/{cid}/jobs")).json()["items"]
            if j["first_name"] == "Asha"
        )["status"]
        == "cancelled"
    )
    assert fake.creates == 2

    ev = m.get(ex + "/events?limit=200").json()["items"]
    types = {e["type"] for e in ev}
    assert {
        "run.created",
        "attempt.dispatched",
        "attempt.finished",
        "retry.decision",
        "job.excluded",
        "run.status",
    } <= types
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("UPDATE execution_event_log SET level = 'info'"))
    db_session.rollback()
    audit = {
        r[0]
        for r in db_session.execute(
            text("SELECT event_type FROM tenant_audit_events WHERE event_type LIKE 'execution.%'")
        )
    }
    assert {
        "execution.started",
        "execution.control",
        "execution.emergency_stop",
        "execution.emergency_cleared",
        "execution.finished",
    } <= audit
    # Isolation: unauthenticated callers and unknown campaigns see nothing.
    assert dial["hook"].get(ex).status_code in (401, 403)
    assert m.get(x(t, f"/campaigns/{uuid.uuid4()}/execution")).status_code == 404


@pytest.mark.db
def test_lease_recovery_ambiguous_and_limits(dial: dict[str, Any], db_session: Session) -> None:
    t, o, m, cid, fake = dial["t"], dial["owner"], dial["manager"], dial["cid"], dial["fake"]
    ex = x(t, f"/campaigns/{cid}/execution")
    # Limits: RBAC + bounds + optimistic version.
    lim = m.get(x(t, "/execution/limits")).json()
    assert lim["max_concurrent_calls"] == 2 and lim["emergency_stop"] is False
    assert (
        m.put(
            x(t, "/execution/limits"),
            json={"version": 0, "max_concurrent_calls": 3},
            headers=csrf(m),
        ).status_code
        == 403
    )
    assert (
        o.put(
            x(t, "/execution/limits"),
            json={"version": 0, "sandbox_destinations": ["12345"]},
            headers=csrf(o),
        ).status_code
        == 400
    )
    ok = o.put(
        x(t, "/execution/limits"),
        json={"version": 0, "max_concurrent_calls": 3, "provider_max_concurrency": 3},
        headers=csrf(o),
    ).json()
    assert ok["max_concurrent_calls"] == 3 and ok["version"] == 1
    assert (
        o.put(
            x(t, "/execution/limits"),
            json={"version": 0, "dispatch_per_minute": 2},
            headers=csrf(o),
        ).json()["error"]["code"]
        == "limits_conflict"
    )
    too_many = m.post(
        ex + "/start", json=start_body(dial, mode="parallel", max_concurrency=4), headers=csrf(m)
    )
    assert too_many.json()["error"]["code"] == "invalid_execution_config"

    # Ambiguous provider response: the call becomes unknown and is never re-sent.
    fake.create_mode = "timeout"
    run = m.post(
        ex + "/start", json=start_body(dial, mode="parallel", max_concurrency=2), headers=csrf(m)
    ).json()["run"]
    tick()
    assert fake.creates == 1
    unk = m.get(x(t, f"/campaigns/{cid}/attempts")).json()["items"][0]
    assert unk["status"] == "unknown" and unk["outcome"] == "unknown"
    fake.create_mode = "ok"
    tick(3)
    assert m.get(x(t, f"/attempts/{unk['id']}")).json()["status"] == "unknown"
    assert fake.creates == 2  # the unknown one still holds a slot (limit 2): one more call only
    # The unknown attempt's contact was not dialed again; others were (parallel, limit 2).
    dests = [r[0] for r in db_session.execute(text("SELECT destination FROM telephony_calls"))]
    assert len(dests) == len(set(dests)) == 2

    # Lease recovery: a reserved job whose worker died goes back to the queue.
    db_session.execute(
        text(
            "UPDATE campaign_execution_jobs SET status = 'reserved', lease_expires_at = now() - interval '1 minute' WHERE run_id = :r AND status = 'queued'"
        ),
        {"r": run["id"]},
    )
    # An attempt that never reached the provider (worker died mid-dispatch) is not re-sent blindly.
    jid = db_session.execute(
        text(
            "SELECT id FROM campaign_execution_jobs WHERE run_id = :r AND status = 'reserved' LIMIT 1"
        ),
        {"r": run["id"]},
    ).scalar()
    tid = db_session.execute(
        text("SELECT tenant_id FROM campaign_execution_runs WHERE id = :r"), {"r": run["id"]}
    ).scalar()
    if jid:
        db_session.execute(text("INSERT INTO call_attempts (id, tenant_id, run_id, campaign_id, job_id, attempt_number, provider_id, agent_version_id, status, eligibility_snapshot, correlation_id, idempotency_key, created_at, updated_at) "
                                "VALUES (gen_random_uuid(), :t, :r, :c, :j, 1, :p, :av, 'dispatching', '{}', 'c', :k, now(), now())"),
                           {"t": tid, "r": run["id"], "c": cid, "j": jid, "p": dial["p"]["id"], "av": dial["agent_version"], "k": f"{jid}:1"})  # fmt: skip
    db_session.commit()
    tick()
    ev = {e["type"]: e for e in m.get(ex + "/events?limit=200").json()["items"]}
    assert "lease.recovered" in ev
    assert len(
        {r[0] for r in db_session.execute(text("SELECT destination FROM telephony_calls"))}
    ) == calls(db_session)

    # Pause with "hang up": calls in progress end; those contacts may be called again
    # after a deliberate resume (a normal pause is not a cancellation).
    active = m.get(x(t, f"/campaigns/{cid}/attempts?status=active")).json()["items"]
    paused = m.post(ex + "/pause", json={"active_calls": "hang_up"}, headers=csrf(m)).json()
    assert paused["run"]["status"] in ("pausing", "paused")
    tick(2)
    assert m.get(ex).json()["run"]["status"] == "paused"
    assert active, "a call must be in progress for this check"
    hung = m.get(x(t, f"/attempts/{active[0]['id']}")).json()
    assert hung["outcome"] == "terminated" and "after resume" in hung["retry_decision"]["reason"]
    job = m.get(x(t, f"/campaigns/{cid}/jobs/{hung['job_id']}")).json()
    assert job["status"] == "retry_pending"

    # Emergency stop on the campaign hangs up active calls (provider hangup) and pauses.
    es = m.post(
        ex + "/emergency-stop", json={"reason": "Wrong script", "confirm": True}, headers=csrf(m)
    ).json()
    assert es["run"]["status"] == "paused" and es["run"]["pause_reason"].startswith(
        "Emergency stop"
    )
