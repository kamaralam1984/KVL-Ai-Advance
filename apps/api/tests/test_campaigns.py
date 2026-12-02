# ruff: noqa: E501
"""Phase 13 — Campaign Management on PostgreSQL (spec §21): RBAC, optimistic revisions,
audience snapshot with eligibility/suppression (consent unknown never eligible, DNC,
duplicates, suppression tags, time zone from the number), CSV/XLSX import matched to the
CRM, readiness checks (agent/voice/test evidence, schedule bounds, attempt policy),
immutable versions, the approval workflow (no self-approval, rejection reason,
invalidation on material change), lifecycle transitions, schedule preview, execution
status/contract (no calls), templates, policy, report formula-injection guard and
tenant isolation."""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf
from tests.test_agents import GOOD, a
from tests.test_agents_runtime import publish as publish_agent
from tests.test_kb_api import kb as _kb_fixture

kb = _kb_fixture
pytestmark = pytest.mark.db


def c_(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/campaigns{path}"


def lead(c: Any, t: str, first: str, phone: str | None) -> str:
    body: dict[str, Any] = {"first_name": first}
    if phone:
        body["phone"] = phone
    res = c.post(f"/api/v1/tenants/{t}/crm/leads?allow_duplicate=true", json=body, headers=csrf(c))
    assert res.status_code in (200, 201), res.text
    return str(res.json()["id"] if "id" in res.json() else res.json()["lead"]["id"])


def set_lead(db: Session, lead_id: str, **cols: Any) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in cols)
    db.execute(text(f"UPDATE leads SET {sets} WHERE id = :id"), {"id": lead_id, **cols})  # noqa: S608 - test-only columns
    db.commit()


def act(c: Any, t: str, cid: str, action: str, **body: Any) -> Any:
    return c.post(c_(t, f"/{cid}/{action}"), json=body, headers=csrf(c))


def patch(c: Any, t: str, cid: str, **body: Any) -> Any:
    cur = c.get(c_(t, f"/{cid}")).json()
    return c.patch(c_(t, f"/{cid}"), json={"revision": cur["revision"], **body}, headers=csrf(c))


def checks(d: dict[str, Any]) -> dict[str, str]:
    return {x["id"]: x["severity"] for x in d["last_validation"]["checks"]}


@pytest.fixture
def people(kb: dict[str, Any], db_session: Session) -> dict[str, str]:
    t, o = kb["t"], kb["owner"]
    ids = {
        "asha": lead(o, t, "Asha", "+919876543210"),
        "bina": lead(o, t, "Bina", "+919812345678"),  # consent unknown
        "chetan": lead(o, t, "Chetan", "+919811111111"),  # DNC
        "dup": lead(o, t, "Asha Dup", "+919876543210"),  # same phone as Asha
        "us": lead(o, t, "=HYPERLINK(1)", "+14155550123"),  # formula-like name, US number
        "nophone": lead(o, t, "Nophone", None),
        "tagged": lead(o, t, "Tagged", "+919822222222"),
    }
    for k in ("asha", "chetan", "dup", "us", "nophone", "tagged"):
        set_lead(db_session, ids[k], consent_status="granted")
    set_lead(db_session, ids["chetan"], do_not_contact=True)
    tag = o.post(
        f"/api/v1/tenants/{t}/crm/tags",
        json={"name": "suppress", "color_key": "red"},
        headers=csrf(o),
    ).json()
    db_session.execute(text("INSERT INTO lead_tag_assignments (tenant_id, lead_id, tag_id) VALUES (:t, :l, :g) ON CONFLICT DO NOTHING"),
                       {"t": t, "l": ids["tagged"], "g": tag["id"]})  # fmt: skip
    db_session.commit()
    ids["tag"] = tag["id"]
    return ids


def ready_config(people: dict[str, str]) -> dict[str, Any]:
    return {
        "goals": {"primary": "Confirm interest in a demo", "outcomes": [{"key": "interested", "label": "Interested", "success": True}]},
        "audience": {"type": "lead_ids", "lead_ids": [people[k] for k in ("asha", "bina", "chetan", "dup", "us", "nophone", "tagged")],
                     "exclude_tag_ids": [people["tag"]]},
        "schedule": {"start_date": (date.today() + timedelta(days=3)).isoformat(), "windows": [{"start": "10:00", "end": "18:00"}]},
    }  # fmt: skip


