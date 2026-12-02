"""CRM leads (spec §18.1, 18.3-18.8): CRUD, validation, duplicates, permissions,
DNC/consent protection, notes/activity, tags, custom fields, search/filter/sort,
bulk, export and tenant isolation."""

from __future__ import annotations

import csv
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

pytestmark = pytest.mark.db


@pytest.fixture
def crm(auth_env: str):  # type: ignore[no-untyped-def]
    """Workspace with owner, manager, agent, viewer clients."""
    from app.main import create_app

    app = create_app()
    names = ["owner", "manager", "agent", "viewer"]
    clients = {
        nm: TestClient(app, client=(f"203.0.113.{200 + i}", 1)) for i, nm in enumerate(names)
    }
    for c in clients.values():
        c.__enter__()
    try:
        for nm, c in clients.items():
            signed_in(c, f"crm-{nm}@example.com")
        t = workspace_id(clients["owner"], "CRM Co", "crm-co")  # locale en-IN → default region IN
        for nm in ("manager", "agent", "viewer"):
            invite_and_accept(clients["owner"], clients[nm], t, f"crm-{nm}@example.com", nm)
        ids = {
            m["email"].split("@")[0][4:]: m["user_id"]
            for m in clients["owner"].get(f"/api/v1/tenants/{t}/members").json()["members"]
        }
        yield {"t": t, "ids": ids, **clients}
    finally:
        for c in clients.values():
            c.__exit__(None, None, None)


def url(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/crm{path}"


def mk(c: TestClient, t: str, **body: object) -> dict:  # type: ignore[type-arg]
    res = c.post(url(t, "/leads"), json=body, headers=csrf(c))
    assert res.status_code == 201, res.text
    return res.json()


# ------------------------------------------------------------------ CRUD & validation


def test_create_read_update_archive_restore_delete(crm: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    t, owner = crm["t"], crm["owner"]
    lead = mk(
        owner,
        t,
        first_name="Asha",
        last_name="Rao",
        phone="98765 43210",
        email="Asha@Example.com",
        company_name="Rao Traders",
        preferred_language="hi_in",
        website="raotraders.in",
    )
    assert lead["phone"] == "+919876543210"  # normalised with the workspace region (IN)
    assert lead["email"] == "asha@example.com" and lead["preferred_language"] == "hi-IN"
    assert lead["website"] == "https://raotraders.in"
    assert lead["status"] == "new" and lead["source"] == "manual"
    assert (
        lead["consent_status"] == "unknown" and lead["contact_eligibility"] == "unknown"
    )  # never implied
    lid = lead["id"]
    assert owner.get(url(t, f"/leads/{lid}")).json()["name"] == "Asha Rao"

    upd = owner.patch(
        url(t, f"/leads/{lid}"),
        json={"status": "interested", "job_title": "Founder"},
        headers=csrf(owner),
    )
    assert upd.status_code == 200 and upd.json()["status"] == "interested"
    events = [e["event_type"] for e in owner.get(url(t, f"/leads/{lid}/activity")).json()["items"]]
    # Same-transaction events share a timestamp, so compare as a set.
    assert (
        set(events[:2]) == {"lead.updated", "lead.status_changed"} and events[2] == "lead.created"
    )

    assert (
        owner.delete(url(t, f"/leads/{lid}"), headers=csrf(owner)).json()["error"]["code"]
        == "lead_not_archived"
    )
    assert owner.post(url(t, f"/leads/{lid}/archive"), headers=csrf(owner)).json()["archived_at"]
    assert owner.get(url(t, "/leads")).json()["total"] == 0  # archived excluded by default
    assert owner.get(url(t, "/leads?archived=archived")).json()["total"] == 1
    assert (
        owner.patch(url(t, f"/leads/{lid}"), json={"status": "new"}, headers=csrf(owner)).json()[
            "error"
        ]["code"]
        == "lead_archived"
    )
    assert (
        owner.post(url(t, f"/leads/{lid}/restore"), headers=csrf(owner)).json()["archived_at"]
        is None
    )
    owner.post(url(t, f"/leads/{lid}/archive"), headers=csrf(owner))
    assert owner.delete(url(t, f"/leads/{lid}"), headers=csrf(owner)).status_code == 204
    assert owner.get(url(t, f"/leads/{lid}")).status_code == 404
    audit = owner.get(f"/api/v1/tenants/{t}/audit-events").json()["events"]
    assert any(e["event_type"] == "crm.lead.deleted" for e in audit)


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"first_name": "X", "phone": "12345"}, "phone"),
        ({"first_name": "X", "phone": "+1 555 0100"}, "phone"),  # parses but is not a valid number
        ({"first_name": "X", "email": "not-an-email"}, "email"),
        ({"first_name": "X", "preferred_language": "english"}, "preferred_language"),
        ({"first_name": "X", "website": "javascript:alert(1)"}, "website"),
        ({"job_title": "Only a title"}, "first_name"),
    ],
)
def test_validation(crm: dict, body: dict, field: str) -> None:  # type: ignore[type-arg]
    res = crm["owner"].post(url(crm["t"], "/leads"), json=body, headers=csrf(crm["owner"]))
    assert res.status_code == 422, res.text
    assert res.json()["error"]["details"]["field"] == field


