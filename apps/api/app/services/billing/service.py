# ruff: noqa: E501
"""Billing service (ADR-1901): subscriptions, plan changes, rating, invoices, payments,
dunning, add-ons, overrides, platform admin and the worker step.

Money is integer minor units. Base price and add-ons are billed in advance for the new
period; metered overage is billed in arrears for the period that just closed, after a final
usage reconcile. Finalized invoices never change: corrections are credit/refund adjustments.
"""

from __future__ import annotations

import calendar
import logging
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models import TenantMembership, TenantRole
from app.db.models_agents import AiAgent
from app.db.models_billing import (
    BillingAddon,
    BillingAdjustment,
    BillingCustomer,
    BillingEntitlementOverride,
    BillingInvoice,
    BillingInvoiceLine,
    BillingPayment,
    BillingPlan,
    BillingPlanVersion,
    BillingProviderEvent,
    BillingSubscription,
    BillingSubscriptionAddon,
    BillingSubscriptionEvent,
)
from app.db.models_workflows import UserNotification, Workflow
from app.db.session import set_rls_context
from app.services.billing import entitlements as ent
from app.services.billing import metering, providers
from app.services.security_events import record_event
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.billing")

TRIAL_PLAN = "pro"
INTERNAL_PLAN = "internal"
OPEN = ("open", "overdue")


def now() -> datetime:
    return datetime.now(UTC)


def add_period(dt: datetime, interval: str) -> datetime:
    months = 12 if interval == "year" else 1
    m = dt.month - 1 + months
    y, m = dt.year + m // 12, m % 12 + 1
    return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))


def money(minor: int, currency: str = "INR") -> str:
    sym = {"INR": "₹", "USD": "$", "EUR": "€"}.get(currency, currency + " ")
    return f"{sym}{minor / 100:,.2f}"


# ------------------------------------------------------------------ helpers


def _current_version(db: Session, code: str) -> tuple[BillingPlan, BillingPlanVersion]:
    plan = db.scalar(select(BillingPlan).where(BillingPlan.code == code, BillingPlan.active))
    if plan is None or plan.current_version_id is None:
        raise NotFoundError("Plan not found.", code="plan_not_found")
    ver = db.get(BillingPlanVersion, plan.current_version_id)
    if ver is None:
        raise NotFoundError("Plan version not found.", code="plan_not_found")
    return plan, ver


def _plan_of(db: Session, version_id: uuid.UUID) -> tuple[BillingPlan, BillingPlanVersion]:
    ver = db.get(BillingPlanVersion, version_id)
    if ver is None:
        raise NotFoundError("Plan version not found.", code="plan_not_found")
    plan = db.get(BillingPlan, ver.plan_id)
    if plan is None:
        raise NotFoundError("Plan not found.", code="plan_not_found")
    return plan, ver


def _sub(db: Session, tenant_id: uuid.UUID, *, lock: bool = False) -> BillingSubscription:
    sub = ent.subscription(db, tenant_id, lock=lock)
    if sub is None:
        raise NotFoundError("This workspace has no subscription.", code="subscription_not_found")
    return sub


def _transition(
    db: Session,
    sub: BillingSubscription,
    to: str,
    source: str,
    actor: uuid.UUID | None,
    details: dict[str, Any] | None = None,
) -> None:
    if sub.status == to and not details:
        return
    db.add(BillingSubscriptionEvent(tenant_id=sub.tenant_id, subscription_id=sub.id, from_status=sub.status, to_status=to, source=source,
                                    actor_user_id=actor, details=details or {}))  # fmt: skip
    if sub.status != to:
        record_tenant_event(db, sub.tenant_id, "billing.subscription_state_changed", actor_user_id=actor, resource_type="billing_subscription",
                            resource_id=sub.id, details={"from": sub.status, "to": to, "source": source})  # fmt: skip
    sub.status = to
    sub.version += 1


def _billing_admins(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(
        select(TenantMembership.user_id).join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(TenantMembership.tenant_id == tenant_id, TenantMembership.status == "active", TenantRole.key.in_(("owner", "admin")))
    ))  # fmt: skip


def _notify(db: Session, tenant_id: uuid.UUID, title: str, body: str) -> None:
    for uid in _billing_admins(db, tenant_id):
        db.add(
            UserNotification(
                tenant_id=tenant_id,
                user_id=uid,
                title=title[:200],
                body=body[:1000],
                link="/billing",
                source="billing",
            )
        )


def _customer(db: Session, tenant_id: uuid.UUID) -> BillingCustomer:
    c = db.get(BillingCustomer, tenant_id)
    if c is None:
        c = BillingCustomer(tenant_id=tenant_id, provider="manual", address={})
        db.add(c)
        db.flush()
    return c


# ------------------------------------------------------------------ trial (workspace creation)


def start_trial(db: Session, tenant_id: uuid.UUID, actor: uuid.UUID | None) -> BillingSubscription:
    """New workspaces start a trial of the Pro plan. Included usage is a hard cap during the trial
    (no surprise charges) and nothing is deleted when it ends."""
    _, ver = _current_version(db, TRIAL_PLAN)
    t0 = now()
    end = t0 + timedelta(days=max(ver.trial_days, 1))
    sub = BillingSubscription(tenant_id=tenant_id, plan_version_id=ver.id, status="trialing", current_period_start=t0, current_period_end=end,
                              trial_end=end, provider="manual", notices={})  # fmt: skip
    db.add(sub)
    _customer(db, tenant_id)
    db.flush()
    db.add(BillingSubscriptionEvent(tenant_id=tenant_id, subscription_id=sub.id, from_status=None, to_status="trialing", source="user",
                                    actor_user_id=actor, details={"plan": TRIAL_PLAN, "trial_days": ver.trial_days}))  # fmt: skip
    return sub


# ------------------------------------------------------------------ views


def _version_out(plan: BillingPlan, ver: BillingPlanVersion) -> dict[str, Any]:
    return {"plan_id": str(plan.id), "code": plan.code, "name": plan.name, "description": plan.description, "public": plan.public,
            "version_id": str(ver.id), "version": ver.version, "currency": ver.currency, "interval": ver.interval,
            "base_price_minor": ver.base_price_minor, "price_label": money(ver.base_price_minor, ver.currency), "trial_days": ver.trial_days,
            "entitlements": ver.entitlements, "meters": ver.meters}  # fmt: skip


def quota_usage(db: Session, tenant_id: uuid.UUID) -> dict[str, int]:
    seats = (
        db.scalar(
            select(func.count())
            .select_from(TenantMembership)
            .where(TenantMembership.tenant_id == tenant_id, TenantMembership.status == "active")
        )
        or 0
    )
    pending = (
        db.scalar(
            text(
                "SELECT count(*) FROM tenant_invitations WHERE tenant_id = :t AND status = 'pending' AND expires_at > now()"
            ),
            {"t": tenant_id},
        )
        or 0
    )
    agents = (
        db.scalar(
            select(func.count())
            .select_from(AiAgent)
            .where(AiAgent.tenant_id == tenant_id, AiAgent.status != "archived")
        )
        or 0
    )
    wfs = (
        db.scalar(
            select(func.count())
            .select_from(Workflow)
            .where(Workflow.tenant_id == tenant_id, Workflow.status == "published")
        )
        or 0
    )
    return {
        "seats": int(seats) + int(pending),
        "ai_agents": int(agents),
        "workflows_published": int(wfs),
    }


def _usage_rows(
    db: Session, sub: BillingSubscription, meters: dict[str, Any], end: datetime | None = None
) -> list[dict[str, Any]]:
    start, stop = sub.current_period_start, end or now()
    metering.reconcile(db, sub.tenant_id, start, stop)
    totals = metering.ledger_totals(db, sub.tenant_id, start, stop)
    rows = []
    for key, meta in metering.METERS.items():
        m = meters.get(key)
        used = totals.get(key, 0.0)
        included = float(m.get("included") or 0) if m else None
        policy = m.get("policy") if m else "not_billed"
        over = max(0.0, used - (included or 0.0)) if m and policy == "overage" else 0.0
        price = int(m.get("unit_price_minor") or 0) if m else 0
        rows.append({"meter": key, "label": meta["label"], "unit": meta["unit"], "definition": meta["definition"], "used": used,
                     "included": included, "remaining": max(0.0, included - used) if included is not None else None,
                     "policy": policy, "unit_price_minor": price, "overage": over, "overage_minor": math.ceil(over * price),
                     "percent": round(100 * used / included, 1) if included else None})  # fmt: skip
    return rows