def test_audience_lifecycle_and_approval(
    kb: dict[str, Any], people: dict[str, str], db_session: Session
) -> None:
    t, o, m, ag, v = kb["t"], kb["owner"], kb["manager"], kb["agent"], kb["viewer"]
    assert ag.post(c_(t), json={"name": "Nope campaign"}, headers=csrf(ag)).status_code == 403
    assert v.get(c_(t)).status_code == 403
    res = m.post(
        c_(t),
        json={
            "name": "Demo follow-up",
            "campaign_type": "human_assisted",
            "objective": "Book demos",
        },
        headers=csrf(m),
    )
    assert res.status_code == 201, res.text
    cid = res.json()["id"]
    assert res.json()["status"] == "draft" and res.json()["execution"]["available"] is True

    d = act(m, t, cid, "validate").json()
    assert d["status"] == "needs_changes" and checks(d)["audience.none"] == "blocked"
    stale = m.patch(c_(t, f"/{cid}"), json={"revision": 0, "objective": "x"}, headers=csrf(m))
    assert (
        stale.status_code == 409 and stale.json()["error"]["code"] == "campaign_revision_conflict"
    )
    assert patch(m, t, cid, configuration=ready_config(people)).status_code == 200

    snap = act(m, t, cid, "audience/snapshot").json()["audience"]
    s = snap["summary"]
    assert (s["total"], s["eligible"]) == (7, 2), s  # Asha + the US lead
    br = s["by_reason"]
    assert (
        br["consent_unknown"] == 1
        and br["dnc"] == 1
        and br["duplicate"] == 1
        and br["no_phone"] == 1
        and br["suppressed_tag"] == 1
    )
    assert s["by_timezone"] == {"Asia/Kolkata": 1, "America/Los_Angeles": 1}
    rows = m.get(c_(t, f"/{cid}/audience?eligibility=excluded")).json()["items"]
    assert {r["reasons"][0]["code"] for r in rows} >= {
        "consent_unknown",
        "dnc",
        "duplicate",
        "no_phone",
        "suppressed_tag",
    }

    report = m.get(c_(t, f"/{cid}/audience/report"))
    assert (
        report.status_code == 200
        and "'=HYPERLINK(1)" in report.text
        and "no calls have been placed" in report.text
    )
    assert ag.get(c_(t, f"/{cid}/audience/report")).status_code == 403

    d = act(m, t, cid, "validate").json()
    assert d["status"] == "ready" and d["current_version"]["version_number"] == 1, d[
        "last_validation"
    ]
    assert act(m, t, cid, "approve").status_code == 403  # managers cannot approve
    assert act(o, t, cid, "approve").json()["error"]["code"] == "campaign_invalid_transition"
    d = act(m, t, cid, "submit-approval", acknowledge_warnings=True).json()
    assert d["status"] == "pending_approval"
    assert act(o, t, cid, "reject").json()["error"]["code"] == "campaign_reject_reason"
    d = act(o, t, cid, "approve", comment="Looks compliant").json()
    assert d["status"] == "approved" and d["approved_version_id"]

    # Material change after approval: confirmation required, then the approval is withdrawn.
    blocked = patch(m, t, cid, objective="Book demos and trials")
    assert (
        blocked.status_code == 409
        and blocked.json()["error"]["code"] == "campaign_change_needs_confirmation"
    )
    d = patch(m, t, cid, objective="Book demos and trials", confirm_invalidate=True).json()
    assert d["status"] == "draft" and d["approved_version_id"] is None
    decisions = [x["decision"] for x in m.get(c_(t, f"/{cid}/approvals")).json()]
    assert decisions[0] == "invalidated" and "approved" in decisions

    act(m, t, cid, "validate")
    act(m, t, cid, "submit-approval", acknowledge_warnings=True)
    act(o, t, cid, "approve")
    contract = m.get(c_(t, f"/{cid}/execution-contract")).json()
    assert (
        contract["eligible_only"] is True
        and contract["audience_snapshot_id"] == snap["snapshot_id"]
        and contract["execution"]["available"] is True
    )
    assert m.get(c_(t, f"/{cid}/execution-status")).json()["phase"] == 14
    d = act(m, t, cid, "schedule").json()
    assert d["status"] == "scheduled"
    assert act(m, t, cid, "pause").json()["status"] == "paused"
    assert act(m, t, cid, "resume").json()["status"] == "scheduled"
    assert act(m, t, cid, "archive").json()["error"]["code"] == "campaign_invalid_transition"
    assert act(m, t, cid, "cancel").json()["status"] == "cancelled"
    assert act(m, t, cid, "archive").json()["status"] == "archived"
    acts = [x["action"] for x in m.get(c_(t, f"/{cid}/activity")).json()]
    assert {
        "created",
        "audience_snapshot",
        "validated",
        "submit",
        "approve",
        "approval_invalidated",
        "schedule",
        "cancel",
    } <= set(acts)

    preview = m.get(c_(t, f"/{cid}/schedule/preview")).json()
    assert {b["timezone"] for b in preview["buckets"]} == {
        "Asia/Kolkata",
        "America/Los_Angeles",
    } and len(preview["calendar"]) == 14
    for table in ("campaign_versions", "campaign_audience_records", "campaign_approvals"):
        with pytest.raises(DBAPIError, match="immutable"):
            db_session.execute(text(f"UPDATE {table} SET tenant_id = tenant_id"))  # noqa: S608
        db_session.rollback()
    assert db_session.execute(text("SELECT count(*) FROM telephony_calls")).scalar() == 0
    assert kb["other"].get(c_(kb["other_t"], f"/{cid}")).status_code == 404


