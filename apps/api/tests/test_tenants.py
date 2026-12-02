"""Workspace creation, slugs, settings, archiving, switching (spec §17.1, §17.4, §17.6)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Tenant, TenantAuditEvent, TenantMembership
from tests.auth_helpers import (
    create_workspace,
    csrf,
    invite_and_accept,
    login,
    signed_in,
    workspace_id,
)

pytestmark = pytest.mark.db


def _count(db: Session, model: type) -> int:
    db.expire_all()
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


# ------------------------------------------------------------------ creation


def test_create_workspace_makes_creator_owner_and_active(
    auth_client: TestClient, db_session: Session
) -> None:
    signed_in(auth_client, "founder@example.com")
    assert auth_client.get("/api/v1/auth/me").json()["active_tenant"] is None
    res = create_workspace(
        auth_client, "  Kamar   Coaching ", timezone="Asia/Dubai", business_type="coaching"
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["name"] == "Kamar Coaching" and body["slug"] == "kamar-coaching"
    assert body["role"] == "owner" and "tenant.delete" in body["permissions"]
    assert body["settings"] == {
        "timezone": "Asia/Dubai",
        "locale": "en-IN",
        "business_type": "coaching",
    }

    me = auth_client.get("/api/v1/auth/me").json()
    assert me["active_tenant"]["id"] == body["id"] and me["active_tenant"]["role"] == "owner"
    assert me["roles"] == []  # still no platform role
    events = db_session.scalars(select(TenantAuditEvent)).all()
    assert [e.event_type for e in events] == ["tenant.created"]


def test_create_requires_csrf_and_auth(auth_client: TestClient) -> None:
    assert auth_client.post("/api/v1/tenants", json={"name": "Nope"}).status_code == 401
    signed_in(auth_client, "csrf@example.com")
    assert auth_client.post("/api/v1/tenants", json={"name": "Nope"}).status_code == 403


@pytest.mark.parametrize(
    ("payload", "status", "code"),
    [
        ({"name": "A"}, 422, "validation_error"),
        ({"name": "Valid", "slug": "ab"}, 422, "validation_error"),
        ({"name": "Valid", "slug": "Bad Slug!"}, 400, "invalid_slug"),
        ({"name": "Valid", "slug": "-edge-"}, 400, "invalid_slug"),
        ({"name": "Valid", "slug": "double--dash"}, 400, "invalid_slug"),
        ({"name": "Valid", "slug": "admin"}, 400, "invalid_slug"),
        ({"name": "Valid", "timezone": "Mars/Base"}, 422, "validation_error"),
        ({"name": "Valid", "locale": "xx"}, 422, "validation_error"),
        ({"name": "Valid", "settings": {"secret": "x"}}, 422, "validation_error"),
    ],
)
def test_create_validates_input(
    auth_client: TestClient, payload: dict, status: int, code: str
) -> None:  # type: ignore[type-arg]
    signed_in(auth_client, "validator@example.com")
    res = auth_client.post("/api/v1/tenants", json=payload, headers=csrf(auth_client))
    assert res.status_code == status, res.text
    assert res.json()["error"]["code"] == code


def test_duplicate_slug_rejected_without_orphans(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.50", 1)) as a,
        TestClient(app, client=("203.0.113.51", 1)) as b,
    ):
        signed_in(a, "a@example.com")
        signed_in(b, "b@example.com")
        assert create_workspace(a, "Shared Name", "shared-name").status_code == 201
        dup = create_workspace(b, "Other", "shared-name")
        assert dup.status_code == 409 and dup.json()["error"]["code"] == "slug_taken"
        # Auto-suggested slug avoids the collision.
        auto = create_workspace(b, "Shared Name")
        assert auto.status_code == 201 and auto.json()["slug"] == "shared-name-2"
    assert _count(db_session, Tenant) == 2
    assert _count(db_session, TenantMembership) == 2


def test_creation_is_transactional(
    auth_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import tenant_service

    signed_in(auth_client, "tx@example.com")

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("audit store down")

    monkeypatch.setattr(tenant_service, "record_tenant_event", boom)
    res = create_workspace(auth_client, "Half Made")
    assert res.status_code == 500
    assert _count(db_session, Tenant) == 0 and _count(db_session, TenantMembership) == 0


def test_slug_check_and_suggestion(auth_client: TestClient) -> None:
    signed_in(auth_client, "slugs@example.com")
    create_workspace(auth_client, "Taken Co", "taken-co")
    check = lambda **q: auth_client.get("/api/v1/tenants/slug-check", params=q).json()  # noqa: E731
    assert check(slug="taken-co") == {
        "slug": "taken-co",
        "available": False,
        "reason": "This address is already taken.",
    }
    assert check(slug="fresh-co")["available"] is True
    assert check(slug="support")["available"] is False
    assert check(name="Taken Co")["slug"] == "taken-co-2"
    assert check(name="Ünïcödé Café!")["slug"] == "unicode-cafe"


def test_workspace_creation_rate_limited(auth_client: TestClient) -> None:
    signed_in(auth_client, "spammer@example.com")
    for i in range(10):
        assert create_workspace(auth_client, f"Workspace {i}").status_code == 201
    assert create_workspace(auth_client, "One Too Many").status_code == 429


# ------------------------------------------------------------------ settings


def test_settings_update_permissions_and_audit(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.60", 1)) as owner,
        TestClient(app, client=("203.0.113.61", 1)) as manager,
        TestClient(app, client=("203.0.113.62", 1)) as agent,
    ):
        signed_in(owner, "owner@example.com")
        signed_in(manager, "manager@example.com")
        signed_in(agent, "agent@example.com")
        t = workspace_id(owner, "Settings Co", "settings-co")
        invite_and_accept(owner, manager, t, "manager@example.com", "manager")
        invite_and_accept(owner, agent, t, "agent@example.com", "agent")

        ok = owner.patch(
            f"/api/v1/tenants/{t}",
            json={
                "name": "Settings Company",
                "timezone": "Europe/London",
                "locale": "en-GB",
                "slug": "settings-company",
            },
            headers=csrf(owner),
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["slug"] == "settings-company"
        assert ok.json()["settings"]["timezone"] == "Europe/London"

        bad = owner.patch(
            f"/api/v1/tenants/{t}", json={"timezone": "Nowhere/Land"}, headers=csrf(owner)
        )
        assert bad.status_code == 422
        assert (
            owner.patch(
                f"/api/v1/tenants/{t}", json={"status": "suspended"}, headers=csrf(owner)
            ).status_code
            == 422
        )

        # Manager reads settings but cannot change them; agent cannot even read them.
        assert manager.get(f"/api/v1/tenants/{t}").json()["settings"]["locale"] == "en-GB"
        denied = manager.patch(f"/api/v1/tenants/{t}", json={"name": "Mine"}, headers=csrf(manager))
        assert denied.status_code == 403
        assert agent.get(f"/api/v1/tenants/{t}").json()["settings"] is None
    updates = db_session.scalars(
        select(TenantAuditEvent).where(TenantAuditEvent.event_type == "tenant.updated")
    ).all()
    assert len(updates) == 1
    assert updates[0].details["changed"]["slug"] == {
        "from": "settings-co",
        "to": "settings-company",
    }


def test_archive_requires_confirmation_and_owner(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.70", 1)) as owner,
        TestClient(app, client=("203.0.113.71", 1)) as admin,
    ):
        signed_in(owner, "o@example.com")
        signed_in(admin, "ad@example.com")
        t = workspace_id(owner, "Short Lived", "short-lived")
        invite_and_accept(owner, admin, t, "ad@example.com", "admin")
        assert (
            admin.post(
                f"/api/v1/tenants/{t}/archive",
                json={"confirm_slug": "short-lived"},
                headers=csrf(admin),
            ).status_code
            == 403
        )
        wrong = owner.post(
            f"/api/v1/tenants/{t}/archive", json={"confirm_slug": "nope"}, headers=csrf(owner)
        )
        assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "confirmation_mismatch"
        assert (
            owner.post(
                f"/api/v1/tenants/{t}/archive",
                json={"confirm_slug": "short-lived"},
                headers=csrf(owner),
            ).status_code
            == 204
        )
        for c in (owner, admin):
            assert c.get(f"/api/v1/tenants/{t}").status_code == 404
            assert c.get("/api/v1/tenants").json()["tenants"] == []
            assert c.get("/api/v1/auth/me").json()["active_tenant"] is None


# ------------------------------------------------------------------ switching


def test_switching_between_workspaces(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.80", 1)) as multi,
        TestClient(app, client=("203.0.113.81", 1)) as other,
    ):
        signed_in(multi, "multi@example.com")
        signed_in(other, "other@example.com")
        first = workspace_id(multi, "First Desk", "first-desk")
        second = workspace_id(multi, "Second Desk", "second-desk")
        foreign = workspace_id(other, "Foreign Desk", "foreign-desk")
        assert (
            multi.get("/api/v1/auth/me").json()["active_tenant"]["id"] == second
        )  # newest created

        listed = multi.get("/api/v1/tenants").json()["tenants"]
        assert [(w["slug"], w["active"]) for w in listed] == [
            ("first-desk", False),
            ("second-desk", True),
        ]
        switched = multi.post(
            "/api/v1/tenants/active", json={"tenant_id": first}, headers=csrf(multi)
        )
        assert switched.status_code == 200 and switched.json()["id"] == first
        assert multi.get("/api/v1/auth/me").json()["active_tenant"]["slug"] == "first-desk"

        assert (
            multi.post(
                "/api/v1/tenants/active", json={"tenant_id": foreign}, headers=csrf(multi)
            ).status_code
            == 404
        )
        assert (
            multi.post("/api/v1/tenants/active", json={"tenant_id": first}).status_code == 403
        )  # CSRF
        assert multi.get("/api/v1/auth/me").json()["active_tenant"]["slug"] == "first-desk"


def test_sign_in_restores_last_workspace(auth_client: TestClient) -> None:
    signed_in(auth_client, "returning@example.com")
    first = workspace_id(auth_client, "Alpha Team", "alpha-team")
    workspace_id(auth_client, "Beta Team", "beta-team")
    auth_client.post("/api/v1/tenants/active", json={"tenant_id": first}, headers=csrf(auth_client))
    auth_client.post("/api/v1/auth/logout", headers=csrf(auth_client))
    assert login(auth_client, "returning@example.com").json()["active_tenant"]["id"] == first


def test_legacy_timezone_aliases_are_accepted(auth_client: TestClient) -> None:
    """Browsers still report aliases such as Asia/Calcutta (canonical: Asia/Kolkata)."""
    signed_in(auth_client, "alias@example.com")
    res = create_workspace(auth_client, "Alias Desk", timezone="Asia/Calcutta")
    assert res.status_code == 201, res.text
    bad = create_workspace(auth_client, "Bad Zone", timezone="../../etc/passwd")
    assert bad.status_code == 422
