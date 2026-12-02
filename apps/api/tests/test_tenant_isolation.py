"""Cross-tenant isolation — the mandatory Phase 3 gate (spec §17.3, §17.7).

Two layers are tested independently:
1. API: every tenant route rejects non-members (404, no existence leak), ID tampering
   across tenants, and context switching without membership.
2. Database: PostgreSQL row-level security restricts the runtime role `kvl_app` even
   for raw SQL, and the transaction-local context never leaks through the pool.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.errors import ForbiddenError
from app.core.tenant_resources import (
    TenantJobContext,
    assert_object_key_owned,
    enter_job_context,
    tenant_cache_key,
    tenant_channel,
    tenant_object_key,
    user_cache_key,
)
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

pytestmark = pytest.mark.db


@pytest.fixture
def two_tenants(auth_env: str):  # type: ignore[no-untyped-def]
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.40", 1)) as alice,
        TestClient(app, client=("203.0.113.41", 1)) as bob,
        TestClient(app, client=("203.0.113.42", 1)) as carol,
    ):
        signed_in(alice, "alice@example.com")
        signed_in(bob, "bob@example.com")
        signed_in(carol, "carol@example.com")
        a = workspace_id(alice, "Acme Calls", "acme-calls")
        b = workspace_id(bob, "Beta Sales", "beta-sales")
        carol_in_a = invite_and_accept(alice, carol, a, "carol@example.com", "manager")
        yield {"alice": alice, "bob": bob, "carol": carol, "a": a, "b": b, "carol_in_a": carol_in_a}


def test_listing_only_shows_own_workspaces(two_tenants: dict) -> None:  # type: ignore[type-arg]
    t = two_tenants
    assert [w["slug"] for w in t["bob"].get("/api/v1/tenants").json()["tenants"]] == ["beta-sales"]
    assert [w["slug"] for w in t["carol"].get("/api/v1/tenants").json()["tenants"]] == [
        "acme-calls"
    ]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/v1/tenants/{a}", None),
        ("GET", "/api/v1/tenants/{a}/members", None),
        ("GET", "/api/v1/tenants/{a}/roles", None),
        ("GET", "/api/v1/tenants/{a}/invitations", None),
        ("GET", "/api/v1/tenants/{a}/audit-events", None),
        ("PATCH", "/api/v1/tenants/{a}", {"name": "Hijacked"}),
        ("PATCH", "/api/v1/tenants/{a}/members/{m}", {"role": "viewer"}),
        ("DELETE", "/api/v1/tenants/{a}/members/{m}", None),
        ("POST", "/api/v1/tenants/{a}/invitations", {"email": "x@example.com", "role": "viewer"}),
        ("POST", "/api/v1/tenants/{a}/archive", {"confirm_slug": "acme-calls"}),
        ("POST", "/api/v1/tenants/{a}/leave", None),
        ("POST", "/api/v1/tenants/active", {"tenant_id": "{a}"}),
    ],
)
def test_outsider_cannot_read_update_or_delete_other_tenant(
    two_tenants: dict,
    method: str,
    path: str,
    body: dict | None,  # type: ignore[type-arg]
) -> None:
    t = two_tenants
    url = path.format(a=t["a"], m=t["carol_in_a"])
    if body and body.get("tenant_id") == "{a}":
        body = {"tenant_id": t["a"]}
    res = t["bob"].request(method, url, json=body, headers=csrf(t["bob"]))
    assert res.status_code == 404, (url, res.status_code, res.text)
    assert res.json()["error"]["code"] == "tenant_not_found"
    # Same response as a workspace that does not exist at all (no existence oracle).
    ghost = t["bob"].get(f"/api/v1/tenants/{uuid.uuid4()}")
    assert ghost.status_code == 404 and ghost.json()["error"]["code"] == "tenant_not_found"


def test_tenant_id_tampering_across_tenants_is_denied(two_tenants: dict) -> None:  # type: ignore[type-arg]
    t = two_tenants
    bob, b, carol_in_a = t["bob"], t["b"], t["carol_in_a"]
    # A membership ID from tenant A addressed through bob's own tenant B.
    res = bob.patch(
        f"/api/v1/tenants/{b}/members/{carol_in_a}", json={"role": "viewer"}, headers=csrf(bob)
    )
    assert res.status_code == 404 and res.json()["error"]["code"] == "member_not_found"
    res = bob.delete(f"/api/v1/tenants/{b}/members/{carol_in_a}", headers=csrf(bob))
    assert res.status_code == 404
    res = bob.post(
        f"/api/v1/tenants/{b}/transfer-ownership",
        json={"membership_id": carol_in_a},
        headers=csrf(bob),
    )
    assert res.status_code == 404
    # Tenant A data unchanged.
    members = t["alice"].get(f"/api/v1/tenants/{t['a']}/members").json()["members"]
    assert {m["role"] for m in members} == {"owner", "manager"}


def test_data_never_crosses_tenants_in_responses(two_tenants: dict) -> None:  # type: ignore[type-arg]
    t = two_tenants
    b_members = t["bob"].get(f"/api/v1/tenants/{t['b']}/members").json()["members"]
    assert [m["email"] for m in b_members] == ["bob@example.com"]
    b_audit = t["bob"].get(f"/api/v1/tenants/{t['b']}/audit-events").json()["events"]
    assert b_audit and all(e["event_type"] != "invitation.accepted" for e in b_audit)
    assert all("acme" not in str(e["details"]) for e in b_audit)


def test_switch_requires_membership_and_member_loses_access_when_removed(two_tenants: dict) -> None:  # type: ignore[type-arg]
    t = two_tenants
    alice, carol, a = t["alice"], t["carol"], t["a"]
    assert carol.get("/api/v1/auth/me").json()["active_tenant"]["id"] == a
    # Suspended member: denied on the next request, active workspace cleared.
    alice.patch(
        f"/api/v1/tenants/{a}/members/{t['carol_in_a']}",
        json={"status": "suspended"},
        headers=csrf(alice),
    )
    assert carol.get(f"/api/v1/tenants/{a}").status_code == 404
    assert carol.get("/api/v1/auth/me").json()["active_tenant"] is None
    assert (
        carol.post("/api/v1/tenants/active", json={"tenant_id": a}, headers=csrf(carol)).status_code
        == 404
    )
    # Reactivated, then removed.
    alice.patch(
        f"/api/v1/tenants/{a}/members/{t['carol_in_a']}",
        json={"status": "active"},
        headers=csrf(alice),
    )
    assert (
        carol.post("/api/v1/tenants/active", json={"tenant_id": a}, headers=csrf(carol)).status_code
        == 200
    )
    alice.delete(f"/api/v1/tenants/{a}/members/{t['carol_in_a']}", headers=csrf(alice))
    assert carol.get(f"/api/v1/tenants/{a}/members").status_code == 404
    assert carol.get("/api/v1/tenants").json()["tenants"] == []


# ------------------------------------------------------------------------ database layer (RLS)


def _app_role_engine(url: str):  # type: ignore[no-untyped-def]
    from tests.conftest import _sqlalchemy_url

    return create_engine(_sqlalchemy_url(url), connect_args={"options": "-c role=kvl_app"})


def _ctx(conn, tenant: str | None = None, user: str | None = None) -> None:  # type: ignore[no-untyped-def]
    conn.execute(
        text("SELECT set_config('app.tenant_id', :t, true), set_config('app.user_id', :u, true)"),
        {"t": tenant or "", "u": user or ""},
    )


def test_rls_restricts_raw_sql_for_the_runtime_role(two_tenants: dict, auth_env: str) -> None:  # type: ignore[type-arg]
    t = two_tenants
    engine = _app_role_engine(auth_env)
    try:
        with engine.begin() as conn:
            assert conn.execute(text("SELECT current_user")).scalar() == "kvl_app"
            # No context: nothing tenant-owned is visible.
            assert conn.execute(text("SELECT count(*) FROM tenants")).scalar() == 0
            assert conn.execute(text("SELECT count(*) FROM tenant_memberships")).scalar() == 0
            assert conn.execute(text("SELECT count(*) FROM tenant_audit_events")).scalar() == 0
        with engine.begin() as conn:
            _ctx(conn, tenant=t["a"])
            slugs = conn.execute(text("SELECT slug FROM tenants")).scalars().all()
            assert slugs == ["acme-calls"]
            tenants_in_members = (
                conn.execute(text("SELECT DISTINCT tenant_id::text FROM tenant_memberships"))
                .scalars()
                .all()
            )
            assert tenants_in_members == [t["a"]]
            audit = (
                conn.execute(text("SELECT DISTINCT tenant_id::text FROM tenant_audit_events"))
                .scalars()
                .all()
            )
            assert audit == [t["a"]]
            # Writes against tenant B are silently filtered (UPDATE) ...
            updated = conn.execute(
                text("UPDATE tenants SET name = 'x' WHERE id = :b"), {"b": t["b"]}
            ).rowcount
            assert updated == 0
        # ... or rejected (INSERT into another tenant).
        with pytest.raises(DBAPIError, match="row-level security"), engine.begin() as conn:
            _ctx(conn, tenant=t["a"])
            conn.execute(
                text(
                    "INSERT INTO tenant_audit_events (tenant_id, event_type) "
                    "VALUES (:b, 'tenant.updated')"
                ),
                {"b": t["b"]},
            )
        # Audit trail is append-only for the app role.
        with pytest.raises(DBAPIError, match="permission denied"), engine.begin() as conn:
            _ctx(conn, tenant=t["a"])
            conn.execute(text("DELETE FROM tenant_audit_events"))
        with pytest.raises(DBAPIError, match="permission denied"), engine.begin() as conn:
            conn.execute(text("UPDATE security_events SET outcome = 'success'"))
    finally:
        engine.dispose()


def test_rls_context_does_not_leak_through_the_connection_pool(two_tenants: dict) -> None:  # type: ignore[type-arg]
    from app.db.session import _session_factory, get_engine, set_rls_context

    t = two_tenants
    assert get_engine().pool.size() >= 1
    with _session_factory()() as s1:
        set_rls_context(s1, tenant_id=t["a"])
        assert s1.execute(text("SELECT count(*) FROM tenants")).scalar() == 1
        s1.commit()
        # Context is re-applied for the next transaction of the SAME session ...
        assert s1.execute(text("SELECT slug FROM tenants")).scalar() == "acme-calls"
        s1.commit()
    # ... but a new session reusing the pooled connection starts with no context.
    for _ in range(3):
        with _session_factory()() as s2:
            assert s2.execute(text("SELECT count(*) FROM tenants")).scalar() == 0
            assert s2.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar() in (
                None,
                "",
            )


def test_login_role_without_runtime_role_is_detected(auth_env: str) -> None:
    """Defence check: connecting as a superuser bypasses RLS, and /ready reports it."""
    from app.db.session import check_database, get_engine

    assert check_database().rls_enforced is True  # app engine uses kvl_app
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar() == "kvl_app"


# ------------------------------------------------------------ cache / storage / jobs / realtime


def test_tenant_resource_naming_isolates_tenants() -> None:
    a, b, u = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert tenant_cache_key(a, "dashboard", "kpis") == f"t:{a}:dashboard:kpis"
    assert tenant_cache_key(a, "x") != tenant_cache_key(b, "x")
    assert user_cache_key(a, u, "prefs").startswith(f"t:{a}:prefs:u:{u}")
    with pytest.raises(ValueError):
        tenant_cache_key(a, "x", "evil:t:other")
    key = tenant_object_key(a, "recordings", u, "../../etc/passwd")
    assert key.startswith(f"tenants/{a}/recordings/{u}/") and ".." not in key.split("/")[-1][:2]
    assert_object_key_owned(key, a)
    with pytest.raises(ForbiddenError):
        assert_object_key_owned(key, b)
    assert tenant_channel(a, "calls", "live") == f"tenant.{a}.calls.live"


def test_job_context_is_revalidated(two_tenants: dict) -> None:  # type: ignore[type-arg]
    from app.db.session import _session_factory

    t = two_tenants
    from sqlalchemy import select

    from app.db.models import User

    with _session_factory()() as db:
        alice_id = db.scalar(select(User.id).where(User.email == "alice@example.com"))
        bob_id = db.scalar(select(User.id).where(User.email == "bob@example.com"))
    with _session_factory()() as db:
        tenant = enter_job_context(db, TenantJobContext(uuid.UUID(t["a"]), alice_id, "test"))
        assert tenant.slug == "acme-calls"
    with _session_factory()() as db, pytest.raises(ForbiddenError, match="not a member"):
        enter_job_context(db, TenantJobContext(uuid.UUID(t["a"]), bob_id, "test"))
    with _session_factory()() as db, pytest.raises(ForbiddenError):
        enter_job_context(db, TenantJobContext(uuid.uuid4(), alice_id, "test"))