def test_duplicate_warning_on_create_and_edit(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner = crm["t"], crm["owner"]
    first = mk(owner, t, first_name="A", phone="+91 98765 43210")
    dup = owner.post(
        url(t, "/leads"), json={"first_name": "B", "phone": "098765-43210"}, headers=csrf(owner)
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_lead"
    assert dup.json()["error"]["details"]["candidates"][0] == {
        "id": first["id"],
        "name": "A",
        "matched_on": ["phone"],
        "archived": False,
    }
    forced = owner.post(
        url(t, "/leads?allow_duplicate=true"),
        json={"first_name": "B", "phone": "098765-43210"},
        headers=csrf(owner),
    )
    assert forced.status_code == 201
    other = mk(owner, t, first_name="C", email="c@example.com")
    clash = owner.patch(
        url(t, f"/leads/{other['id']}"), json={"phone": "+919876543210"}, headers=csrf(owner)
    )
    assert clash.status_code == 409


# ------------------------------------------------------------------ permissions & masking


def test_role_permissions_and_contact_masking(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner, agent, viewer, manager = (
        crm["t"],
        crm["owner"],
        crm["agent"],
        crm["viewer"],
        crm["manager"],
    )
    mine = mk(agent, t, first_name="Agent Lead", phone="+919876543211")
    assert mine["assigned_user_id"] == crm["ids"]["agent"]  # agents own what they create
    other = mk(owner, t, first_name="Owner Lead", email="owner-lead@example.com")
    # Agent edits own lead, not others.
    assert (
        agent.patch(
            url(t, f"/leads/{mine['id']}"), json={"status": "contacted"}, headers=csrf(agent)
        ).status_code
        == 200
    )
    denied = agent.patch(
        url(t, f"/leads/{other['id']}"), json={"status": "contacted"}, headers=csrf(agent)
    )
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "lead_edit_forbidden"
    assert (
        agent.patch(
            url(t, f"/leads/{mine['id']}"),
            json={"assigned_user_id": crm["ids"]["owner"]},
            headers=csrf(agent),
        ).status_code
        == 403
    )
    # Viewer: read-only and masked.
    seen = viewer.get(url(t, f"/leads/{mine['id']}")).json()
    assert (
        seen["contact_masked"] is True and seen["phone"].startswith("+91") and "•" in seen["phone"]
    )
    assert viewer.get(url(t, f"/leads/{other['id']}")).json()["email"] == "o***@example.com"
    assert (
        viewer.post(url(t, "/leads"), json={"first_name": "V"}, headers=csrf(viewer)).status_code
        == 403
    )
    assert (
        viewer.patch(
            url(t, f"/leads/{mine['id']}"), json={"status": "new"}, headers=csrf(viewer)
        ).status_code
        == 403
    )
    assert (
        viewer.post(
            url(t, f"/leads/{mine['id']}/notes"), json={"body": "x"}, headers=csrf(viewer)
        ).status_code
        == 403
    )
    # Manager: assign to an active member; non-members and inactive members refused.
    ok = manager.patch(
        url(t, f"/leads/{other['id']}"),
        json={"assigned_user_id": crm["ids"]["agent"]},
        headers=csrf(manager),
    )
    assert ok.status_code == 200 and ok.json()["assigned_user_name"] == "Test User"
    bad = manager.patch(
        url(t, f"/leads/{other['id']}"),
        json={"assigned_user_id": str(uuid.uuid4())},
        headers=csrf(manager),
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_assignee"
    assert (
        manager.delete(url(t, f"/leads/{other['id']}"), headers=csrf(manager)).status_code == 403
    )  # delete = owner/admin
    assert (
        manager.post(url(t, "/tags"), json={"name": "VIP"}, headers=csrf(manager)).status_code
        == 403
    )
    assert manager.post(url(t, "/leads"), json={"first_name": "No csrf"}).status_code == 403


# ------------------------------------------------------------------ DNC & consent


def test_dnc_and_consent_are_protected(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner, manager = crm["t"], crm["owner"], crm["manager"]
    lead = mk(owner, t, first_name="Opt", phone="+919876500001")
    lid = lead["id"]
    # Anyone who can edit may SET do-not-contact (restrictive).
    r = manager.patch(
        url(t, f"/leads/{lid}"),
        json={"do_not_contact": True, "dnc_reason": "Asked on call"},
        headers=csrf(manager),
    )
    assert r.json()["do_not_contact"] is True and r.json()["contact_eligibility"] == "restricted"
    # Clearing via ordinary edit is refused; via the action it needs crm.dnc.manage + reason.
    assert (
        manager.patch(
            url(t, f"/leads/{lid}"), json={"do_not_contact": False}, headers=csrf(manager)
        ).json()["error"]["code"]
        == "dnc_protected"
    )
    assert (
        manager.post(
            url(t, f"/leads/{lid}/dnc"),
            json={"do_not_contact": False, "reason": "Customer asked"},
            headers=csrf(manager),
        ).status_code
        == 403
    )
    cleared = owner.post(
        url(t, f"/leads/{lid}/dnc"),
        json={"do_not_contact": False, "reason": "Re-subscribed in writing"},
        headers=csrf(owner),
    )
    assert (
        cleared.json()["do_not_contact"] is False
        and cleared.json()["contact_eligibility"] == "unknown"
    )
    # Consent needs evidence and the dnc.manage permission.
    assert (
        manager.post(
            url(t, f"/leads/{lid}/consent"),
            json={"status": "granted", "source": "web form"},
            headers=csrf(manager),
        ).status_code
        == 403
    )
    no_src = owner.post(
        url(t, f"/leads/{lid}/consent"), json={"status": "granted"}, headers=csrf(owner)
    )
    assert no_src.status_code == 422
    granted = owner.post(
        url(t, f"/leads/{lid}/consent"),
        json={"status": "granted", "source": "Signed form #12", "scope": "calls"},
        headers=csrf(owner),
    )
    assert granted.json()["contact_eligibility"] == "eligible" and granted.json()["consent_at"]
    withdrawn = owner.post(
        url(t, f"/leads/{lid}/consent"),
        json={"status": "withdrawn", "source": "Email"},
        headers=csrf(owner),
    )
    assert withdrawn.json()["contact_eligibility"] == "restricted"
    types = [e["event_type"] for e in owner.get(url(t, f"/leads/{lid}/activity")).json()["items"]]
    assert {"lead.dnc_set", "lead.dnc_cleared", "lead.consent_updated"} <= set(types)
    assert any(
        e["event_type"] == "crm.dnc.cleared"
        for e in owner.get(f"/api/v1/tenants/{t}/audit-events").json()["events"]
    )
    # Eligibility filter (future campaign gate).
    assert owner.get(url(t, "/leads?eligibility=eligible")).json()["total"] == 0
    assert owner.get(url(t, "/leads?eligibility=restricted")).json()["total"] == 1


# ------------------------------------------------------------------ notes, tags, custom fields


def test_notes_tags_and_custom_fields(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner, agent = crm["t"], crm["owner"], crm["agent"]
    lead = mk(owner, t, first_name="Meta", assigned_user_id=crm["ids"]["agent"])
    lid = lead["id"]
    note = agent.post(
        url(t, f"/leads/{lid}/notes"),
        json={"body": "<script>alert(1)</script> Called, call back Monday"},
        headers=csrf(agent),
    ).json()
    assert note["body"].startswith("<script>")  # stored as plain text; rendered as text by the UI
    other_note = owner.post(
        url(t, f"/leads/{lid}/notes"), json={"body": "Owner note"}, headers=csrf(owner)
    ).json()
    assert (
        agent.delete(
            url(t, f"/leads/{lid}/notes/{other_note['id']}"), headers=csrf(agent)
        ).status_code
        == 403
    )
    assert (
        agent.delete(url(t, f"/leads/{lid}/notes/{note['id']}"), headers=csrf(agent)).status_code
        == 204
    )

    vip = owner.post(
        url(t, "/tags"), json={"name": "VIP", "color_key": "amber"}, headers=csrf(owner)
    ).json()
    hot = owner.post(url(t, "/tags"), json={"name": "Hot"}, headers=csrf(owner)).json()
    assert (
        owner.post(url(t, "/tags"), json={"name": "vip"}, headers=csrf(owner)).json()["error"][
            "code"
        ]
        == "tag_exists"
    )
    tagged = agent.put(
        url(t, f"/leads/{lid}/tags"), json={"tag_ids": [vip["id"], hot["id"]]}, headers=csrf(agent)
    ).json()
    assert {x["name"] for x in tagged["tags"]} == {"VIP", "Hot"}
    assert owner.get(url(t, f"/leads?tag={vip['id']}")).json()["total"] == 1

    budget = owner.post(
        url(t, "/custom-fields"),
        json={"field_key": "budget", "label": "Budget", "field_type": "number"},
        headers=csrf(owner),
    ).json()
    owner.post(
        url(t, "/custom-fields"),
        json={
            "field_key": "plan",
            "label": "Plan",
            "field_type": "select",
            "options": ["Basic", "Pro"],
        },
        headers=csrf(owner),
    )
    ok = agent.patch(
        url(t, f"/leads/{lid}"),
        json={"custom_fields": {"budget": "25,000", "plan": "Pro"}},
        headers=csrf(agent),
    )
    assert ok.json()["custom_fields"] == {"budget": 25000, "plan": "Pro"}
    bad = agent.patch(
        url(t, f"/leads/{lid}"), json={"custom_fields": {"plan": "Enterprise"}}, headers=csrf(agent)
    )
    assert bad.status_code == 400 and bad.json()["error"]["details"]["field"] == "plan"
    assert owner.get(url(t, "/leads?custom_key=plan&custom_value=Pro")).json()["total"] == 1
    # Removing an option in use, or deleting a field with values, needs care.
    in_use = owner.patch(
        url(t, f"/custom-fields/{_field_id(owner, t, 'plan')}"),
        json={"options": ["Basic"]},
        headers=csrf(owner),
    )
    assert in_use.json()["error"]["code"] == "option_in_use"
    refuse = owner.delete(url(t, f"/custom-fields/{budget['id']}"), headers=csrf(owner))
    assert refuse.json()["error"]["code"] == "confirmation_required"
    assert owner.delete(
        url(t, f"/custom-fields/{budget['id']}?confirm=true"), headers=csrf(owner)
    ).json() == {"values_deleted": 1}
    assert owner.delete(url(t, f"/tags/{vip['id']}"), headers=csrf(owner)).json() == {
        "leads_affected": 1
    }


def _field_id(c: TestClient, t: str, key: str) -> str:
    return next(f["id"] for f in c.get(url(t, "/custom-fields")).json() if f["field_key"] == key)


# ------------------------------------------------------------------ list, search, sort, pagination


def test_search_filters_sort_pagination(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner = crm["t"], crm["owner"]
    for i, (name, company, status) in enumerate(
        [
            ("Zara", "Alpha", "new"),
            ("Bilal", "Beta", "interested"),
            ("Chen", "Gamma", "interested"),
            ("Dev", "Alpha", "qualified"),
        ]
    ):
        mk(
            owner,
            t,
            first_name=name,
            company_name=company,
            status=status,
            phone=f"+91987650{1000 + i}",
            assigned_user_id=crm["ids"]["agent"] if i % 2 else None,
            source="referral" if i == 3 else "manual",
        )
    get = lambda q: owner.get(url(t, f"/leads{q}")).json()  # noqa: E731
    assert get("?q=alph")["total"] == 2
    assert get("?q=6501001")["total"] == 1 and get("?q=6501001")["items"][0]["name"] == "Bilal"
    assert get("?q=100%25")["total"] == 0  # wildcard characters are escaped
    assert get("?q=Zara1001")["total"] == 0  # digits inside text don't trigger phone matching
    assert get("?q=%2B91 98765 01001")["total"] == 1  # formatted phone queries do
    assert get("?status=interested")["total"] == 2
    assert get("?status=interested&status=qualified")["total"] == 3
    assert get("?assigned=unassigned")["total"] == 2
    assert get(f"?assigned={crm['ids']['agent']}")["total"] == 2
    assert get("?source=referral")["items"][0]["name"] == "Dev"
    names = [x["name"] for x in get("?sort=name&direction=asc")["items"]]
    assert names == ["Bilal", "Chen", "Dev", "Zara"]
    page1, page2 = (
        get("?sort=name&direction=asc&page_size=3"),
        get("?sort=name&direction=asc&page_size=3&page=2"),
    )
    assert (
        page1["total"] == 4
        and len(page1["items"]) == 3
        and [x["name"] for x in page2["items"]] == ["Zara"]
    )
    assert owner.get(url(t, "/leads?status=bogus")).status_code == 400
    assert owner.get(url(t, "/leads?page_size=500")).status_code == 422
    assert get("?q=nobody-here")["items"] == []


# ------------------------------------------------------------------ bulk & export


def test_bulk_actions_with_partial_failure(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner, agent = crm["t"], crm["owner"], crm["agent"]
    a = mk(agent, t, first_name="Mine")
    b = mk(owner, t, first_name="Not mine")
    tag = owner.post(url(t, "/tags"), json={"name": "Bulk"}, headers=csrf(owner)).json()
    r = agent.post(
        url(t, "/leads/bulk"),
        json={
            "action": "add_tags",
            "lead_ids": [a["id"], b["id"], str(uuid.uuid4())],
            "params": {"tag_ids": [tag["id"]]},
        },
        headers=csrf(agent),
    ).json()
    assert r["matched"] == 2 and r["succeeded"] == 1
    assert {f["reason"] for f in r["failed"]} == {"forbidden", "not_found"}
    assert (
        agent.post(
            url(t, "/leads/bulk"),
            json={"action": "assign", "lead_ids": [a["id"]], "params": {"user_id": None}},
            headers=csrf(agent),
        ).status_code
        == 403
    )
    r = owner.post(
        url(t, "/leads/bulk"),
        json={"action": "status", "filter": {"q": "mine"}, "params": {"status": "qualified"}},
        headers=csrf(owner),
    ).json()
    assert r["succeeded"] == 2
    r = owner.post(
        url(t, "/leads/bulk"),
        json={
            "action": "assign",
            "lead_ids": [a["id"], b["id"]],
            "params": {"user_id": crm["ids"]["manager"]},
        },
        headers=csrf(owner),
    ).json()
    assert r["succeeded"] == 2
    assert owner.get(url(t, f"/leads?assigned={crm['ids']['manager']}")).json()["total"] == 2
    r = owner.post(
        url(t, "/leads/bulk"),
        json={"action": "archive", "filter": {"status": ["qualified"]}},
        headers=csrf(owner),
    ).json()
    assert r["succeeded"] == 2 and owner.get(url(t, "/leads")).json()["total"] == 0


def test_export_is_permissioned_audited_and_injection_safe(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner, agent = crm["t"], crm["owner"], crm["agent"]
    mk(
        owner,
        t,
        first_name='=HYPERLINK("http://evil")',
        company_name="+cmd|' /C calc'!A0",
        email="x@example.com",
    )
    mk(owner, t, first_name="Normal", phone="+919876501111")
    assert agent.post(url(t, "/leads/export"), json={}, headers=csrf(agent)).status_code == 403
    res = owner.post(
        url(t, "/leads/export"), json={"filter": {"archived": "active"}}, headers=csrf(owner)
    )
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/csv")
    assert (
        res.headers["x-export-rows"] == "2" and "attachment" in res.headers["content-disposition"]
    )
    rows = list(csv.DictReader(io.StringIO(res.text)))
    evil = next(r for r in rows if "HYPERLINK" in r["first_name"])
    assert evil["first_name"].startswith("'=") and evil["company"].startswith("'+")
    assert next(r for r in rows if r["first_name"] == "Normal")["phone"] == "'+919876501111"
    assert "address" not in rows[0] and "notes" not in rows[0]  # sensitive extras excluded
    assert any(
        e["event_type"] == "crm.export"
        for e in owner.get(f"/api/v1/tenants/{t}/audit-events").json()["events"]
    )


def test_overview_counts_match(crm: dict) -> None:  # type: ignore[type-arg]
    t, owner = crm["t"], crm["owner"]
    mk(owner, t, first_name="One", status="interested")
    x = mk(owner, t, first_name="Two")
    owner.patch(url(t, f"/leads/{x['id']}"), json={"do_not_contact": True}, headers=csrf(owner))
    ov = owner.get(url(t, "/overview")).json()
    assert (
        ov["total"] == 2
        and ov["by_status"]["interested"] == 1
        and ov["unassigned"] == 2
        and ov["do_not_contact"] == 1
    )


# ------------------------------------------------------------------ tenant isolation


def test_crm_tenant_isolation(crm: dict, auth_env: str) -> None:  # type: ignore[type-arg]
    from app.main import create_app

    t, owner = crm["t"], crm["owner"]
    lead = mk(owner, t, first_name="Secret", phone="+919876509999")
    tag = owner.post(url(t, "/tags"), json={"name": "A-only"}, headers=csrf(owner)).json()
    note = owner.post(
        url(t, f"/leads/{lead['id']}/notes"), json={"body": "secret"}, headers=csrf(owner)
    ).json()
    with TestClient(create_app(), client=("203.0.113.250", 1)) as other:
        signed_in(other, "crm-other@example.com")
        tb = workspace_id(other, "Other Co", "other-co")
        for method, path in [
            ("GET", "/leads"),
            ("GET", f"/leads/{lead['id']}"),
            ("PATCH", f"/leads/{lead['id']}"),
            ("DELETE", f"/leads/{lead['id']}"),
            ("GET", f"/leads/{lead['id']}/notes"),
            ("GET", f"/leads/{lead['id']}/activity"),
            ("GET", "/tags"),
            ("GET", "/custom-fields"),
            ("POST", "/leads/export"),
            ("GET", "/imports"),
            ("GET", "/overview"),
        ]:
            res = other.request(
                method, url(t, path), json={} if method != "GET" else None, headers=csrf(other)
            )
            assert res.status_code == 404, (method, path, res.status_code)
        # Tampering: A's IDs through B's own workspace.
        assert other.get(url(tb, f"/leads/{lead['id']}")).status_code == 404
        assert (
            other.delete(
                url(tb, f"/leads/{lead['id']}/notes/{note['id']}"), headers=csrf(other)
            ).status_code
            == 404
        )
        b_lead = mk(other, tb, first_name="Mine")
        assert (
            other.put(
                url(tb, f"/leads/{b_lead['id']}/tags"),
                json={"tag_ids": [tag["id"]]},
                headers=csrf(other),
            ).json()["error"]["code"]
            == "tag_not_found"
        )
        assert (
            other.patch(
                url(tb, f"/leads/{b_lead['id']}"),
                json={"assigned_user_id": crm["ids"]["owner"]},
                headers=csrf(other),
            ).json()["error"]["code"]
            == "invalid_assignee"
        )
        # Duplicate detection is per tenant: same phone is fine in B.
        assert (
            other.post(
                url(tb, "/leads"),
                json={"first_name": "Same", "phone": "+919876509999"},
                headers=csrf(other),
            ).status_code
            == 201
        )
        r = other.post(
            url(tb, "/leads/bulk"),
            json={"action": "archive", "lead_ids": [lead["id"]]},
            headers=csrf(other),
        ).json()
        assert r["matched"] == 0 and r["failed"] == [{"id": lead["id"], "reason": "not_found"}]
    assert owner.get(url(t, f"/leads/{lead['id']}")).json()["archived_at"] is None


def test_crm_rls_at_database_level(crm: dict, auth_env: str) -> None:  # type: ignore[type-arg]
    from sqlalchemy import create_engine

    from tests.conftest import _sqlalchemy_url

    mk(crm["owner"], crm["t"], first_name="Row", phone="+919876508888")
    engine = create_engine(_sqlalchemy_url(auth_env), connect_args={"options": "-c role=kvl_app"})
    try:
        with engine.begin() as conn:
            for table in ("leads", "lead_tags", "lead_activity_events", "lead_import_jobs"):
                assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table  # noqa: S608
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": crm["t"]})
            assert conn.execute(text("SELECT count(*) FROM leads")).scalar() == 1
    finally:
        engine.dispose()
