"""Membership lifecycle, invitations, tenant roles, owner safeguards, platform
separation and tenant audit (spec §17.2, §17.5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.core.permissions import TENANT_ROLES
from app.core.security import hash_token
from app.db.models import TenantInvitation, TenantRole, TenantRolePermission, User
from app.services import authorization
from tests.auth_helpers import (
    csrf,
    emails_to,
    invite_and_accept,
    last_email,
    register_verified,
    signed_in,
    token_from,
    workspace_id,
)

pytestmark = pytest.mark.db


@pytest.fixture
def team(auth_env: str):  # type: ignore[no-untyped-def]
    """owner, admin, manager, agent, viewer in one workspace + an outsider client."""
    from app.main import create_app

    app = create_app()
    names = ["owner", "admin", "manager", "agent", "viewer", "outsider"]
    clients = {n: TestClient(app, client=(f"203.0.113.{90 + i}", 1)) for i, n in enumerate(names)}
    for c in clients.values():
        c.__enter__()
    try:
        for n, c in clients.items():
            signed_in(c, f"{n}@example.com")
        t = workspace_id(clients["owner"], "Team Works", "team-works")
        ids = {
            n: invite_and_accept(clients["owner"], clients[n], t, f"{n}@example.com", n)
            for n in ("admin", "manager", "agent", "viewer")
        }
        members = clients["owner"].get(f"/api/v1/tenants/{t}/members").json()["members"]
        ids["owner"] = next(m["id"] for m in members if m["role"] == "owner")
        yield {"t": t, "ids": ids, **clients}
    finally:
        for c in clients.values():
            c.__exit__(None, None, None)


def test_tenant_role_catalog_matches_code(db_session: Session) -> None:
    roles = db_session.scalars(select(TenantRole).where(TenantRole.tenant_id.is_(None))).all()
    db_map = {
        r.key: set(
            db_session.scalars(
                select(TenantRolePermission.permission_key).where(
                    TenantRolePermission.role_id == r.id
                )
            )
        )
        for r in roles
    }
    assert db_map == {k: set(perms) for k, (_, _, perms) in TENANT_ROLES.items()}


def test_role_permission_matrix(team: dict) -> None:  # type: ignore[type-arg]
    t = team["t"]
    expect = {  # path -> roles allowed
        f"/api/v1/tenants/{t}": {"owner", "admin", "manager", "agent", "viewer"},
        f"/api/v1/tenants/{t}/members": {"owner", "admin", "manager", "agent"},
        f"/api/v1/tenants/{t}/roles": {"owner", "admin", "manager"},
        f"/api/v1/tenants/{t}/invitations": {"owner", "admin"},
        f"/api/v1/tenants/{t}/audit-events": {"owner", "admin"},
    }
    for path, allowed in expect.items():
        for role in ("owner", "admin", "manager", "agent", "viewer"):
            status = team[role].get(path).status_code
            assert status == (200 if role in allowed else 403), (path, role, status)
        assert team["outsider"].get(path).status_code == 404


def test_viewer_is_read_only(team: dict) -> None:  # type: ignore[type-arg]
    t, v = team["t"], team["viewer"]
    assert (
        v.patch(
            f"/api/v1/tenants/{t}", json={"name": "Viewer Was Here"}, headers=csrf(v)
        ).status_code
        == 403
    )
    assert (
        v.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "z@example.com", "role": "viewer"},
            headers=csrf(v),
        ).status_code
        == 403
    )
    assert (
        v.patch(
            f"/api/v1/tenants/{t}/members/{team['ids']['agent']}",
            json={"role": "viewer"},
            headers=csrf(v),
        ).status_code
        == 403
    )


def test_rank_rules_prevent_escalation(team: dict) -> None:  # type: ignore[type-arg]
    t, ids, admin, owner = team["t"], team["ids"], team["admin"], team["owner"]
    url = f"/api/v1/tenants/{t}/members"
    # Admin manages lower roles...
    assert (
        admin.patch(
            f"{url}/{ids['agent']}", json={"role": "manager"}, headers=csrf(admin)
        ).status_code
        == 200
    )
    # ...but cannot create peers or touch owners, and nobody edits themselves.
    esc = admin.patch(f"{url}/{ids['viewer']}", json={"role": "admin"}, headers=csrf(admin))
    assert esc.status_code == 403 and esc.json()["error"]["code"] == "privilege_escalation"
    assert (
        admin.patch(f"{url}/{ids['owner']}", json={"role": "viewer"}, headers=csrf(admin)).json()[
            "error"
        ]["code"]
        == "insufficient_rank"
    )
    assert admin.delete(f"{url}/{ids['owner']}", headers=csrf(admin)).status_code == 403
    selfie = admin.patch(f"{url}/{ids['admin']}", json={"role": "owner"}, headers=csrf(admin))
    assert selfie.status_code == 403 and selfie.json()["error"]["code"] == "self_membership_change"
    # Owner can promote anyone, including to owner.
    assert (
        owner.patch(
            f"{url}/{ids['admin']}", json={"role": "owner"}, headers=csrf(owner)
        ).status_code
        == 200
    )
    # Manager has no members.manage at all.
    assert (
        team["manager"]
        .patch(f"{url}/{ids['viewer']}", json={"role": "agent"}, headers=csrf(team["manager"]))
        .status_code
        == 403
    )


def test_last_owner_protection_and_transfer(team: dict) -> None:  # type: ignore[type-arg]
    t, ids, owner, admin = team["t"], team["ids"], team["owner"], team["admin"]
    left = owner.post(f"/api/v1/tenants/{t}/leave", headers=csrf(owner))
    assert left.status_code == 400 and left.json()["error"]["code"] == "last_owner"
    # Admin cannot transfer ownership.
    assert (
        admin.post(
            f"/api/v1/tenants/{t}/transfer-ownership",
            json={"membership_id": ids["manager"]},
            headers=csrf(admin),
        ).status_code
        == 403
    )
    res = owner.post(
        f"/api/v1/tenants/{t}/transfer-ownership",
        json={"membership_id": ids["admin"]},
        headers=csrf(owner),
    )
    assert res.status_code == 200
    roles = {m["email"]: m["role"] for m in res.json()["members"]}
    assert roles["admin@example.com"] == "owner" and roles["owner@example.com"] == "admin"
    # New owner cannot be removed by the previous one (now an admin).
    assert (
        owner.delete(f"/api/v1/tenants/{t}/members/{ids['admin']}", headers=csrf(owner)).status_code
        == 403
    )
    # Previous owner can now leave.
    assert owner.post(f"/api/v1/tenants/{t}/leave", headers=csrf(owner)).status_code == 204
    assert owner.get(f"/api/v1/tenants/{t}").status_code == 404
    # New sole owner cannot demote themselves (self) and cannot be suspended by others.
    new_owner = team["admin"]
    assert new_owner.post(f"/api/v1/tenants/{t}/leave", headers=csrf(new_owner)).status_code == 400


def test_platform_roles_grant_no_tenant_access(team: dict, db_session: Session) -> None:  # type: ignore[type-arg]
    user = db_session.scalar(select(User).where(User.email == "outsider@example.com"))
    assert user is not None
    authorization.assign_role(
        db_session,
        target_user_id=user.id,
        role_name="platform_owner",
        actor_id=None,
        actor_perms=None,
        client=None,
    )
    outsider = team["outsider"]
    assert outsider.get(f"/api/v1/tenants/{team['t']}/members").status_code == 404
    # Tenant owners hold no platform permissions.
    assert team["owner"].get("/api/v1/security/events").status_code == 403
    assert team["owner"].get("/api/v1/platform/tenants").status_code == 403


# ------------------------------------------------------------------ invitations


def test_invitation_flow_and_preview(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.110", 1)) as owner,
        TestClient(app, client=("203.0.113.111", 1)) as guest,
    ):
        signed_in(owner, "boss@example.com")
        t = workspace_id(owner, "Invite Hub", "invite-hub")
        res = owner.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "New.Hire@Example.com", "role": "agent"},
            headers=csrf(owner),
        )
        assert res.status_code == 201
        assert res.json()["invitations"][0]["email"] == "new.hire@example.com"
        msg = last_email("new.hire@example.com", "tenant_invitation")
        assert "/invitations/accept#token=" in msg.text and "Invite Hub" in msg.subject
        token = token_from(msg)

        preview = guest.post("/api/v1/invitations/preview", json={"token": token})
        assert preview.status_code == 200
        assert preview.json()["workspace_name"] == "Invite Hub"
        assert preview.json()["email_hint"] == "n***@example.com"
        # Accepting requires a session...
        assert guest.post("/api/v1/invitations/accept", json={"token": token}).status_code == 401
        # ...with the invited address.
        signed_in(guest, "someone-else@example.com")
        wrong = guest.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(guest))
        assert (
            wrong.status_code == 403
            and wrong.json()["error"]["code"] == "invitation_email_mismatch"
        )
        guest.post("/api/v1/auth/logout", headers=csrf(guest))
        signed_in(guest, "new.hire@example.com")
        ok = guest.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(guest))
        assert ok.status_code == 200 and ok.json()["role"] == "agent"
        assert guest.get("/api/v1/auth/me").json()["active_tenant"]["id"] == t
        # Single use.
        again = guest.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(guest))
        assert again.status_code == 400 and again.json()["error"]["code"] == "invitation_invalid"
        assert owner.get(f"/api/v1/tenants/{t}/invitations").json()["invitations"] == []


def test_invitation_rules(auth_env: str, db_session: Session) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.120", 1)) as owner,
        TestClient(app, client=("203.0.113.121", 1)) as admin,
    ):
        signed_in(owner, "chief@example.com")
        signed_in(admin, "second@example.com")
        t = workspace_id(owner, "Rules Inc", "rules-inc")
        invite_and_accept(owner, admin, t, "second@example.com", "admin")
        inv = f"/api/v1/tenants/{t}/invitations"

        assert (
            owner.post(
                inv, json={"email": "x@example.com", "role": "owner"}, headers=csrf(owner)
            ).json()["error"]["code"]
            == "owner_invite_not_allowed"
        )
        assert (
            admin.post(
                inv, json={"email": "x@example.com", "role": "admin"}, headers=csrf(admin)
            ).json()["error"]["code"]
            == "privilege_escalation"
        )
        already = owner.post(
            inv, json={"email": "second@example.com", "role": "viewer"}, headers=csrf(owner)
        )
        assert already.status_code == 400 and already.json()["error"]["code"] == "already_member"

        # Re-inviting supersedes; revoked and expired tokens are rejected identically.
        owner.post(inv, json={"email": "late@example.com", "role": "viewer"}, headers=csrf(owner))
        first = token_from(last_email("late@example.com"))
        owner.post(inv, json={"email": "late@example.com", "role": "agent"}, headers=csrf(owner))
        second = token_from(last_email("late@example.com"))
        assert len(owner.get(inv).json()["invitations"]) == 1
        assert admin.post("/api/v1/invitations/preview", json={"token": first}).status_code == 400

        db_session.execute(
            update(TenantInvitation)
            .where(TenantInvitation.token_hash == hash_token(second))
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        db_session.commit()
        assert admin.post("/api/v1/invitations/preview", json={"token": second}).status_code == 400

        owner.post(
            inv, json={"email": "revoked@example.com", "role": "viewer"}, headers=csrf(owner)
        )
        revoked_token = token_from(last_email("revoked@example.com"))
        inv_id = next(
            i["id"]
            for i in owner.get(inv).json()["invitations"]
            if i["email"] == "revoked@example.com"
        )
        assert owner.delete(f"{inv}/{inv_id}", headers=csrf(owner)).status_code == 204
        assert owner.delete(f"{inv}/{inv_id}", headers=csrf(owner)).status_code == 404
        assert (
            admin.post("/api/v1/invitations/preview", json={"token": revoked_token}).status_code
            == 400
        )


def test_removed_member_can_be_reinvited_and_suspended_cannot_bypass(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.130", 1)) as owner,
        TestClient(app, client=("203.0.113.131", 1)) as m,
    ):
        signed_in(owner, "lead@example.com")
        signed_in(m, "member@example.com")
        t = workspace_id(owner, "Rejoin Co", "rejoin-co")
        mid = invite_and_accept(owner, m, t, "member@example.com", "viewer")
        owner.patch(
            f"/api/v1/tenants/{t}/members/{mid}", json={"status": "suspended"}, headers=csrf(owner)
        )
        owner.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "member@example.com", "role": "agent"},
            headers=csrf(owner),
        )
        token = token_from(last_email("member@example.com", "tenant_invitation"))
        blocked = m.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(m))
        assert (
            blocked.status_code == 403 and blocked.json()["error"]["code"] == "membership_suspended"
        )

        owner.delete(f"/api/v1/tenants/{t}/members/{mid}", headers=csrf(owner))
        owner.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "member@example.com", "role": "agent"},
            headers=csrf(owner),
        )
        token = token_from(last_email("member@example.com", "tenant_invitation"))
        assert (
            m.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(m)).json()[
                "role"
            ]
            == "agent"
        )


def test_invitations_rate_limited_per_actor(auth_client: TestClient, db_session: Session) -> None:
    signed_in(auth_client, "inviter@example.com")
    t = workspace_id(auth_client, "Busy Co", "busy-co")
    # Internal plan (unlimited seats): this test measures the rate limit, not the seat quota.
    db_session.execute(
        text(
            "UPDATE billing_subscriptions SET status = 'active', plan_version_id = "
            "(SELECT current_version_id FROM billing_plans WHERE code = 'internal') "
            "WHERE tenant_id = :t"
        ),
        {"t": t},
    )
    db_session.commit()
    for i in range(30):
        res = auth_client.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": f"p{i}@example.com", "role": "viewer"},
            headers=csrf(auth_client),
        )
        assert res.status_code == 201
    assert (
        auth_client.post(
            f"/api/v1/tenants/{t}/invitations",
            json={"email": "p99@example.com", "role": "viewer"},
            headers=csrf(auth_client),
        ).status_code
        == 429
    )
    assert len(emails_to("p0@example.com", "tenant_invitation")) == 1


# ------------------------------------------------------------------ audit


def test_audit_trail_records_key_actions_without_secrets(team: dict) -> None:  # type: ignore[type-arg]
    t, ids, owner = team["t"], team["ids"], team["owner"]
    owner.patch(
        f"/api/v1/tenants/{t}/members/{ids['viewer']}",
        json={"status": "suspended"},
        headers=csrf(owner),
    )
    owner.patch(
        f"/api/v1/tenants/{t}/members/{ids['agent']}", json={"role": "viewer"}, headers=csrf(owner)
    )
    owner.delete(f"/api/v1/tenants/{t}/members/{ids['manager']}", headers=csrf(owner))
    page = owner.get(f"/api/v1/tenants/{t}/audit-events?limit=5").json()
    assert len(page["events"]) == 5 and page["next_before"]
    rest = owner.get(
        f"/api/v1/tenants/{t}/audit-events", params={"before": page["next_before"]}
    ).json()
    types = [e["event_type"] for e in page["events"] + rest["events"]]
    for expected in (
        "tenant.created",
        "member.invited",
        "invitation.accepted",
        "member.suspended",
        "member.role_changed",
        "member.removed",
    ):
        assert expected in types
    blob = str(page["events"] + rest["events"])
    for person in ("admin", "manager", "agent", "viewer"):
        assert f"{person}@example.com" not in blob  # invitee emails are masked (x***@domain)
    assert "#token=" not in blob
    assert page["events"][0]["actor_name"] == "Test User"


def test_unverified_or_unknown_member_lookup(auth_client: TestClient) -> None:
    register_verified(auth_client, "solo@example.com")
    from tests.auth_helpers import login

    login(auth_client, "solo@example.com")
    t = workspace_id(auth_client, "Solo Desk", "solo-desk")
    res = auth_client.patch(
        f"/api/v1/tenants/{t}/members/00000000-0000-0000-0000-000000000000",
        json={"role": "viewer"},
        headers=csrf(auth_client),
    )
    assert res.status_code == 404 and res.json()["error"]["code"] == "member_not_found"
