"""Platform operator controls are separate from tenant roles (spec §13, §17.4)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SecurityEvent, User
from app.services import authorization
from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

pytestmark = pytest.mark.db


def test_platform_suspension_blocks_members_and_is_audited(
    auth_env: str, db_session: Session
) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.140", 1)) as op,
        TestClient(app, client=("203.0.113.141", 1)) as owner,
        TestClient(app, client=("203.0.113.142", 1)) as member,
    ):
        signed_in(op, "operator@example.com")
        signed_in(owner, "biz@example.com")
        signed_in(member, "staff@example.com")
        t = workspace_id(owner, "Suspend Me", "suspend-me")
        invite_and_accept(owner, member, t, "staff@example.com", "agent")
        user = db_session.scalar(select(User).where(User.email == "operator@example.com"))
        assert user is not None
        authorization.assign_role(
            db_session,
            target_user_id=user.id,
            role_name="platform_admin",
            actor_id=None,
            actor_perms=None,
            client=None,
        )

        # Tenant users have no platform access.
        assert owner.get("/api/v1/platform/tenants").status_code == 403
        listed = op.get("/api/v1/platform/tenants").json()["tenants"]
        assert [(x["slug"], x["member_count"]) for x in listed] == [("suspend-me", 2)]
        # Metadata only: the operator is not a member and cannot read workspace data.
        assert op.get(f"/api/v1/tenants/{t}/members").status_code == 404

        url = f"/api/v1/platform/tenants/{t}/suspend"
        assert op.post(url, json={"reason": "Chargeback investigation"}).status_code == 403  # CSRF
        assert (
            op.post(url, json={"reason": "no"}, headers=csrf(op)).status_code == 422
        )  # reason required
        res = op.post(url, json={"reason": "Chargeback investigation"}, headers=csrf(op))
        assert res.status_code == 200 and res.json()["status"] == "suspended"

        blocked = member.get(f"/api/v1/tenants/{t}")
        assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "tenant_suspended"
        me = owner.get("/api/v1/auth/me").json()["active_tenant"]
        assert me["status"] == "suspended" and me["permissions"] == []
        assert (
            owner.patch(f"/api/v1/tenants/{t}", json={"name": "x"}, headers=csrf(owner)).status_code
            == 403
        )

        assert (
            op.post(
                f"/api/v1/platform/tenants/{t}/reactivate",
                json={"reason": "Resolved with customer"},
                headers=csrf(op),
            ).status_code
            == 200
        )
        assert member.get(f"/api/v1/tenants/{t}").status_code == 200
        audit = owner.get(f"/api/v1/tenants/{t}/audit-events").json()["events"]
        assert {"tenant.suspended", "tenant.reactivated"} <= {e["event_type"] for e in audit}
    events = db_session.scalars(
        select(SecurityEvent)
        .where(SecurityEvent.event_type == "tenant_status_changed")
        .order_by(SecurityEvent.created_at)
    ).all()
    assert [e.details["status"] for e in events] == ["suspended", "active"]
    assert all(e.details["reason"] for e in events)
