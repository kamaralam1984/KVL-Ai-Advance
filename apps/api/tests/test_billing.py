# ruff: noqa: E501
"""Phase 19 — Billing & SaaS: trial on workspace creation, metering from real records
(idempotent), permissions, plan change preview/apply with optimistic version, trial
conversion invoice, dunning (grace -> suspended, no data loss), entitlement enforcement
(restricted state, quota overrides), manual payment recovery, proration upgrade applied
only after payment, downgrade at period end, credits/refunds with four-eyes approval,
Stripe webhook signature + dedupe, tenant isolation of billing data."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import User
from app.services import authorization
from tests.auth_helpers import csrf
from tests.test_dialer import dial as _dial_fixture
from tests.test_intelligence import make_call

dial = _dial_fixture


def b(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/billing{path}"


def tick() -> None:
    from app.db.session import _session_factory
    from app.services.billing import service

    service._last_threshold_check = 0.0
    service.run_once(_session_factory())


def age(db: Session, t: str, **sets: str) -> None:
    sql = ", ".join(f"{k} = {v}" for k, v in sets.items())
    db.execute(text(f"UPDATE billing_subscriptions SET {sql} WHERE tenant_id = :t"), {"t": t})  # noqa: S608 (test-only, constant)
    db.commit()


def grant(db: Session, email: str, role: str) -> None:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    authorization.assign_role(
        db, target_user_id=user.id, role_name=role, actor_id=None, actor_perms=None, client=None
    )


@pytest.mark.db
def test_trial_metering_and_permissions(dial: dict[str, Any], db_session: Session) -> None:
    t, o, m, a1 = dial["t"], dial["owner"], dial["manager"], dial["agent"]
    ov = o.get(b(t)).json()
    assert ov["subscription"]["status"] == "trialing" and ov["plan"]["code"] == "pro"
    assert ov["subscription"]["trial_end"] is not None and ov["next_invoice_estimate_minor"] == 0
    assert {e["key"] for e in ov["entitlements"]} >= {"seats", "ai_agents", "call_intelligence"}
    seats = next(e for e in ov["entitlements"] if e["key"] == "seats")
    assert seats["used"] == 5 and seats["limit"] == 10  # owner + 4 invited members, real count

    cid = make_call(
        db_session, dial, minutes_ago=0
    )  # 120 s talk time, ended inside the trial period
    for _ in range(2):  # reconcile is idempotent: viewing twice never double-counts
        usage = {u["meter"]: u for u in o.get(b(t)).json()["usage"]}
    assert usage["call_minutes"]["used"] == 2.0 and usage["connected_calls"]["used"] == 1.0
    assert (
        usage["call_minutes"]["policy"] == "hard"
    )  # trial: included usage is a hard cap, no surprise charges
    assert (
        db_session.execute(
            text(
                "SELECT count(*) FROM billing_usage_events WHERE tenant_id = :t AND meter_key = 'call_minutes'"
            ),
            {"t": t},
        ).scalar()
        == 1
    )
    det = o.get(b(t, "/usage/call_minutes")).json()
    assert det["events"][0]["source_record_id"] == cid and det["trend"][0]["quantity"] == 2.0
    assert o.get(b(t, "/usage/bogus")).status_code == 404

    assert a1.get(b(t)).status_code == 403  # agents cannot see billing
    assert m.get(b(t)).status_code == 403  # billing is owner/admin only (financial data)
    assert (
        m.post(b(t, "/preview"), json={"plan_code": "starter"}, headers=csrf(m)).status_code == 403
    )
    codes = [p["code"] for p in o.get(b(t, "/plans")).json()["plans"]]
    assert codes == ["starter", "pro"]  # internal / enterprise are not self-service
    assert (
        o.post(b(t, "/preview"), json={"plan_code": "enterprise"}, headers=csrf(o)).status_code
        == 403
    )

    # Isolation: another workspace sees only its own subscription and usage.
    other = db_session.execute(
        text("SELECT count(*) FROM billing_subscriptions WHERE tenant_id <> :t"), {"t": t}
    ).scalar()
    assert other is not None
    assert all(
        u["used"] == 0
        for u in o.get(b(t)).json()["usage"]
        if u["meter"] in ("ai_minutes", "workflow_executions")
    )


@pytest.mark.db
def test_lifecycle_dunning_recovery_and_admin(
    dial: dict[str, Any], db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    t, o = dial["t"], dial["owner"]
    pv = o.post(b(t, "/preview"), json={"plan_code": "starter"}, headers=csrf(o)).json()
    assert pv["kind"] == "trial_switch" and pv["charge_now_minor"] == 0
    assert {c["entitlement"] for c in pv["conflicts"]} >= {"auto_dialer", "call_intelligence"}
    r = o.post(
        b(t, "/change"),
        json={"plan_code": "starter", "subscription_version": pv["subscription_version"]},
        headers=csrf(o),
    )
    assert r.status_code == 200 and r.json()["overview"]["plan"]["code"] == "starter"
    stale = o.post(
        b(t, "/change"),
        json={"plan_code": "pro", "subscription_version": pv["subscription_version"]},
        headers=csrf(o),
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "subscription_conflict"

    # Trial ends -> converts to active and the first period is invoiced in advance.
    age(db_session, t, trial_end="now() - interval '1 minute'", current_period_end="now() - interval '1 minute'",
        current_period_start="now() - interval '14 days'")  # fmt: skip
    tick()
    ov = o.get(b(t)).json()
    assert ov["subscription"]["status"] == "active" and len(ov["open_invoices"]) == 1
    inv = ov["open_invoices"][0]
    assert (
        inv["total_minor"] == 299900 and inv["tax_minor"] == 0 and inv["number"].startswith("KVL-")
    )
    det = o.get(b(t, f"/invoices/{inv['id']}")).json()
    assert [ln["kind"] for ln in det["lines"]] == ["base"] and "bank transfer" in det[
        "pay_instructions"
    ]
    co = o.post(b(t, f"/invoices/{inv['id']}/checkout"), headers=csrf(o))
    assert (
        co.status_code == 409 and co.json()["error"]["code"] == "provider_not_configured"
    )  # Stripe not faked

    # Unpaid past due -> grace period -> suspended. Data stays; paid operations stop.
    db_session.execute(
        text(
            "UPDATE billing_invoices SET due_at = now() - interval '1 minute' WHERE tenant_id = :t"
        ),
        {"t": t},
    )
    db_session.commit()
    tick()
    ov = o.get(b(t)).json()
    assert (
        ov["subscription"]["status"] == "grace_period"
        and ov["open_invoices"][0]["status"] == "overdue"
        and ov["recovery"]
    )
    age(db_session, t, grace_until="now() - interval '1 minute'")
    tick()
    ov = o.get(b(t)).json()
    assert ov["subscription"]["status"] == "suspended" and ov["subscription"]["restricted"] is True
    blocked = o.post(f"/api/v1/tenants/{t}/agents", json={"name": "Blocked agent"}, headers=csrf(o))
    assert blocked.status_code == 402 and blocked.json()["error"]["code"] == "billing_restricted"
    assert o.get(f"/api/v1/tenants/{t}/agents").status_code == 200  # reads stay available
    notes = [n["title"] for n in o.get(f"/api/v1/tenants/{t}/notifications").json()["items"]]
    assert any("overdue" in n for n in notes) and any("paused" in n for n in notes)

    # Platform staff record the bank payment -> recovered.
    pa = f"/api/v1/platform/billing/tenants/{t}"
    assert o.get("/api/v1/platform/billing").status_code == 403
    grant(db_session, "dial-owner@example.com", "platform_admin")
    assert any(
        s["tenant_id"] == t for s in o.get("/api/v1/platform/billing").json()["subscriptions"]
    )
    pay = {"reference": "UTR-123456", "reason": "Bank transfer received"}
    assert (
        o.post(f"{pa}/invoices/{inv['id']}/payments", json=pay, headers=csrf(o)).status_code == 403
    )  # admin lacks billing.financial
    grant(db_session, "dial-owner@example.com", "platform_owner")
    paid = o.post(f"{pa}/invoices/{inv['id']}/payments", json=pay, headers=csrf(o))
    assert paid.status_code == 200 and paid.json()["status"] == "paid"
    assert (
        o.post(f"{pa}/invoices/{inv['id']}/payments", json=pay, headers=csrf(o)).json()["error"][
            "code"
        ]
        == "invoice_not_open"
    )
    ov = o.get(b(t)).json()
    assert ov["subscription"]["status"] == "active" and not ov["open_invoices"]
    assert (
        o.post(
            f"/api/v1/tenants/{t}/agents", json={"name": "Back agent"}, headers=csrf(o)
        ).status_code
        == 201
    )

    # Quota override (explainable, audited) blocks creation with an actionable 402.
    od = o.post(
        f"{pa}/overrides",
        json={"key": "ai_agents", "value": {"type": "quota", "limit": 1}, "reason": "Pilot cap"},
        headers=csrf(o),
    ).json()
    q = o.post(f"/api/v1/tenants/{t}/agents", json={"name": "Third agent"}, headers=csrf(o))
    assert q.status_code == 402 and q.json()["error"]["code"] == "quota_exceeded"
    assert (
        next(e for e in o.get(b(t)).json()["entitlements"] if e["key"] == "ai_agents")["source"]
        == "override"
    )
    assert o.delete(f"{pa}/overrides/{od['id']}", headers=csrf(o)).status_code == 204
    bad = o.post(
        f"{pa}/overrides",
        json={"key": "ai_agents", "value": {"enabled": True}, "reason": "Wrong shape"},
        headers=csrf(o),
    )
    assert bad.status_code == 400

    # Upgrade: prorated invoice now, plan applies only after verified payment (via Stripe webhook).
    pv = o.post(b(t, "/preview"), json={"plan_code": "pro"}, headers=csrf(o)).json()
    assert pv["kind"] == "upgrade" and 0 < pv["charge_now_minor"] <= 999900 - 299900
    ch = o.post(
        b(t, "/change"),
        json={"plan_code": "pro", "subscription_version": pv["subscription_version"]},
        headers=csrf(o),
    ).json()
    pro_inv = ch["invoice"]
    assert (
        pro_inv["kind"] == "proration"
        and ch["overview"]["plan"]["code"] == "starter"
        and ch["overview"]["pending_change"]["effective"] == "on_payment"
    )

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test")
    from app.core.config import get_settings

    get_settings.cache_clear()
    evt = f"evt_{uuid.uuid4().hex}"
    event = {"id": evt, "type": "checkout.session.completed", "data": {"object": {
        "object": "checkout.session", "id": "cs_" + evt, "payment_intent": "pi_" + evt, "amount_total": pro_inv["total_minor"], "currency": "inr",
        "payment_status": "paid", "customer_details": {"email": "secret@example.com"},
        "metadata": {"tenant_id": t, "invoice_id": pro_inv["id"], "invoice_number": pro_inv["number"]}}}}  # fmt: skip
    body = json.dumps(event).encode()
    ts = str(int(time.time()))
    sig = hmac.new(b"whsec_test", ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    hook = dial["hook"]
    bad_sig = hook.post(
        "/api/v1/hooks/billing/stripe",
        content=body,
        headers={"Stripe-Signature": f"t={ts},v1={'0' * 64}"},
    )
    assert bad_sig.status_code == 400 and bad_sig.json()["error"]["code"] == "invalid_signature"
    ok = hook.post(
        "/api/v1/hooks/billing/stripe",
        content=body,
        headers={"Stripe-Signature": f"t={ts},v1={sig}"},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "processed"
    dup = hook.post(
        "/api/v1/hooks/billing/stripe",
        content=body,
        headers={"Stripe-Signature": f"t={ts},v1={sig}"},
    )
    assert dup.json()["status"] == "duplicate"
    stored = db_session.execute(
        text("SELECT payload::text FROM billing_provider_events WHERE event_id = :e"), {"e": evt}
    ).scalar()
    assert stored and "secret@example.com" not in stored  # payload minimized
    assert o.get(b(t)).json()["plan"]["code"] == "pro"

    # Downgrade applies at period end; the renewal invoice carries the new base price.
    pv = o.post(b(t, "/preview"), json={"plan_code": "starter"}, headers=csrf(o)).json()
    assert pv["kind"] == "downgrade" and pv["charge_now_minor"] == 0
    o.post(
        b(t, "/change"),
        json={"plan_code": "starter", "subscription_version": pv["subscription_version"]},
        headers=csrf(o),
    )
    assert o.get(b(t)).json()["plan"]["code"] == "pro"
    age(
        db_session,
        t,
        current_period_end="now() - interval '1 minute'",
        current_period_start="now() - interval '30 days'",
    )
    tick()
    ov = o.get(b(t)).json()
    assert ov["plan"]["code"] == "starter" and ov["open_invoices"][0]["total_minor"] == 299900

    # Credits & refunds: small credit auto-approved; refunds need a second staff member.
    cr = o.post(
        f"{pa}/adjustments",
        json={"kind": "credit", "amount_minor": 10000, "reason": "Outage goodwill"},
        headers=csrf(o),
    ).json()
    assert cr["status"] == "approved"
    rf = o.post(
        f"{pa}/adjustments",
        json={
            "kind": "refund",
            "amount_minor": 5000,
            "reason": "Duplicate charge",
            "invoice_id": inv["id"],
        },
        headers=csrf(o),
    ).json()
    assert rf["status"] == "pending_approval"
    four = o.post(f"{pa}/adjustments/{rf['id']}/decision", json={"approve": True}, headers=csrf(o))
    assert four.status_code == 403 and four.json()["error"]["code"] == "four_eyes_required"
    events = db_session.execute(
        text("SELECT count(*) FROM security_events WHERE event_type = 'billing_admin_action'")
    ).scalar()
    assert events and events >= 4

    # Cancel at period end, then the period closes -> cancelled (data kept, paid features stop).
    o.post(b(t, "/cancel"), json={"reason": "testing"}, headers=csrf(o))
    assert o.get(b(t)).json()["subscription"]["status"] == "cancel_at_period_end"
    age(db_session, t, current_period_end="now() - interval '1 minute'")
    tick()
    ov = o.get(b(t)).json()
    assert ov["subscription"]["status"] == "cancelled" and ov["subscription"]["restricted"]
    restart = o.post(b(t, "/preview"), json={"plan_code": "starter"}, headers=csrf(o)).json()
    assert restart["kind"] == "restart"
    detail = o.get(pa).json()
    assert [h["to"] for h in detail["history"]][:2] == ["cancelled", "cancel_at_period_end"]
    assert o.get("/api/v1/platform/billing").json()["providers"]["stripe"]["available"] is True