def test_self_approval_policy_and_import(kb: dict[str, Any], people: dict[str, str]) -> None:
    t, o, m = kb["t"], kb["owner"], kb["manager"]
    cid = o.post(
        c_(t),
        json={"name": "Owner run", "campaign_type": "human_assisted", "objective": "Remind"},
        headers=csrf(o),
    ).json()["id"]
    patch(o, t, cid, configuration=ready_config(people))
    csv_bytes = b"phone,name\n+919876543210,Asha\n+919899999999,Stranger\n123,Bad\n"
    res = o.post(
        c_(t, f"/{cid}/audience/import"),
        files={"file": ("aud.csv", csv_bytes, "text/csv")},
        headers=csrf(o),
    )
    assert res.status_code == 200, res.text
    s = res.json()["audience"]["summary"]
    assert (s["total"], s["eligible"], s["not_in_crm"], s["invalid"]) == (3, 1, 1, 1)
    assert res.json()["configuration"]["audience"]["type"] == "import"
    act(o, t, cid, "validate")
    act(o, t, cid, "submit-approval", acknowledge_warnings=True)
    assert act(o, t, cid, "approve").json()["error"]["code"] == "campaign_self_approval"

    assert (
        m.put(
            f"/api/v1/tenants/{t}/campaign-settings",
            json={"require_approval": False},
            headers=csrf(m),
        ).status_code
        == 403
    )
    bad = o.put(
        f"/api/v1/tenants/{t}/campaign-settings", json={"earliest": "07:00"}, headers=csrf(o)
    )
    assert bad.status_code == 400
    pol = o.put(
        f"/api/v1/tenants/{t}/campaign-settings",
        json={"require_approval": False, "earliest": "11:00"},
        headers=csrf(o),
    ).json()
    assert pol["policy_version"] == 1 and pol["policy"]["earliest"] == "11:00"
    cid2 = o.post(
        c_(t),
        json={"name": "Auto approved", "campaign_type": "human_assisted", "objective": "Remind"},
        headers=csrf(o),
    ).json()["id"]
    patch(o, t, cid2, configuration=ready_config(people))
    act(o, t, cid2, "audience/snapshot")
    d = act(o, t, cid2, "validate").json()
    assert (
        d["status"] == "needs_changes" and checks(d)["schedule.window_bounds"] == "blocked"
    )  # 10:00 < 11:00
    cfg = ready_config(people)
    cfg["schedule"]["windows"] = [{"start": "11:00", "end": "18:00"}]
    patch(o, t, cid2, configuration=cfg)
    act(o, t, cid2, "validate")
    d = act(o, t, cid2, "submit-approval", acknowledge_warnings=True).json()
    assert d["status"] == "approved"
    assert {"submitted", "auto_approved"} <= {
        x["decision"] for x in o.get(c_(t, f"/{cid2}/approvals")).json()
    }


