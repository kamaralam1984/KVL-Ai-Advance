"""Role/permission foundation and privilege-escalation guards (spec §13.5)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PLATFORM_PERMISSIONS, PLATFORM_ROLES, TENANT_PERMISSIONS
from app.db.models import Permission, Role, RolePermission, SecurityEvent, User
from app.services import authorization
from tests.auth_helpers import csrf, login, register_verified, signed_in

pytestmark = pytest.mark.db


def _user_id(db: Session, email: str) -> str:
    db.expire_all()
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    return str(user.id)


def _grant(db: Session, email: str, role: str) -> None:
    """Trusted operator grant (same path as the CLI)."""
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    authorization.assign_role(
        db, target_user_id=user.id, role_name=role, actor_id=None, actor_perms=None, client=None
    )


def _client(app: object, ip: str) -> TestClient:
    return TestClient(app, client=(ip, 1))  # type: ignore[arg-type]


def test_database_catalog_matches_reviewed_code(db_session: Session) -> None:
    rows = db_session.scalars(select(Permission)).all()
    assert {p.key: p.description for p in rows if p.scope == "platform"} == PLATFORM_PERMISSIONS
    assert {p.key: p.description for p in rows if p.scope == "tenant"} == TENANT_PERMISSIONS
    rows = db_session.execute(
        select(Role.name, Permission.key)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    ).all()
    db_roles: dict[str, set[str]] = {name: set() for name in db_session.scalars(select(Role.name))}
    for name, key in rows:
        db_roles[name].add(key)
    assert db_roles == {name: set(perms) for name, (_, perms) in PLATFORM_ROLES.items()}


def test_unauthenticated_and_unauthorised_access_denied(auth_client: TestClient) -> None:
    assert auth_client.get("/api/v1/security/events").status_code == 401
    signed_in(auth_client, "plain@example.com")
    res = auth_client.get("/api/v1/security/events")
    assert res.status_code == 403 and res.json()["error"]["code"] == "forbidden"
    assert auth_client.get("/api/v1/authz/roles").status_code == 403


def test_privileged_user_reads_security_events(
    auth_client: TestClient, db_session: Session
) -> None:
    signed_in(auth_client, "owner@example.com")
    _grant(db_session, "owner@example.com", "platform_owner")
    res = auth_client.get("/api/v1/security/events?limit=2")
    assert res.status_code == 200
    body = res.json()
    assert len(body["events"]) == 2 and body["next_before"] is not None
    page2 = auth_client.get("/api/v1/security/events", params={"before": body["next_before"]})
    assert page2.status_code == 200
    filtered = auth_client.get("/api/v1/security/events?event_type=login").json()["events"]
    assert filtered and all(e["event_type"] == "login" for e in filtered)
    roles = auth_client.get("/api/v1/authz/roles").json()["roles"]
    assert {r["name"] for r in roles} == set(PLATFORM_ROLES)


def test_role_assignment_and_escalation_guards(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with (
        _client(app, "203.0.113.20") as owner,
        _client(app, "203.0.113.21") as admin,
        _client(app, "203.0.113.22") as manager,
    ):
        signed_in(owner, "o@example.com")
        signed_in(admin, "a@example.com")
        signed_in(manager, "m@example.com")
        register_verified(owner, "target@example.com")
        _grant(db_session, "o@example.com", "platform_owner")
        _grant(db_session, "m@example.com", "platform_support")
        target = _user_id(db_session, "target@example.com")
        admin_id = _user_id(db_session, "a@example.com")
        owner_id = _user_id(db_session, "o@example.com")
        url = f"/api/v1/authz/users/{admin_id}/roles"

        # CSRF is required for privileged writes.
        assert owner.post(url, json={"role": "platform_admin"}).status_code == 403
        res = owner.post(url, json={"role": "platform_admin"}, headers=csrf(owner))
        assert res.status_code == 200 and res.json()["roles"] == ["platform_admin"]
        assert res.json()["changed"] is True
        assert (
            owner.post(url, json={"role": "platform_admin"}, headers=csrf(owner)).json()["changed"]
            is False
        )

        # Manager lacks roles.manage entirely.
        denied = manager.post(
            f"/api/v1/authz/users/{target}/roles",
            json={"role": "platform_support"},
            headers=csrf(manager),
        )
        assert denied.status_code == 403

        # Admin may grant roles within its own permissions...
        ok = admin.post(
            f"/api/v1/authz/users/{target}/roles",
            json={"role": "platform_support"},
            headers=csrf(admin),
        )
        assert ok.status_code == 200
        # ...but never the owner role, and never change its own roles.
        esc = admin.post(
            f"/api/v1/authz/users/{target}/roles",
            json={"role": "platform_owner"},
            headers=csrf(admin),
        )
        assert esc.status_code == 403 and esc.json()["error"]["code"] == "privilege_escalation"
        selfie = admin.post(url, json={"role": "platform_owner"}, headers=csrf(admin))
        assert selfie.status_code == 403 and selfie.json()["error"]["code"] == "self_role_change"
        rm_owner = admin.delete(
            f"/api/v1/authz/users/{owner_id}/roles/platform_owner", headers=csrf(admin)
        )
        assert rm_owner.status_code == 403

        # Unknown role / user.
        assert (
            owner.post(
                f"/api/v1/authz/users/{target}/roles", json={"role": "god"}, headers=csrf(owner)
            ).status_code
            == 404
        )
        missing = owner.post(
            "/api/v1/authz/users/00000000-0000-0000-0000-000000000000/roles",
            json={"role": "platform_support"},
            headers=csrf(owner),
        )
        assert missing.status_code == 404

        # Owner removes admin role; admin loses privileged access immediately.
        assert owner.delete(f"{url}/platform_admin", headers=csrf(owner)).status_code == 200
        assert admin.get("/api/v1/authz/roles").status_code == 403

    events = db_session.scalars(
        select(SecurityEvent).where(SecurityEvent.event_type.in_(["role_assigned", "role_removed"]))
    ).all()
    api_events = [e for e in events if e.actor_user_id is not None]
    assert {e.details["role"] for e in api_events} >= {"platform_admin", "platform_support"}


def test_last_owner_cannot_be_removed(auth_client: TestClient, db_session: Session) -> None:
    register_verified(auth_client, "solo@example.com")
    _grant(db_session, "solo@example.com", "platform_owner")
    user = db_session.scalar(select(User).where(User.email == "solo@example.com"))
    assert user is not None
    from app.core.errors import AppError

    with pytest.raises(AppError) as exc:
        authorization.remove_role(
            db_session,
            target_user_id=user.id,
            role_name="platform_owner",
            actor_id=None,
            actor_perms=None,
            client=None,
        )
    assert exc.value.code == "last_owner"


def test_admin_can_revoke_another_users_sessions(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with _client(app, "203.0.113.30") as admin, _client(app, "203.0.113.31") as victim:
        signed_in(admin, "sec@example.com")
        signed_in(victim, "victim@example.com")
        _grant(db_session, "sec@example.com", "platform_admin")
        vid = _user_id(db_session, "victim@example.com")
        assert (
            victim.post(
                f"/api/v1/authz/users/{vid}/sessions/revoke-all", headers=csrf(victim)
            ).status_code
            == 403
        )
        res = admin.post(f"/api/v1/authz/users/{vid}/sessions/revoke-all", headers=csrf(admin))
        assert res.status_code == 200 and res.json() == {"revoked": 1}
        assert victim.get("/api/v1/auth/me").status_code == 401


def test_cli_assigns_role(
    auth_client: TestClient, db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.cli import main

    register_verified(auth_client, "cli@example.com")
    assert main(["assign-role", "--email", "CLI@example.com", "--role", "platform_owner"]) == 0
    assert "platform_owner" in capsys.readouterr().out
    assert main(["assign-role", "--email", "missing@example.com", "--role", "platform_owner"]) == 1
    assert login(auth_client, "cli@example.com").json()["roles"] == ["platform_owner"]