def overview(ctx: TenantContext) -> dict[str, Any]:
    db = ctx.db
    e = ent.effective(db, ctx.tenant_id)
    sub: BillingSubscription | None = e["subscription"]
    if sub is None:
        return {"subscription": None, "providers": providers.status()}
    plan, ver = e["plan"], e["version"]
    usage = _usage_rows(db, sub, e["meters"])
    q = quota_usage(db, ctx.tenant_id)
    ents = [{"key": k, "label": meta["label"], "type": meta["type"], "source": e["sources"].get(k, "plan"),
             "enabled": (e["entitlements"].get(k) or {}).get("enabled") if meta["type"] == "feature" else None,
             "limit": (e["entitlements"].get(k) or {}).get("limit") if meta["type"] == "quota" else None,
             "used": q.get(k) if meta["type"] == "quota" else None} for k, meta in ent.ENTITLEMENTS.items()]  # fmt: skip
    pending = None
    if sub.pending_plan_version_id:
        pp, pv = _plan_of(db, sub.pending_plan_version_id)
        pending = {**_version_out(pp, pv), "effective": sub.pending_effective,
                   "effective_at": sub.current_period_end.isoformat() if sub.pending_effective == "period_end" else None}  # fmt: skip
    open_invoices = list(db.scalars(select(BillingInvoice).where(BillingInvoice.tenant_id == ctx.tenant_id, BillingInvoice.status.in_(OPEN))
                                    .order_by(BillingInvoice.due_at)))  # fmt: skip
    addons: list[dict[str, Any]] = [{"code": a.code, "name": a.name, "quantity": sa.quantity, "price_minor": a.price_minor, "grants": a.grants}
              for sa, a in db.execute(select(BillingSubscriptionAddon, BillingAddon).join(BillingAddon, BillingAddon.id == BillingSubscriptionAddon.addon_id)
                                      .where(BillingSubscriptionAddon.tenant_id == ctx.tenant_id, BillingSubscriptionAddon.active)).all()]  # fmt: skip
    overage_minor = sum(r["overage_minor"] for r in usage)
    recovery = None
    if sub.status in ("past_due", "grace_period", "suspended"):
        recovery = ("Pay the open invoice" + (" by card" if providers.stripe_available() else " by bank transfer/UPI quoting the invoice number")
                    + ". Paid features are restored as soon as the payment is confirmed. No data is deleted.")  # fmt: skip
    c = _customer(db, ctx.tenant_id)
    return {
        "subscription": {"id": str(sub.id), "status": sub.status, "restricted": e["restricted"], "reason": e["reason"],
                         "period_start": sub.current_period_start.isoformat(), "period_end": sub.current_period_end.isoformat(),
                         "trial_end": sub.trial_end.isoformat() if sub.trial_end and sub.status == "trialing" else None,
                         "grace_until": sub.grace_until.isoformat() if sub.grace_until else None, "cancel_at_period_end": sub.cancel_at_period_end,
                         "provider": sub.provider, "version": sub.version},
        "plan": _version_out(plan, ver), "pending_change": pending, "entitlements": ents, "usage": usage,
        "usage_as_of": now().isoformat(), "projected_overage_minor": overage_minor,
        "next_invoice_estimate_minor": (ver.base_price_minor + sum(int(a["price_minor"]) * int(a["quantity"]) for a in addons) + overage_minor)
                                       if sub.status not in ("trialing", "cancelled", "expired") and not sub.cancel_at_period_end else overage_minor,
        "addons": addons, "open_invoices": [_invoice_out(i) for i in open_invoices], "recovery": recovery,
        "profile": _profile_out(c), "providers": providers.status(),
        "policy": {"tax_percent": get_settings().billing_tax_percent, "tax_label": get_settings().billing_tax_label,
                   "invoice_due_days": get_settings().billing_invoice_due_days, "grace_days": get_settings().billing_grace_days,
                   "cancellation": "Cancelling stops renewal at the end of the paid period. Your data stays; paid features stop until you choose a plan again."},
    }  # fmt: skip


def plans(ctx: TenantContext) -> dict[str, Any]:
    db = ctx.db
    sub = ent.subscription(db, ctx.tenant_id)
    rows = db.scalars(
        select(BillingPlan)
        .where(BillingPlan.active, BillingPlan.public)
        .order_by(BillingPlan.position)
    )
    out = []
    for p in rows:
        if p.current_version_id:
            v = db.get(BillingPlanVersion, p.current_version_id)
            if v is not None:
                out.append(
                    {**_version_out(p, v), "current": bool(sub and sub.plan_version_id == v.id)}
                )
    addons = [{"code": a.code, "name": a.name, "price_minor": a.price_minor, "currency": a.currency, "grants": a.grants}
              for a in db.scalars(select(BillingAddon).where(BillingAddon.active).order_by(BillingAddon.code))]  # fmt: skip
    return {"plans": out, "addons": addons, "entitlement_labels": {k: v["label"] for k, v in ent.ENTITLEMENTS.items()},
            "meter_labels": {k: v["label"] for k, v in metering.METERS.items()}}  # fmt: skip


def usage_detail(ctx: TenantContext, meter: str) -> dict[str, Any]:
    if meter not in metering.METERS:
        raise NotFoundError("Unknown meter.", code="meter_not_found")
    sub = _sub(ctx.db, ctx.tenant_id)
    metering.reconcile(ctx.db, ctx.tenant_id, sub.current_period_start, now(), [meter])
    return {"meter": meter, **metering.METERS[meter], "period_start": sub.current_period_start.isoformat(),
            "trend": metering.daily_trend(ctx.db, ctx.tenant_id, meter, sub.current_period_start, now()),
            "events": metering.recent_events(ctx.db, ctx.tenant_id, meter, sub.current_period_start, now())}  # fmt: skip


# ------------------------------------------------------------------ plan changes


def _proration(
    sub: BillingSubscription, old: BillingPlanVersion, new: BillingPlanVersion, at: datetime
) -> int:
    total = (sub.current_period_end - sub.current_period_start).total_seconds()
    left = max(0.0, (sub.current_period_end - at).total_seconds())
    if total <= 0:
        return 0
    return max(0, math.ceil((new.base_price_minor - old.base_price_minor) * left / total))


def _conflicts(db: Session, tenant_id: uuid.UUID, ver: BillingPlanVersion) -> list[dict[str, Any]]:
    q = quota_usage(db, tenant_id)
    out = []
    for key, used in q.items():
        lim = (ver.entitlements.get(key) or {}).get("limit")
        if lim is not None and used > lim:
            out.append({"entitlement": key, "label": ent.ENTITLEMENTS[key]["label"], "used": used, "limit": lim,
                        "effect": "Nothing is removed; you cannot add more until usage is within the limit."})  # fmt: skip
    for key, meta in ent.ENTITLEMENTS.items():
        if meta["type"] == "feature" and not (ver.entitlements.get(key) or {}).get("enabled"):
            out.append(
                {
                    "entitlement": key,
                    "label": meta["label"],
                    "effect": "Not included: this feature stops for new work.",
                }
            )
    return out