def test_ai_campaign_readiness_and_templates(kb: dict[str, Any], people: dict[str, str]) -> None:
    t, o = kb["t"], kb["owner"]
    agt = o.post(a(t), json={"name": "Campaign agent"}, headers=csrf(o)).json()
    v1 = publish_agent(o, t, agt["id"], GOOD)
    cid = o.post(
        c_(t),
        json={"name": "AI demo calls", "campaign_type": "ai_outbound", "objective": "Book demos"},
        headers=csrf(o),
    ).json()["id"]
    cfg = ready_config(people)
    cfg["attempt_policy"] = {"retryable": ["no_answer", "not_interested"]}
    patch(o, t, cid, configuration=cfg)
    act(o, t, cid, "audience/snapshot")
    d = act(o, t, cid, "validate").json()
    ch = checks(d)
    assert (
        ch["agent.missing"] == "blocked"
        and ch["attempts.never"] == "blocked"
        and ch["attempts.conflict"] == "blocked"
    )
    cfg["agent"] = {"agent_id": agt["id"], "version_id": v1["id"]}
    cfg["attempt_policy"] = {"max_attempts": 2}
    cfg["goals"]["required_fields"] = ["city", "budget"]
    patch(o, t, cid, configuration=cfg)
    d = act(o, t, cid, "validate").json()
    ch = checks(d)
    assert (
        ch["agent.voice_missing"] == "blocked"
        and ch["goals.fields"] == "warning"
        and ch["tests.missing"] == "warning"
    )
    assert d["last_validation"]["binding"]["version_number"] == 1
    assert ch.get("agent.engine") == "warning"  # no provider keys in tests
    o.put(
        f"/api/v1/tenants/{t}/campaign-settings", json={"test_evidence": "block"}, headers=csrf(o)
    )
    assert checks(act(o, t, cid, "validate").json())["tests.missing"] == "blocked"

    tpl = o.post(
        f"/api/v1/tenants/{t}/campaign-templates",
        json={"name": "Demo template", "from_campaign_id": cid},
        headers=csrf(o),
    ).json()
    assert (
        tpl["configuration"]["audience"]["lead_ids"] == [] and tpl["campaign_type"] == "ai_outbound"
    )
    new = o.post(
        f"/api/v1/tenants/{t}/campaign-templates/{tpl['id']}/apply",
        json={"name": "From template"},
        headers=csrf(o),
    ).json()
    assert (
        new["status"] == "draft"
        and new["configuration"]["attempt_policy"]["max_attempts"] == 2
        and new["audience"] is None
    )
    o.post(f"/api/v1/tenants/{t}/campaign-templates/{tpl['id']}/archive", headers=csrf(o))
    gone = o.post(
        f"/api/v1/tenants/{t}/campaign-templates/{tpl['id']}/apply",
        json={"name": "Another one"},
        headers=csrf(o),
    )
    assert gone.json()["error"]["code"] == "campaign_template_archived"

    ov = o.get(c_(t, "/overview")).json()
    assert ov["total"] >= 2 and ov["execution"]["available"] is True
    listed = o.get(c_(t, "?type=ai_outbound")).json()
    assert {x["name"] for x in listed} == {"AI demo calls", "From template"}
    rows = list(csv.reader(io.StringIO(o.get(c_(t, f"/{cid}/audience/report")).text)))
    assert rows[1][:3] == ["position", "lead_id", "first_name"]
