# ruff: noqa: E501
"""Phase 20 — privacy operations (four-eyes access/erasure, propagation to derived data,
re-import suppression, legal hold, retention evidence) and the platform operations console
(health evidence, findings/risk acceptance rules, incidents, release approvals gate,
checklist evidence, audit search, incident session revocation)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf
from tests.test_billing import grant
from tests.test_dialer import dial as _dial_fixture
from tests.test_dialer import lead as make_lead
from tests.test_intelligence import make_call

dial = _dial_fixture


def pv(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/privacy{path}"


def add_transcript(db: Session, t: str, call_id: str, created: datetime | None = None) -> str:
    tid = str(uuid.uuid4())
    db.execute(text("INSERT INTO call_transcripts (id, tenant_id, call_id, source, status, version, is_current, created_at) "
                    "VALUES (:id, :t, :c, 'upload', 'completed', 1, true, :at)"), {"id": tid, "t": t, "c": call_id, "at": created or datetime.now(UTC)})  # fmt: skip
    db.execute(text("INSERT INTO transcript_segments (id, tenant_id, transcript_id, segment_index, speaker_label, start_ms, end_ms, text, redacted_text) "
                    "VALUES (:id, :t, :tr, 0, 'customer', 0, 1000, 'My card is 4111', 'My card is [redacted]')"), {"id": str(uuid.uuid4()), "t": t, "tr": tid})  # fmt: skip
    db.commit()
    return tid


def make_admin(db: Session, t: str, email: str) -> None:
    db.execute(text("""UPDATE tenant_memberships SET role_id = (SELECT id FROM tenant_roles WHERE key = 'admin' AND tenant_id IS NULL)
                        WHERE tenant_id = :t AND user_id = (SELECT id FROM users WHERE email = :e)"""), {"t": t, "e": email})  # fmt: skip
    db.commit()


@pytest.mark.db
def test_privacy_requests_erasure_and_retention(dial: dict[str, Any], db_session: Session) -> None:
    t, o, m, a1 = dial["t"], dial["owner"], dial["manager"], dial["agent"]
    assert a1.get(pv(t)).status_code == 403  # privacy is owner/admin only
    make_admin(db_session, t, "dial-manager@example.com")

    asha = make_lead(o, t, "+14155550177", consent=True)
    cid = make_call(db_session, dial, lead_id=asha["id"])
    add_transcript(db_session, t, cid)
    o.post(
        f"/api/v1/tenants/{t}/crm/leads/{asha['id']}/notes",
        json={"body": "Prefers calls after 6pm"},
        headers=csrf(o),
    )

    # Access request -> approved by a second admin -> JSON export with the contact's data.
    acc = o.post(
        pv(t, "/requests"),
        json={
            "kind": "access",
            "lead_id": asha["id"],
            "verification": "Matched email + last 4 digits",
        },
        headers=csrf(o),
    ).json()
    assert acc["status"] == "pending_approval" and "+14155550177" not in acc["subject"]
    self_ok = o.post(
        pv(t, f"/requests/{acc['id']}/decision"), json={"approve": True}, headers=csrf(o)
    )
    assert self_ok.status_code == 403 and self_ok.json()["error"]["code"] == "four_eyes_required"
    done = m.post(
        pv(t, f"/requests/{acc['id']}/decision"), json={"approve": True}, headers=csrf(m)
    ).json()
    assert (
        done["status"] == "completed"
        and done["export_available"]
        and done["result"]["transcripts"] == 1
    )
    export = json.loads(m.get(pv(t, f"/requests/{acc['id']}/export")).content)
    assert (
        export["contact"]["phone_e164"] == "+14155550177"
        and export["notes"][0]["body"] == "Prefers calls after 6pm"
    )
    assert export["transcripts"][0]["redacted_text"] == "My card is [redacted]"

    # Legal hold blocks erasure (recorded, nothing deleted).
    bad = o.patch(pv(t, "/settings"), json={"legal_hold": True}, headers=csrf(o))
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "reason_required"
    o.patch(
        pv(t, "/settings"),
        json={"legal_hold": True, "legal_hold_reason": "Regulator inquiry #42"},
        headers=csrf(o),
    )
    er = o.post(
        pv(t, "/requests"),
        json={
            "kind": "erasure",
            "lead_id": asha["id"],
            "verification": "Called back on file number",
        },
        headers=csrf(o),
    ).json()
    held = m.post(
        pv(t, f"/requests/{er['id']}/decision"), json={"approve": True}, headers=csrf(m)
    ).json()
    assert held["status"] == "blocked" and held["result"]["reason"] == "legal_hold"
    assert (
        db_session.execute(
            text("SELECT count(*) FROM call_transcripts WHERE call_id = :c"), {"c": cid}
        ).scalar()
        == 1
    )

    # Release hold -> erasure propagates to derived data; call metadata stays anonymized.
    o.patch(
        pv(t, "/settings"),
        json={"legal_hold": False, "legal_hold_reason": "Inquiry closed"},
        headers=csrf(o),
    )
    er2 = o.post(
        pv(t, "/requests"),
        json={
            "kind": "erasure",
            "lead_id": asha["id"],
            "verification": "Called back on file number",
        },
        headers=csrf(o),
    ).json()
    gone = m.post(
        pv(t, f"/requests/{er2['id']}/decision"), json={"approve": True}, headers=csrf(m)
    ).json()
    assert (
        gone["status"] == "completed"
        and gone["result"]["transcripts"] == 1
        and gone["result"]["lead_notes"] == 1
    )
    row = db_session.execute(
        text("SELECT display_name, phone_e164, email, do_not_contact FROM leads WHERE id = :l"),
        {"l": asha["id"]},
    ).one()
    assert (row.display_name, row.phone_e164, row.email, row.do_not_contact) == (
        "Erased contact",
        None,
        None,
        True,
    )
    assert (
        db_session.execute(
            text("SELECT count(*) FROM transcript_segments WHERE tenant_id = :t"), {"t": t}
        ).scalar()
        == 0
    )
    assert (
        db_session.execute(
            text("SELECT destination FROM telephony_calls WHERE id = :c"), {"c": cid}
        ).scalar()
        == "[erased]"
    )
    assert (
        db_session.execute(
            text("SELECT count(*) FROM privacy_suppressions WHERE tenant_id = :t"), {"t": t}
        ).scalar()
        == 1
    )

    # Re-adding the same number keeps the person uncallable (hash only, number not retained).
    again = make_lead(o, t, "+14155550177", consent=False)
    assert (
        db_session.execute(
            text("SELECT do_not_contact FROM leads WHERE id = :l"), {"l": again["id"]}
        ).scalar()
        is True
    )

    # Retention: transcripts older than the policy are purged by the worker, with evidence.
    other = make_lead(o, t, "+14155550188", consent=True)
    old_call = make_call(db_session, dial, lead_id=other["id"])
    add_transcript(db_session, t, old_call, created=datetime.now(UTC) - timedelta(days=40))
    add_transcript(db_session, t, make_call(db_session, dial, lead_id=other["id"]))
    o.patch(pv(t, "/settings"), json={"transcript_retention_days": 30}, headers=csrf(o))
    from app.db.session import _session_factory
    from app.services.privacy import service as privacy

    privacy.run_once(_session_factory())
    assert (
        db_session.execute(
            text("SELECT count(*) FROM call_transcripts WHERE tenant_id = :t"), {"t": t}
        ).scalar()
        == 1
    )
    jobs = o.get(pv(t)).json()["deletion_jobs"]
    assert jobs[0]["trigger"] == "retention" and jobs[0]["counts"]["transcripts"] == 1
    assert any(j["trigger"] == "erasure" and j["status"] == "completed" for j in jobs)
    privacy.run_once(_session_factory())  # rate-limited: no second purge job within the hour
    assert len(o.get(pv(t)).json()["deletion_jobs"]) == len(jobs)


@pytest.mark.db
def test_operations_console(dial: dict[str, Any], db_session: Session) -> None:
    o, a1, t = dial["owner"], dial["agent"], dial["t"]
    base = "/api/v1/platform/ops"
    assert o.get(f"{base}/health").status_code == 403
    grant(db_session, "dial-owner@example.com", "platform_owner")
    from app.db.session import _session_factory
    from app.services.ops.service import heartbeat

    s = _session_factory()()
    heartbeat(s, "worker")
    s.commit()
    s.close()
    h = o.get(f"{base}/health").json()
    checks = {c["key"]: c for c in h["checks"]}
    assert checks["worker"]["status"] == "passed" and checks["database"]["status"] == "passed"
    assert checks["mfa"]["status"] == "failed"  # platform staff without MFA is reported, not hidden
    assert checks["findings"]["status"] in ("needs_review", "failed") and h["overall"] in (
        "needs_review",
        "failed",
    )
    assert all(c["checked_at"] for c in h["checks"])

    fs = o.get(f"{base}/findings").json()
    assert len(fs) >= 14 and fs[0]["status"] in ("open", "in_progress")
    pentest = next(f for f in fs if f["key"] == "pentest")
    nofix = o.patch(f"{base}/findings/{pentest['id']}", json={"status": "fixed"}, headers=csrf(o))
    assert nofix.status_code == 400 and nofix.json()["error"]["code"] == "evidence_required"
    noexp = o.patch(
        f"{base}/findings/{pentest['id']}",
        json={"status": "risk_accepted", "acceptance_reason": "Before launch"},
        headers=csrf(o),
    )
    assert noexp.status_code == 400
    crit = o.post(f"{base}/findings", json={"title": "Test critical", "area": "api", "severity": "critical", "description": "Synthetic finding for the test"},
                  headers=csrf(o)).json()  # fmt: skip
    exp = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    nocomp = o.patch(
        f"{base}/findings/{crit['id']}",
        json={
            "status": "risk_accepted",
            "acceptance_reason": "Temporary",
            "acceptance_expires_at": exp,
        },
        headers=csrf(o),
    )
    assert nocomp.json()["error"]["code"] == "compensating_controls_required"
    ok = o.patch(f"{base}/findings/{crit['id']}", json={"status": "risk_accepted", "acceptance_reason": "Temporary", "acceptance_expires_at": exp,
                                                        "compensating_controls": "Feature flag off for all tenants"}, headers=csrf(o)).json()  # fmt: skip
    assert ok["status"] == "risk_accepted" and "Compensating controls" in ok["mitigation"]

    inc = o.post(f"{base}/incidents", json={"title": "Provider outage drill", "severity": "sev2", "category": "provider_outage",
                                            "summary": "Tabletop exercise: Twilio unavailable"}, headers=csrf(o)).json()  # fmt: skip
    close = o.patch(f"{base}/incidents/{inc['id']}", json={"status": "closed"}, headers=csrf(o))
    assert close.json()["error"]["code"] == "postmortem_required"
    closed = o.patch(
        f"{base}/incidents/{inc['id']}",
        json={"status": "closed", "postmortem": "Runbook worked; added status-page step."},
        headers=csrf(o),
    ).json()
    assert closed["status"] == "closed" and closed["resolved_at"] and len(closed["timeline"]) == 2

    rel = o.post(
        f"{base}/releases",
        json={
            "version": f"v1.0.0-{uuid.uuid4().hex[:6]}",
            "commit_sha": "6850be5",
            "environment": "production",
        },
        headers=csrf(o),
    ).json()
    assert rel["migration_head"] == "0025" and len(rel["missing_approvals"]) == 6
    gated = o.post(
        f"{base}/releases/{rel['id']}/status", json={"status": "deployed"}, headers=csrf(o)
    )
    assert gated.status_code == 409 and gated.json()["error"]["code"] == "approvals_missing"
    for role in ("engineering", "security", "product", "operations", "privacy", "executive"):
        out = o.post(
            f"{base}/releases/{rel['id']}/approve",
            json={"role": role, "decision": "approved", "note": f"{role} reviewed evidence"},
            headers=csrf(o),
        ).json()
    assert out["go"] is True
    dup = o.post(
        f"{base}/releases/{rel['id']}/approve",
        json={"role": "security", "decision": "approved", "note": "again please"},
        headers=csrf(o),
    )
    assert dup.status_code == 409
    assert (
        o.post(
            f"{base}/releases/{rel['id']}/status", json={"status": "deployed"}, headers=csrf(o)
        ).json()["status"]
        == "deployed"
    )

    item = o.get(f"{base}/checklist").json()[0]
    reset = o.put(
        f"{base}/checklist/{item['key']}", json={"status": "not_tested"}, headers=csrf(o)
    ).json()
    assert (
        reset["status"] == "not_tested" and reset["evidence"] is None
    )  # global rows: no reliance on earlier runs
    assert (
        o.put(
            f"{base}/checklist/{item['key']}", json={"status": "passed"}, headers=csrf(o)
        ).status_code
        == 400
    )
    upd = o.put(
        f"{base}/checklist/{item['key']}",
        json={"status": "passed", "evidence": "Sign-off memo 2026-12-02 (link)"},
        headers=csrf(o),
    ).json()
    assert upd["status"] == "passed"

    audit = o.get(f"{base}/audit?event_type=platform_security_action&days=1").json()
    assert {e["details"]["action"] for e in audit} >= {
        "finding_updated",
        "incident_opened",
        "release_decision",
        "checklist_updated",
    }
    assert a1.get(f"{base}/audit").status_code == 403

    # Incident response: revoke every session of the workspace's members (actor keeps theirs).
    rv = o.post(
        f"{base}/tenants/{t}/revoke-sessions",
        json={"reason": "Suspected account takeover drill"},
        headers=csrf(o),
    ).json()
    assert rv["revoked"] >= 1
    assert a1.get("/api/v1/auth/me").status_code == 401
    assert o.get("/api/v1/auth/me").status_code == 200