def preview_change(ctx: TenantContext, plan_code: str) -> dict[str, Any]:
    db = ctx.db
    sub = _sub(db, ctx.tenant_id)
    cur_plan, cur = _plan_of(db, sub.plan_version_id)
    new_plan, new = _current_version(db, plan_code)
    if not new_plan.public and plan_code != cur_plan.code:
        raise ForbiddenError(
            "This plan is arranged by the KVL team. Contact support.", code="plan_not_self_service"
        )
    if new.id == cur.id and sub.status not in ent.RESTRICTED:
        raise ConflictError("This is already your plan.", code="plan_unchanged")
    t = now()
    if sub.status == "trialing":
        kind, effective_at, charge = "trial_switch", t, 0
        note = (
            "Switches the plan for the rest of the trial. Nothing is charged until the trial ends."
        )
    elif sub.status in ent.RESTRICTED:
        kind, effective_at, charge = "restart", t, new.base_price_minor
        note = "Starts a new billing period now. The first period is invoiced immediately."
    elif new.base_price_minor > cur.base_price_minor:
        kind, effective_at, charge = "upgrade", t, _proration(sub, cur, new, t)
        note = ("A prorated invoice for the rest of this period is issued now; the upgrade applies once it is paid."
                if charge else "Applies immediately.")  # fmt: skip
    else:
        kind, effective_at, charge = "downgrade", sub.current_period_end, 0
        note = (
            "Applies at the end of the current period. Nothing is refunded for the current period."
        )
    return {"kind": kind, "current": _version_out(cur_plan, cur), "proposed": _version_out(new_plan, new), "charge_now_minor": charge,
            "charge_now_label": money(charge, new.currency), "effective_at": effective_at.isoformat(), "note": note,
            "conflicts": _conflicts(db, ctx.tenant_id, new), "overage_terms": new.meters, "subscription_version": sub.version}  # fmt: skip


def change_plan(ctx: TenantContext, plan_code: str, *, expected_version: int) -> dict[str, Any]:
    db = ctx.db
    sub = _sub(db, ctx.tenant_id, lock=True)
    if sub.version != expected_version:
        raise ConflictError(
            "The subscription changed since you previewed it. Review the change again.",
            code="subscription_conflict",
        )
    pv = preview_change(ctx, plan_code)
    _, new = _current_version(db, plan_code)
    kind, t = pv["kind"], now()
    invoice = None
    if kind == "trial_switch":
        sub.plan_version_id = new.id
        sub.pending_plan_version_id = sub.pending_effective = None
        _transition(db, sub, "trialing", "user", ctx.user_id, {"plan": plan_code, "kind": kind})
    elif kind == "restart":
        sub.plan_version_id = new.id
        sub.pending_plan_version_id = sub.pending_effective = None
        sub.current_period_start, sub.current_period_end = t, add_period(t, new.interval)
        sub.cancel_at_period_end, sub.cancelled_at, sub.grace_until = False, None, None
        _transition(db, sub, "active", "user", ctx.user_id, {"plan": plan_code, "kind": kind})
        invoice = _issue_invoice(db, sub, "period", sub.current_period_start, sub.current_period_end,
                                 _base_lines(db, sub, new, sub.current_period_start, sub.current_period_end), f"restart:{sub.id}:{t.isoformat()}")  # fmt: skip
    elif kind == "upgrade" and pv["charge_now_minor"] > 0:
        sub.pending_plan_version_id, sub.pending_effective = new.id, "on_payment"
        sub.version += 1
        line = {"kind": "proration", "description": f"Upgrade to {pv['proposed']['name']} — prorated to {sub.current_period_end:%d %b %Y}",
                "quantity": 1, "unit": "period", "unit_price_minor": pv["charge_now_minor"], "amount_minor": pv["charge_now_minor"]}  # fmt: skip
        invoice = _issue_invoice(
            db,
            sub,
            "proration",
            t,
            sub.current_period_end,
            [line],
            f"upgrade:{sub.id}:{new.id}:{sub.version}",
        )
    elif kind == "upgrade":
        sub.plan_version_id = new.id
        sub.pending_plan_version_id = sub.pending_effective = None
        sub.version += 1
    else:  # downgrade
        sub.pending_plan_version_id, sub.pending_effective = new.id, "period_end"
        sub.version += 1
    event = (
        "billing.plan_changed"
        if kind in ("trial_switch", "restart") or (kind == "upgrade" and invoice is None)
        else "billing.plan_change_requested"
    )
    record_tenant_event(db, ctx.tenant_id, event, actor_user_id=ctx.user_id, resource_type="billing_subscription", resource_id=sub.id,
                        details={"plan": plan_code, "kind": kind, "charge_minor": pv["charge_now_minor"]})  # fmt: skip
    db.commit()
    return {
        "kind": kind,
        "invoice": _invoice_out(invoice) if invoice else None,
        "overview": overview(ctx),
    }


def cancel_pending_change(ctx: TenantContext) -> dict[str, Any]:
    db = ctx.db
    sub = _sub(db, ctx.tenant_id, lock=True)
    if not sub.pending_plan_version_id:
        raise ConflictError("There is no pending plan change.", code="no_pending_change")
    if sub.pending_effective == "on_payment":
        for inv in db.scalars(select(BillingInvoice).where(BillingInvoice.tenant_id == sub.tenant_id, BillingInvoice.kind == "proration",
                                                           BillingInvoice.status.in_(OPEN))):  # fmt: skip
            inv.status = "void"
    sub.pending_plan_version_id = sub.pending_effective = None
    sub.version += 1
    record_tenant_event(
        db,
        ctx.tenant_id,
        "billing.plan_change_cancelled",
        actor_user_id=ctx.user_id,
        resource_type="billing_subscription",
        resource_id=sub.id,
    )
    db.commit()
    return overview(ctx)


def cancel(ctx: TenantContext, *, reason: str | None) -> dict[str, Any]:
    db = ctx.db
    sub = _sub(db, ctx.tenant_id, lock=True)
    if sub.status in ("cancelled", "expired"):
        raise ConflictError("The subscription has already ended.", code="subscription_ended")
    if sub.status == "trialing":
        sub.cancel_at_period_end = True
        sub.version += 1
    else:
        sub.cancel_at_period_end = True
        _transition(
            db, sub, "cancel_at_period_end", "user", ctx.user_id, {"reason": (reason or "")[:200]}
        )
    record_tenant_event(db, ctx.tenant_id, "billing.cancel_scheduled", actor_user_id=ctx.user_id, resource_type="billing_subscription", resource_id=sub.id,
                        details={"ends_at": sub.current_period_end.isoformat()})  # fmt: skip
    db.commit()
    return overview(ctx)


def resume(ctx: TenantContext) -> dict[str, Any]:
    db = ctx.db
    sub = _sub(db, ctx.tenant_id, lock=True)
    if not sub.cancel_at_period_end:
        raise ConflictError("Nothing to resume.", code="not_cancelling")
    sub.cancel_at_period_end = False
    if sub.status == "cancel_at_period_end":
        _transition(db, sub, "active", "user", ctx.user_id)
    else:
        sub.version += 1
    record_tenant_event(
        db,
        ctx.tenant_id,
        "billing.cancel_reverted",
        actor_user_id=ctx.user_id,
        resource_type="billing_subscription",
        resource_id=sub.id,
    )
    db.commit()
    return overview(ctx)


def set_addon(ctx: TenantContext, code: str, quantity: int) -> dict[str, Any]:
    """Add-ons expand entitlements immediately; they are billed from the next period start."""
    db = ctx.db
    sub = _sub(db, ctx.tenant_id, lock=True)
    if sub.status in ent.RESTRICTED:
        raise ConflictError("Choose a plan before adding add-ons.", code="billing_restricted")
    addon = db.scalar(
        select(BillingAddon)
        .where(BillingAddon.code == code, BillingAddon.active)
        .order_by(BillingAddon.version.desc())
    )
    if addon is None:
        raise NotFoundError("Add-on not found.", code="addon_not_found")
    row = db.scalar(
        select(BillingSubscriptionAddon).where(
            BillingSubscriptionAddon.tenant_id == ctx.tenant_id,
            BillingSubscriptionAddon.addon_id == addon.id,
        )
    )
    if quantity == 0:
        if row:
            row.active = False
    elif row:
        row.quantity, row.active = quantity, True
    else:
        db.add(
            BillingSubscriptionAddon(
                tenant_id=ctx.tenant_id, addon_id=addon.id, quantity=quantity, active=True
            )
        )
    record_tenant_event(db, ctx.tenant_id, "billing.addon_changed", actor_user_id=ctx.user_id, resource_type="billing_subscription", resource_id=sub.id,
                        details={"addon": code, "quantity": quantity})  # fmt: skip
    db.commit()
    return overview(ctx)


# ------------------------------------------------------------------ profile


def _profile_out(c: BillingCustomer) -> dict[str, Any]:
    return {
        "legal_name": c.legal_name,
        "billing_email": c.billing_email,
        "address": c.address or {},
        "tax_id": c.tax_id,
        "provider": c.provider,
    }


def update_profile(ctx: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
    c = _customer(ctx.db, ctx.tenant_id)
    changed = []
    for k in ("legal_name", "billing_email", "address", "tax_id"):
        if k in data and getattr(c, k) != data[k]:
            setattr(c, k, data[k])
            changed.append(k)
    record_tenant_event(ctx.db, ctx.tenant_id, "billing.profile_updated", actor_user_id=ctx.user_id, resource_type="billing_customer",
                        details={"fields": changed})  # fmt: skip
    ctx.db.commit()
    return _profile_out(c)


# ------------------------------------------------------------------ rating & invoices


def _base_lines(
    db: Session, sub: BillingSubscription, ver: BillingPlanVersion, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    plan = db.get(BillingPlan, ver.plan_id)
    lines: list[dict[str, Any]] = []
    if ver.base_price_minor:
        lines.append({"kind": "base", "description": f"{plan.name if plan else 'Plan'} plan ({start:%d %b} to {end:%d %b %Y})", "quantity": 1,
                      "unit": ver.interval, "unit_price_minor": ver.base_price_minor, "amount_minor": ver.base_price_minor})  # fmt: skip
    for sa, a in db.execute(select(BillingSubscriptionAddon, BillingAddon).join(BillingAddon, BillingAddon.id == BillingSubscriptionAddon.addon_id)
                            .where(BillingSubscriptionAddon.tenant_id == sub.tenant_id, BillingSubscriptionAddon.active)).all():  # fmt: skip
        lines.append({"kind": "addon", "description": a.name, "quantity": sa.quantity, "unit": "each", "unit_price_minor": a.price_minor,
                      "amount_minor": a.price_minor * sa.quantity})  # fmt: skip
    return lines


def _usage_lines(
    db: Session, sub: BillingSubscription, meters: dict[str, Any], start: datetime, end: datetime
) -> list[dict[str, Any]]:
    metering.reconcile(db, sub.tenant_id, start, end)  # final reconcile before rating
    totals = metering.ledger_totals(db, sub.tenant_id, start, end)
    lines = []
    for key, m in meters.items():
        if m.get("policy") != "overage" or key not in metering.METERS:
            continue
        used, included = totals.get(key, 0.0), float(m.get("included") or 0)
        over = max(0.0, used - included)
        cap = m.get("cap")
        if cap is not None:
            over = min(over, float(cap))
        if over > 0:
            price = int(m.get("unit_price_minor") or 0)
            lines.append({"kind": "usage", "description": f"{metering.METERS[key]['label']} over the included {included:g}", "meter_key": key,
                          "quantity": over, "unit": metering.METERS[key]["unit"], "included": included, "unit_price_minor": price,
                          "amount_minor": math.ceil(over * price)})  # fmt: skip
    return lines


def _issue_invoice(
    db: Session,
    sub: BillingSubscription,
    kind: str,
    start: datetime,
    end: datetime,
    lines: list[dict[str, Any]],
    idem: str,
) -> BillingInvoice | None:
    existing = db.scalar(
        select(BillingInvoice).where(
            BillingInvoice.tenant_id == sub.tenant_id, BillingInvoice.idempotency_key == idem
        )
    )
    if existing is not None:
        return existing
    lines = [ln for ln in lines if ln["amount_minor"] > 0]
    if not lines:
        return None
    settings = get_settings()
    plan, ver = _plan_of(db, sub.plan_version_id)
    subtotal = sum(ln["amount_minor"] for ln in lines)
    credits_left = subtotal
    applied: list[BillingAdjustment] = []
    for adj in db.scalars(select(BillingAdjustment).where(BillingAdjustment.tenant_id == sub.tenant_id, BillingAdjustment.kind == "credit",
                                                          BillingAdjustment.status == "approved").order_by(BillingAdjustment.created_at)):  # fmt: skip
        if credits_left <= 0 or adj.amount_minor > credits_left:
            continue  # a credit is applied whole, never split (keeps the ledger simple to audit)
        credits_left -= adj.amount_minor
        applied.append(adj)
    credits = subtotal - credits_left
    taxable = subtotal - credits
    tax = round(taxable * settings.billing_tax_percent / 100)
    total = taxable + tax
    c = _customer(db, sub.tenant_id)
    t = now()
    n = db.execute(text("SELECT nextval('billing_invoice_number_seq')")).scalar_one()
    inv = BillingInvoice(tenant_id=sub.tenant_id, number=f"KVL-{t.year}-{n:06d}", idempotency_key=idem, kind=kind, status="open" if total > 0 else "paid",
                         currency=ver.currency, period_start=start, period_end=end, subtotal_minor=subtotal, credits_minor=credits, tax_minor=tax,
                         total_minor=total, tax_label=f"{settings.billing_tax_label} {settings.billing_tax_percent:g}%" if tax else None,
                         due_at=t + timedelta(days=settings.billing_invoice_due_days), paid_at=t if total == 0 else None,
                         snapshot={"customer": _profile_out(c), "plan": {"code": plan.code, "name": plan.name, "version": ver.version},
                                   "tax_percent": settings.billing_tax_percent, "seller": "KVL AI CALL"})  # fmt: skip
    db.add(inv)
    db.flush()
    for i, ln in enumerate(lines):
        db.add(BillingInvoiceLine(tenant_id=sub.tenant_id, invoice_id=inv.id, kind=ln["kind"], description=ln["description"][:300], meter_key=ln.get("meter_key"),
                                  quantity=ln["quantity"], unit=ln["unit"], included=ln.get("included", 0), unit_price_minor=ln["unit_price_minor"],
                                  amount_minor=ln["amount_minor"], position=i))  # fmt: skip
    for adj in applied:
        adj.status, adj.applied_invoice_id = "applied", inv.id
    record_tenant_event(db, sub.tenant_id, "billing.invoice_issued", actor_user_id=None, resource_type="billing_invoice", resource_id=inv.id,
                        details={"number": inv.number, "total_minor": total, "kind": kind})  # fmt: skip
    if total > 0:
        _notify(
            db,
            sub.tenant_id,
            f"Invoice {inv.number}: {money(total, inv.currency)}",
            f"Due by {inv.due_at:%d %b %Y}. Open Billing to pay.",
        )
    return inv


def _invoice_out(inv: BillingInvoice | None) -> dict[str, Any]:
    if inv is None:
        return {}
    return {"id": str(inv.id), "number": inv.number, "kind": inv.kind, "status": inv.status, "currency": inv.currency,
            "period_start": inv.period_start.isoformat(), "period_end": inv.period_end.isoformat(), "subtotal_minor": inv.subtotal_minor,
            "credits_minor": inv.credits_minor, "tax_minor": inv.tax_minor, "tax_label": inv.tax_label, "total_minor": inv.total_minor,
            "total_label": money(inv.total_minor, inv.currency), "due_at": inv.due_at.isoformat(), "finalized_at": inv.finalized_at.isoformat(),
            "paid_at": inv.paid_at.isoformat() if inv.paid_at else None}  # fmt: skip


def invoices(ctx: TenantContext) -> list[dict[str, Any]]:
    return [_invoice_out(i) for i in ctx.db.scalars(select(BillingInvoice).where(BillingInvoice.tenant_id == ctx.tenant_id)
                                                     .order_by(BillingInvoice.finalized_at.desc()).limit(200))]  # fmt: skip


def invoice_detail(db: Session, tenant_id: uuid.UUID, invoice_id: uuid.UUID) -> dict[str, Any]:
    inv = db.scalar(
        select(BillingInvoice).where(
            BillingInvoice.tenant_id == tenant_id, BillingInvoice.id == invoice_id
        )
    )
    if inv is None:
        raise NotFoundError("Invoice not found.", code="invoice_not_found")
    lines = db.scalars(select(BillingInvoiceLine).where(BillingInvoiceLine.tenant_id == tenant_id, BillingInvoiceLine.invoice_id == inv.id)
                       .order_by(BillingInvoiceLine.position))  # fmt: skip
    pays = db.scalars(
        select(BillingPayment)
        .where(BillingPayment.tenant_id == tenant_id, BillingPayment.invoice_id == inv.id)
        .order_by(BillingPayment.created_at)
    )
    return {**_invoice_out(inv), "snapshot": inv.snapshot,
            "lines": [{"kind": ln.kind, "description": ln.description, "meter_key": ln.meter_key, "quantity": float(ln.quantity), "unit": ln.unit,
                       "included": float(ln.included), "unit_price_minor": ln.unit_price_minor, "amount_minor": ln.amount_minor} for ln in lines],
            "payments": [{"provider": p.provider, "amount_minor": p.amount_minor, "status": p.status, "failure_reason": p.failure_reason,
                          "created_at": p.created_at.isoformat()} for p in pays],
            "pay_instructions": None if inv.status not in OPEN else
                ("Pay by card from this page." if providers.stripe_available() else
                 f"Pay {money(inv.total_minor, inv.currency)} by bank transfer/UPI quoting {inv.number}. The KVL team confirms it here.")}  # fmt: skip


def checkout(ctx: TenantContext, invoice_id: uuid.UUID) -> dict[str, Any]:
    inv = ctx.db.scalar(
        select(BillingInvoice).where(
            BillingInvoice.tenant_id == ctx.tenant_id, BillingInvoice.id == invoice_id
        )
    )
    if inv is None:
        raise NotFoundError("Invoice not found.", code="invoice_not_found")
    if inv.status not in OPEN:
        raise ConflictError("This invoice is not open.", code="invoice_not_open")
    if not providers.stripe_available():
        raise ConflictError(
            "Card payments are not configured. Pay by bank transfer/UPI quoting the invoice number.",
            code="provider_not_configured",
        )
    c = _customer(ctx.db, ctx.tenant_id)
    base = get_settings().web_base_url.rstrip("/")
    out = providers.stripe_checkout(invoice_id=str(inv.id), tenant_id=str(ctx.tenant_id), number=inv.number, amount_minor=inv.total_minor,
                                    currency=inv.currency, email=c.billing_email, success_url=f"{base}/billing?paid={inv.number}",
                                    cancel_url=f"{base}/billing")  # fmt: skip
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "billing.checkout_started",
        actor_user_id=ctx.user_id,
        resource_type="billing_invoice",
        resource_id=inv.id,
    )
    ctx.db.commit()
    return {"url": out["url"]}


# ------------------------------------------------------------------ payments & dunning


def record_payment(
    db: Session,
    inv: BillingInvoice,
    *,
    provider: str,
    reference: str,
    amount_minor: int,
    actor: uuid.UUID | None,
    source: str,
) -> BillingPayment:
    if inv.status not in OPEN:
        raise ConflictError("This invoice is not open.", code="invoice_not_open")
    if amount_minor != inv.total_minor or amount_minor <= 0:
        raise AppError(f"The payment must equal the invoice total ({money(inv.total_minor, inv.currency)}). Partial payments are not supported.",
                       code="payment_amount_mismatch")  # fmt: skip
    pay = db.scalar(
        select(BillingPayment).where(
            BillingPayment.provider == provider, BillingPayment.provider_payment_id == reference
        )
    )
    if pay is not None:
        return pay  # duplicate delivery: no second transition
    pay = BillingPayment(tenant_id=inv.tenant_id, invoice_id=inv.id, provider=provider, provider_payment_id=reference[:120], amount_minor=amount_minor,
                         currency=inv.currency, status="succeeded", recorded_by=actor)  # fmt: skip
    db.add(pay)
    inv.status, inv.paid_at, inv.provider_reference = "paid", now(), reference[:120]
    db.flush()
    record_tenant_event(db, inv.tenant_id, "billing.payment_recorded", actor_user_id=actor, resource_type="billing_invoice", resource_id=inv.id,
                        details={"number": inv.number, "amount_minor": amount_minor, "provider": provider})  # fmt: skip
    sub = _sub(db, inv.tenant_id, lock=True)
    if (
        inv.kind == "proration"
        and sub.pending_effective == "on_payment"
        and sub.pending_plan_version_id
    ):
        sub.plan_version_id = sub.pending_plan_version_id
        sub.pending_plan_version_id = sub.pending_effective = None
        sub.version += 1
        record_tenant_event(db, inv.tenant_id, "billing.plan_changed", actor_user_id=actor, resource_type="billing_subscription", resource_id=sub.id,
                            details={"applied_after_payment": inv.number})  # fmt: skip
    still_open = db.scalar(
        select(func.count())
        .select_from(BillingInvoice)
        .where(BillingInvoice.tenant_id == inv.tenant_id, BillingInvoice.status == "overdue")
    )
    if not still_open and sub.status in ("past_due", "grace_period", "suspended", "incomplete"):
        sub.grace_until = None
        _transition(
            db,
            sub,
            "cancel_at_period_end" if sub.cancel_at_period_end else "active",
            source,
            actor,
            {"recovered_by": inv.number},
        )
        _notify(
            db,
            inv.tenant_id,
            "Payment received — billing restored",
            f"Invoice {inv.number} is paid. Paid features are available again.",
        )
    return pay


def payment_failed(
    db: Session, inv: BillingInvoice, *, provider: str, reference: str, reason: str | None
) -> None:
    if db.scalar(
        select(BillingPayment).where(
            BillingPayment.provider == provider, BillingPayment.provider_payment_id == reference
        )
    ):
        return
    db.add(BillingPayment(tenant_id=inv.tenant_id, invoice_id=inv.id, provider=provider, provider_payment_id=reference[:120], amount_minor=inv.total_minor,
                          currency=inv.currency, status="failed", failure_reason=(reason or "")[:300] or None))  # fmt: skip
    sub = _sub(db, inv.tenant_id, lock=True)
    if sub.status in ("active", "cancel_at_period_end"):
        _transition(db, sub, "past_due", "provider_webhook", None, {"invoice": inv.number})
    record_tenant_event(db, inv.tenant_id, "billing.payment_failed", actor_user_id=None, resource_type="billing_invoice", resource_id=inv.id,
                        details={"number": inv.number})  # fmt: skip
    _notify(
        db,
        inv.tenant_id,
        f"Payment failed for {inv.number}",
        "Try again from Billing or use another payment method. No data is affected.",
    )


def _dunning(db: Session, sub: BillingSubscription) -> int:
    t = now()
    n = 0
    s = get_settings()
    for inv in db.scalars(
        select(BillingInvoice).where(
            BillingInvoice.tenant_id == sub.tenant_id,
            BillingInvoice.status == "open",
            BillingInvoice.due_at <= t,
        )
    ):
        inv.status = "overdue"
        n += 1
        if sub.status in ("active", "past_due", "cancel_at_period_end", "trialing"):
            sub.grace_until = t + timedelta(days=s.billing_grace_days)
            _transition(db, sub, "grace_period", "worker", None, {"invoice": inv.number})
            _notify(
                db,
                sub.tenant_id,
                f"Invoice {inv.number} is overdue",
                f"Pay by {sub.grace_until:%d %b %Y} to keep paid features. After that, paid features pause (no data is deleted).",
            )
    if sub.status in ("grace_period", "past_due") and sub.grace_until and sub.grace_until <= t:
        overdue = db.scalar(
            select(func.count())
            .select_from(BillingInvoice)
            .where(BillingInvoice.tenant_id == sub.tenant_id, BillingInvoice.status == "overdue")
        )
        if overdue:
            _transition(db, sub, "suspended", "worker", None, {"reason": "unpaid_invoice"})
            _notify(
                db,
                sub.tenant_id,
                "Paid features paused",
                "An invoice is still unpaid. Billing, data and reports stay available; pay to restore calling.",
            )
            n += 1
        else:
            sub.grace_until = None
            _transition(db, sub, "active", "worker", None)
    return n


def advance(db: Session, tenant_id: uuid.UUID) -> int:
    """Close every passed period: final usage reconcile, invoice, renew / convert / end."""
    sub = _sub(db, tenant_id, lock=True)
    t = now()
    n = 0
    if (
        sub.status == "trialing"
        and sub.trial_end
        and sub.trial_end > t
        and not (sub.notices or {}).get("trial_reminder")
    ):
        sub.notices = {**(sub.notices or {}), "trial_reminder": True}
        _notify(
            db,
            tenant_id,
            "Your trial ends soon",
            f"The trial ends on {sub.trial_end:%d %b %Y}. Choose a plan in Billing to keep paid features.",
        )
        n += 1
    guard = 0
    while sub.current_period_end <= t and sub.status not in ("cancelled", "expired") and guard < 24:
        guard += 1
        _, ver = _plan_of(db, sub.plan_version_id)
        start, end = sub.current_period_start, sub.current_period_end
        meters = ent.effective(db, tenant_id)["meters"]
        if sub.status == "trialing":
            if sub.cancel_at_period_end:
                _transition(db, sub, "expired", "worker", None, {"reason": "trial_cancelled"})
                break
            _, nxt = _plan_of(db, sub.pending_plan_version_id or sub.plan_version_id)
            sub.plan_version_id, sub.pending_plan_version_id, sub.pending_effective = (
                nxt.id,
                None,
                None,
            )
            sub.current_period_start, sub.current_period_end = end, add_period(end, nxt.interval)
            _transition(db, sub, "active", "worker", None, {"reason": "trial_converted"})
            _issue_invoice(db, sub, "period", sub.current_period_start, sub.current_period_end,
                           _base_lines(db, sub, nxt, sub.current_period_start, sub.current_period_end), f"period:{sub.id}:{sub.current_period_start.isoformat()}")  # fmt: skip
            n += 1
            continue
        usage = _usage_lines(db, sub, meters, start, end)
        if sub.cancel_at_period_end:
            _issue_invoice(
                db, sub, "period", start, end, usage, f"final:{sub.id}:{end.isoformat()}"
            )
            sub.cancelled_at = end
            _transition(db, sub, "cancelled", "worker", None, {"reason": "cancelled_at_period_end"})
            n += 1
            break
        nxt = ver
        if sub.pending_plan_version_id and sub.pending_effective == "period_end":
            _, nxt = _plan_of(db, sub.pending_plan_version_id)
            sub.plan_version_id, sub.pending_plan_version_id, sub.pending_effective = (
                nxt.id,
                None,
                None,
            )
            record_tenant_event(db, tenant_id, "billing.plan_changed", actor_user_id=None, resource_type="billing_subscription", resource_id=sub.id,
                                details={"applied_at_period_end": True})  # fmt: skip
        sub.current_period_start, sub.current_period_end = end, add_period(end, nxt.interval)
        sub.version += 1
        _issue_invoice(db, sub, "period", start, sub.current_period_end, usage + _base_lines(db, sub, nxt, end, sub.current_period_end),
                       f"period:{sub.id}:{end.isoformat()}")  # fmt: skip
        n += 1
    return n + _dunning(db, sub)


def check_thresholds(db: Session, tenant_id: uuid.UUID) -> int:
    """Warn billing admins at 80% and 100% of included usage (once per period and meter)."""
    sub = _sub(db, tenant_id, lock=True)
    meters = ent.effective(db, tenant_id)["meters"]
    notices = dict(sub.notices or {})
    sent = 0
    period = sub.current_period_start.strftime("%Y%m%d")
    for key, m in meters.items():
        included = float(m.get("included") or 0)
        if key not in metering.METERS or included <= 0 or m.get("policy") == "soft":
            continue
        used = metering.measure(db, tenant_id, key, sub.current_period_start, now())
        for pct in (100, 80):
            nk = f"{period}:{key}:{pct}"
            if used >= included * pct / 100:
                if nk not in notices:
                    notices[nk] = True
                    label = metering.METERS[key]["label"]
                    if pct == 100:
                        tail = ("New usage is blocked until the next period or an upgrade." if m.get("policy") == "hard"
                                else f"Further usage is billed at {money(int(m.get('unit_price_minor') or 0))} per {metering.METERS[key]['unit']}.")  # fmt: skip
                    else:
                        tail = "You are close to the included amount."
                    _notify(
                        db,
                        tenant_id,
                        f"{label}: {pct}% of included used",
                        f"{used:g} of {included:g} this period. {tail}",
                    )
                    sent += 1
                break
    if sent:
        sub.notices = notices
    return sent


_last_threshold_check = 0.0
THRESHOLD_EVERY_S = 600


def run_once(db_factory: Any) -> str | None:
    global _last_threshold_check
    import time

    db = db_factory()
    did = None
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_billing_due_tenants()")).all()]
        db.commit()
        for tid in tenants:
            try:
                set_rls_context(db, tenant_id=str(tid))
                if advance(db, tid):
                    did = "billing"
                db.commit()
            except Exception:
                logger.exception("billing_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
        if time.monotonic() - _last_threshold_check > THRESHOLD_EVERY_S:
            _last_threshold_check = time.monotonic()
            set_rls_context(db, tenant_id=None)
            metered = [r[0] for r in db.execute(text("SELECT kvl_billing_metered_tenants()")).all()]
            db.commit()
            for tid in metered:
                try:
                    set_rls_context(db, tenant_id=str(tid))
                    check_thresholds(db, tid)
                    db.commit()
                except Exception:
                    logger.exception("billing_threshold_failed", extra={"tenant_id": str(tid)})
                    db.rollback()
        return did
    finally:
        db.close()


# ------------------------------------------------------------------ provider webhooks


def stripe_webhook(db: Session, payload: bytes, signature: str | None) -> dict[str, Any]:
    import json

    providers.verify_stripe_signature(payload, signature)
    try:
        event = json.loads(payload)
    except ValueError:
        raise AppError("Invalid payload.", code="invalid_payload") from None
    eid, etype = str(event.get("id", ""))[:120], str(event.get("type", ""))[:80]
    if not eid:
        raise AppError("Invalid payload.", code="invalid_payload")
    data = providers.minimize_stripe_event(event)
    meta = data.get("metadata") or {}
    try:
        tid = uuid.UUID(meta.get("tenant_id", ""))
        iid = uuid.UUID(meta.get("invoice_id", ""))
    except ValueError:
        tid = iid = None  # type: ignore[assignment]
    existing = db.scalar(
        select(BillingProviderEvent).where(
            BillingProviderEvent.provider == "stripe", BillingProviderEvent.event_id == eid
        )
    )
    if existing is not None and existing.status in ("processed", "ignored"):
        return {"status": "duplicate"}
    pe = existing or BillingProviderEvent(
        provider="stripe",
        event_id=eid,
        event_type=etype,
        tenant_id=tid,
        payload=data,
        status="received",
    )
    db.add(pe)
    db.commit()
    return process_provider_event(db, pe, iid)


def process_provider_event(
    db: Session, pe: BillingProviderEvent, invoice_id: uuid.UUID | None
) -> dict[str, Any]:
    pe.attempts += 1
    data = pe.payload
    try:
        if (
            pe.tenant_id is None
            or invoice_id is None
            or pe.event_type not in ("checkout.session.completed", "payment_intent.payment_failed")
        ):
            pe.status = "ignored"
        else:
            set_rls_context(db, tenant_id=str(pe.tenant_id))
            inv = db.scalar(
                select(BillingInvoice)
                .where(BillingInvoice.tenant_id == pe.tenant_id, BillingInvoice.id == invoice_id)
                .with_for_update()
            )
            if inv is None:
                raise AppError("Invoice not found for this workspace.", code="invoice_not_found")
            if pe.event_type == "checkout.session.completed":
                if data.get("payment_status") != "paid":
                    pe.status = "ignored"
                elif inv.status in OPEN:
                    if (
                        int(data.get("amount") or 0) != inv.total_minor
                        or str(data.get("currency", "")).upper() != inv.currency
                    ):
                        raise AppError(
                            "Paid amount does not match the invoice.",
                            code="payment_amount_mismatch",
                        )
                    record_payment(db, inv, provider="stripe", reference=data.get("payment_intent") or data.get("id") or pe.event_id,
                                   amount_minor=inv.total_minor, actor=None, source="provider_webhook")  # fmt: skip
                    pe.status = "processed"
                else:
                    pe.status = "ignored"  # already paid (out-of-order or duplicate delivery)
            else:
                if inv.status in OPEN:
                    payment_failed(
                        db,
                        inv,
                        provider="stripe",
                        reference=data.get("id") or pe.event_id,
                        reason=data.get("failure_message"),
                    )
                pe.status = "processed"
        pe.processed_at, pe.error = now(), None
        db.commit()
    except Exception as exc:
        db.rollback()
        pe = db.merge(pe)
        pe.status = "dead_letter" if pe.attempts >= 5 else "failed"
        pe.error = (getattr(exc, "message", None) or type(exc).__name__)[:300]
        db.commit()
        logger.warning("billing_provider_event_failed", extra={"event_id": pe.event_id})
        return {"status": pe.status}
    return {"status": pe.status}


# ------------------------------------------------------------------ platform admin


def _admin_ctx(db: Session, tenant_id: uuid.UUID) -> None:
    set_rls_context(db, tenant_id=str(tenant_id))


def admin_overview(db: Session) -> dict[str, Any]:
    rows = db.execute(text("SELECT * FROM kvl_billing_admin_overview()")).mappings().all()
    subs = [
        {
            **{
                k: (
                    v.isoformat()
                    if isinstance(v, datetime)
                    else (str(v) if isinstance(v, uuid.UUID) else v)
                )
                for k, v in r.items()
            }
        }
        for r in rows
    ]
    events = db.scalars(
        select(BillingProviderEvent).order_by(BillingProviderEvent.received_at.desc()).limit(50)
    )
    cat = []
    for p in db.scalars(select(BillingPlan).order_by(BillingPlan.position)):
        versions = db.scalars(
            select(BillingPlanVersion)
            .where(BillingPlanVersion.plan_id == p.id)
            .order_by(BillingPlanVersion.version.desc())
        )
        cat.append({"code": p.code, "name": p.name, "public": p.public, "active": p.active, "current_version_id": str(p.current_version_id),
                    "versions": [_version_out(p, v) for v in versions]})  # fmt: skip
    return {"subscriptions": subs, "catalog": cat, "providers": providers.status(),
            "provider_events": [{"id": str(e.id), "provider": e.provider, "event_id": e.event_id, "event_type": e.event_type, "status": e.status,
                                 "attempts": e.attempts, "error": e.error, "received_at": e.received_at.isoformat()} for e in events]}  # fmt: skip


def admin_tenant(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    _admin_ctx(db, tenant_id)
    sub = _sub(db, tenant_id)
    e = ent.effective(db, tenant_id)
    hist = db.scalars(
        select(BillingSubscriptionEvent)
        .where(BillingSubscriptionEvent.tenant_id == tenant_id)
        .order_by(BillingSubscriptionEvent.created_at.desc())
        .limit(50)
    )
    adjs = db.scalars(
        select(BillingAdjustment)
        .where(BillingAdjustment.tenant_id == tenant_id)
        .order_by(BillingAdjustment.created_at.desc())
    )
    ovs = db.scalars(
        select(BillingEntitlementOverride)
        .where(BillingEntitlementOverride.tenant_id == tenant_id)
        .order_by(BillingEntitlementOverride.created_at.desc())
    )
    plan, ver = e["plan"], e["version"]
    return {
        "tenant_id": str(tenant_id), "status": sub.status, "plan": _version_out(plan, ver),
        "period_start": sub.current_period_start.isoformat(), "period_end": sub.current_period_end.isoformat(),
        "trial_end": sub.trial_end.isoformat() if sub.trial_end else None, "grace_until": sub.grace_until.isoformat() if sub.grace_until else None,
        "usage": _usage_rows(db, sub, e["meters"]), "entitlements": e["entitlements"], "sources": e["sources"],
        "invoices": [_invoice_out(i) for i in db.scalars(select(BillingInvoice).where(BillingInvoice.tenant_id == tenant_id).order_by(BillingInvoice.finalized_at.desc()))],
        "history": [{"from": h.from_status, "to": h.to_status, "source": h.source, "details": h.details, "at": h.created_at.isoformat()} for h in hist],
        "adjustments": [{"id": str(a.id), "kind": a.kind, "amount_minor": a.amount_minor, "status": a.status, "reason": a.reason,
                         "created_by": str(a.created_by) if a.created_by else None, "created_at": a.created_at.isoformat()} for a in adjs],
        "overrides": [{"id": str(o.id), "key": o.key, "value": o.value, "reason": o.reason, "expires_at": o.expires_at.isoformat() if o.expires_at else None,
                       "created_at": o.created_at.isoformat()} for o in ovs],
        "profile": _profile_out(_customer(db, tenant_id)),
    }  # fmt: skip


def _admin_audit(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID | None,
    action: str,
    details: dict[str, Any],
) -> None:
    record_event(db, "billing_admin_action", "success", actor_user_id=actor, client=client,
                 details={"action": action, "tenant_id": str(tenant_id) if tenant_id else None, **details})  # fmt: skip


def admin_record_payment(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    *,
    reference: str,
    reason: str,
) -> dict[str, Any]:
    _admin_ctx(db, tenant_id)
    inv = db.scalar(
        select(BillingInvoice)
        .where(BillingInvoice.tenant_id == tenant_id, BillingInvoice.id == invoice_id)
        .with_for_update()
    )
    if inv is None:
        raise NotFoundError("Invoice not found.", code="invoice_not_found")
    record_payment(
        db,
        inv,
        provider="manual",
        reference=f"manual:{reference}",
        amount_minor=inv.total_minor,
        actor=actor,
        source="admin",
    )
    _admin_audit(
        db,
        actor,
        client,
        tenant_id,
        "payment_recorded",
        {"invoice": inv.number, "amount_minor": inv.total_minor, "reason": reason[:200]},
    )
    db.commit()
    return invoice_detail(db, tenant_id, invoice_id)


def admin_adjustment(db: Session, actor: uuid.UUID, client: ClientInfo | None, tenant_id: uuid.UUID, *, kind: str, amount_minor: int, reason: str,
                     invoice_id: uuid.UUID | None) -> dict[str, Any]:  # fmt: skip
    _admin_ctx(db, tenant_id)
    sub = _sub(db, tenant_id)
    _, ver = _plan_of(db, sub.plan_version_id)
    if kind == "refund":
        if invoice_id is None:
            raise AppError("A refund needs the paid invoice.", code="invoice_required")
        inv = db.scalar(
            select(BillingInvoice).where(
                BillingInvoice.tenant_id == tenant_id, BillingInvoice.id == invoice_id
            )
        )
        if inv is None or inv.status != "paid" or amount_minor > inv.total_minor:
            raise AppError(
                "Refunds must be for a paid invoice and not exceed its total.",
                code="refund_invalid",
            )
    needs_approval = kind == "refund" or amount_minor > get_settings().billing_credit_approval_minor
    adj = BillingAdjustment(tenant_id=tenant_id, kind=kind, amount_minor=amount_minor, currency=ver.currency, invoice_id=invoice_id, reason=reason[:300],
                            status="pending_approval" if needs_approval else "approved", created_by=actor, approved_by=None if needs_approval else actor)  # fmt: skip
    db.add(adj)
    db.flush()
    record_tenant_event(db, tenant_id, "billing.adjustment_requested", actor_user_id=actor, resource_type="billing_adjustment", resource_id=adj.id,
                        details={"kind": kind, "amount_minor": amount_minor, "needs_approval": needs_approval})  # fmt: skip
    _admin_audit(
        db,
        actor,
        client,
        tenant_id,
        "adjustment_requested",
        {"kind": kind, "amount_minor": amount_minor, "reason": reason[:200]},
    )
    db.commit()
    return {"id": str(adj.id), "status": adj.status}


def admin_decide_adjustment(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID,
    adj_id: uuid.UUID,
    *,
    approve: bool,
) -> dict[str, Any]:
    _admin_ctx(db, tenant_id)
    adj = db.scalar(
        select(BillingAdjustment)
        .where(BillingAdjustment.tenant_id == tenant_id, BillingAdjustment.id == adj_id)
        .with_for_update()
    )
    if adj is None:
        raise NotFoundError("Adjustment not found.", code="adjustment_not_found")
    if adj.status != "pending_approval":
        raise ConflictError("This adjustment was already decided.", code="adjustment_decided")
    if adj.created_by == actor:
        raise ForbiddenError(
            "A second staff member must approve this adjustment.", code="four_eyes_required"
        )
    adj.approved_by = actor
    if not approve:
        adj.status = "rejected"
    elif adj.kind == "credit":
        adj.status = "approved"  # applied to the next invoice
    else:
        pay = db.scalar(select(BillingPayment).where(BillingPayment.tenant_id == tenant_id, BillingPayment.invoice_id == adj.invoice_id,
                                                     BillingPayment.status == "succeeded"))  # fmt: skip
        if pay is not None and pay.provider == "stripe":
            providers.stripe_refund(pay.provider_payment_id, adj.amount_minor)
        adj.status = (
            "applied"  # manual payments: money is returned outside the platform and recorded here
        )
        if pay is not None and adj.amount_minor >= pay.amount_minor:
            pay.status = "refunded"
    record_tenant_event(db, tenant_id, "billing.adjustment_decided", actor_user_id=actor, resource_type="billing_adjustment", resource_id=adj.id,
                        details={"approved": approve, "kind": adj.kind, "amount_minor": adj.amount_minor})  # fmt: skip
    _admin_audit(
        db,
        actor,
        client,
        tenant_id,
        "adjustment_decided",
        {"approved": approve, "kind": adj.kind, "amount_minor": adj.amount_minor},
    )
    db.commit()
    return {"id": str(adj.id), "status": adj.status}


def admin_override(db: Session, actor: uuid.UUID, client: ClientInfo | None, tenant_id: uuid.UUID, *, key: str, value: dict[str, Any], reason: str,
                   expires_at: datetime | None) -> dict[str, Any]:  # fmt: skip
    _admin_ctx(db, tenant_id)
    _sub(db, tenant_id)
    if key in ent.ENTITLEMENTS:
        typ = ent.ENTITLEMENTS[key]["type"]
        if typ == "feature" and set(value) != {"type", "enabled"}:
            raise AppError(
                'A feature override is {"type": "feature", "enabled": true|false}.',
                code="override_invalid",
            )
        if typ == "quota" and set(value) != {"type", "limit"}:
            raise AppError(
                'A quota override is {"type": "quota", "limit": <number|null>}.',
                code="override_invalid",
            )
    elif key in metering.METERS:
        if not set(value) <= {"included", "unit_price_minor", "policy", "cap"}:
            raise AppError(
                "A meter override may set included, unit_price_minor, policy or cap.",
                code="override_invalid",
            )
    else:
        raise AppError("Unknown entitlement.", code="override_invalid")
    o = BillingEntitlementOverride(
        tenant_id=tenant_id,
        key=key,
        value=value,
        reason=reason[:300],
        expires_at=expires_at,
        created_by=actor,
    )
    db.add(o)
    db.flush()
    record_tenant_event(db, tenant_id, "billing.override_set", actor_user_id=actor, resource_type="billing_override", resource_id=o.id,
                        details={"key": key, "value": value, "expires_at": expires_at.isoformat() if expires_at else None})  # fmt: skip
    _admin_audit(db, actor, client, tenant_id, "override_set", {"key": key, "reason": reason[:200]})
    db.commit()
    return {"id": str(o.id)}


def admin_remove_override(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID,
    override_id: uuid.UUID,
) -> None:
    _admin_ctx(db, tenant_id)
    o = db.scalar(
        select(BillingEntitlementOverride).where(
            BillingEntitlementOverride.tenant_id == tenant_id,
            BillingEntitlementOverride.id == override_id,
        )
    )
    if o is None:
        raise NotFoundError("Override not found.", code="override_not_found")
    record_tenant_event(
        db,
        tenant_id,
        "billing.override_removed",
        actor_user_id=actor,
        resource_type="billing_override",
        resource_id=o.id,
        details={"key": o.key},
    )
    _admin_audit(db, actor, client, tenant_id, "override_removed", {"key": o.key})
    db.delete(o)
    db.commit()


def admin_extend_trial(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID,
    *,
    days: int,
    reason: str,
) -> dict[str, Any]:
    _admin_ctx(db, tenant_id)
    sub = _sub(db, tenant_id, lock=True)
    if sub.status != "trialing" or sub.trial_end is None:
        raise ConflictError("Only a running trial can be extended.", code="not_trialing")
    sub.trial_end = sub.current_period_end = sub.trial_end + timedelta(days=days)
    sub.notices = {k: v for k, v in (sub.notices or {}).items() if k != "trial_reminder"}
    sub.version += 1
    record_tenant_event(db, tenant_id, "billing.trial_extended", actor_user_id=actor, resource_type="billing_subscription", resource_id=sub.id,
                        details={"days": days, "trial_end": sub.trial_end.isoformat()})  # fmt: skip
    _admin_audit(
        db, actor, client, tenant_id, "trial_extended", {"days": days, "reason": reason[:200]}
    )
    db.commit()
    return {"trial_end": sub.trial_end.isoformat()}


def admin_set_plan(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo | None,
    tenant_id: uuid.UUID,
    *,
    plan_code: str,
    reason: str,
) -> dict[str, Any]:
    """Staff move a workspace to any plan (incl. Internal/Enterprise) immediately, without a charge."""
    _admin_ctx(db, tenant_id)
    sub = _sub(db, tenant_id, lock=True)
    _, ver = _current_version(db, plan_code)
    sub.plan_version_id, sub.pending_plan_version_id, sub.pending_effective = ver.id, None, None
    if sub.status in ent.RESTRICTED:
        t = now()
        sub.current_period_start, sub.current_period_end, sub.grace_until = (
            t,
            add_period(t, ver.interval),
            None,
        )
        _transition(db, sub, "active", "admin", actor, {"plan": plan_code})
    else:
        sub.version += 1
    record_tenant_event(db, tenant_id, "billing.plan_changed", actor_user_id=actor, resource_type="billing_subscription", resource_id=sub.id,
                        details={"plan": plan_code, "by": "platform"})  # fmt: skip
    _admin_audit(
        db, actor, client, tenant_id, "plan_set", {"plan": plan_code, "reason": reason[:200]}
    )
    db.commit()
    return {"plan": plan_code, "status": sub.status}


def admin_new_version(db: Session, actor: uuid.UUID, client: ClientInfo | None, plan_code: str, *, base_price_minor: int, trial_days: int,
                      entitlements: dict[str, Any], meters: dict[str, Any], reason: str) -> dict[str, Any]:  # fmt: skip
    """Publish a new immutable plan version. Existing subscribers keep their version (grandfathered)."""
    plan, cur = _current_version(db, plan_code)
    for key, meta in ent.ENTITLEMENTS.items():
        v = entitlements.get(key)
        if not isinstance(v, dict) or v.get("type") != meta["type"]:
            raise AppError(f"Entitlement {key} must be a {meta['type']}.", code="plan_invalid")
    for key, m in meters.items():
        if (
            key not in metering.METERS
            or m.get("policy") not in ("hard", "soft", "overage")
            or int(m.get("unit_price_minor", -1)) < 0
        ):
            raise AppError(f"Meter {key} is invalid.", code="plan_invalid")
    ver = BillingPlanVersion(plan_id=plan.id, version=cur.version + 1, currency=cur.currency, interval=cur.interval, base_price_minor=base_price_minor,
                             trial_days=trial_days, entitlements=entitlements, meters=meters, created_by=actor)  # fmt: skip
    db.add(ver)
    db.flush()
    plan.current_version_id = ver.id
    record_event(db, "billing_catalog_changed", "success", actor_user_id=actor, client=client,
                 details={"plan": plan_code, "version": ver.version, "base_price_minor": base_price_minor, "reason": reason[:200]})  # fmt: skip
    db.commit()
    return _version_out(plan, ver)


def admin_retry_event(db: Session, actor: uuid.UUID, event_id: uuid.UUID) -> dict[str, Any]:
    pe = db.get(BillingProviderEvent, event_id)
    if pe is None:
        raise NotFoundError("Event not found.", code="event_not_found")
    if pe.status not in ("failed", "dead_letter"):
        raise ConflictError("Only failed events can be retried.", code="event_not_failed")
    try:
        iid = uuid.UUID((pe.payload.get("metadata") or {}).get("invoice_id", ""))
    except ValueError:
        iid = None
    out = process_provider_event(db, pe, iid)
    set_rls_context(db, tenant_id=None)
    record_event(
        db,
        "billing_admin_action",
        "success",
        actor_user_id=actor,
        details={"action": "provider_event_retried", "status": out["status"]},
    )
    db.commit()
    return out
