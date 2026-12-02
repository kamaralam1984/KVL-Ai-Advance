# ruff: noqa: E501
"""Server-side entitlement evaluation (ADR-1901 §Entitlements).

Order: subscription state -> plan version -> add-ons -> unexpired overrides -> live usage.
Fails closed: no subscription, an unknown entitlement or a restricted billing state denies
the paid operation with an actionable 402. Reads, billing pages and support stay open in
every state; nothing is ever deleted for non-payment.
"""

from __future__ import annotations

import copy
import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import PaymentRequiredError
from app.db.models_billing import (
    BillingAddon,
    BillingEntitlementOverride,
    BillingPlan,
    BillingPlanVersion,
    BillingSubscription,
    BillingSubscriptionAddon,
)
from app.services.billing import metering

logger = logging.getLogger("kvl.billing")

# Paid operations are blocked in these states (data and reads stay available).
RESTRICTED: Final = frozenset({"suspended", "cancelled", "expired", "paused", "incomplete"})
WARNING: Final = frozenset({"past_due", "grace_period"})

ENTITLEMENTS: Final[dict[str, dict[str, str]]] = {
    "seats": {"label": "Team seats", "type": "quota"},
    "ai_agents": {"label": "AI voice agents", "type": "quota"},
    "workflows_published": {"label": "Live workflows", "type": "quota"},
    "call_center": {"label": "Human call center", "type": "feature"},
    "auto_dialer": {"label": "Auto dialer (campaign execution)", "type": "feature"},
    "call_intelligence": {"label": "AI call intelligence", "type": "feature"},
    "workflows": {"label": "Workflow automation", "type": "feature"},
    "analytics_export": {"label": "Report exports & schedules", "type": "feature"},
    "voice_studio": {"label": "Voice studio", "type": "feature"},
}


def now() -> datetime:
    return datetime.now(UTC)


def subscription(
    db: Session, tenant_id: uuid.UUID, *, lock: bool = False
) -> BillingSubscription | None:
    stmt = select(BillingSubscription).where(BillingSubscription.tenant_id == tenant_id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def effective(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    """The explainable decision input: plan, state, entitlements and meters after add-ons/overrides."""
    sub = subscription(db, tenant_id)
    if sub is None:
        return {"subscription": None, "status": None, "restricted": True, "reason": "This workspace has no subscription.",
                "entitlements": {}, "meters": {}, "sources": {}, "plan": None, "version": None}  # fmt: skip
    ver = db.get(BillingPlanVersion, sub.plan_version_id)
    plan = db.get(BillingPlan, ver.plan_id) if ver else None
    ents: dict[str, Any] = copy.deepcopy(ver.entitlements if ver else {})
    meters: dict[str, Any] = copy.deepcopy(ver.meters if ver else {})
    sources: dict[str, str] = {k: "plan" for k in [*ents, *meters]}
    trial = sub.status == "trialing"
    if trial:  # no surprise charges during a trial: included amounts are hard caps
        for m in meters.values():
            m["policy"] = "hard"
    for sa, addon in db.execute(
        select(BillingSubscriptionAddon, BillingAddon).join(BillingAddon, BillingAddon.id == BillingSubscriptionAddon.addon_id)
        .where(BillingSubscriptionAddon.tenant_id == tenant_id, BillingSubscriptionAddon.active)
    ).all():  # fmt: skip
        for key, amount in (addon.grants or {}).items():
            add = int(amount) * sa.quantity
            if (
                key in ents
                and ents[key].get("type") == "quota"
                and ents[key].get("limit") is not None
            ):
                ents[key]["limit"] += add
                sources[key] = "plan+addon"
            elif key in meters:
                meters[key]["included"] = meters[key].get("included", 0) + add
                sources[key] = "plan+addon"
    for o in db.scalars(
        select(BillingEntitlementOverride)
        .where(
            BillingEntitlementOverride.tenant_id == tenant_id,
            or_(
                BillingEntitlementOverride.expires_at.is_(None),
                BillingEntitlementOverride.expires_at > now(),
            ),
        )
        .order_by(BillingEntitlementOverride.created_at)
    ):
        if o.key in meters:
            meters[o.key] = {**meters[o.key], **o.value}
        else:
            ents[o.key] = o.value
        sources[o.key] = "override"
    restricted = sub.status in RESTRICTED
    reason = None
    if restricted:
        reason = {
            "suspended": "Billing is suspended because an invoice is unpaid. Pay the open invoice to restore paid features.",
            "cancelled": "The subscription was cancelled. Choose a plan to restore paid features.",
            "expired": "The trial or subscription expired. Choose a plan to continue.",
            "paused": "The subscription is paused.",
            "incomplete": "The subscription is waiting for its first payment.",
        }.get(sub.status, "Billing is restricted.")
    return {"subscription": sub, "status": sub.status, "restricted": restricted, "reason": reason, "entitlements": ents,
            "meters": meters, "sources": sources, "plan": plan, "version": ver}  # fmt: skip


def _deny(code: str, message: str, details: dict[str, Any] | None = None) -> PaymentRequiredError:
    logger.info("billing_blocked", extra={"code": code})
    return PaymentRequiredError(
        message, code=code, details={**(details or {}), "billing_url": "/billing"}
    )


def require_active(db: Session, tenant_id: uuid.UUID, operation: str) -> dict[str, Any]:
    e = effective(db, tenant_id)
    if e["restricted"]:
        raise _deny(
            "billing_restricted",
            f"{operation} is unavailable: {e['reason']}",
            {"status": e["status"]},
        )
    return e


def require_feature(db: Session, tenant_id: uuid.UUID, key: str) -> dict[str, Any]:
    label = ENTITLEMENTS.get(key, {}).get("label", key)
    e = require_active(db, tenant_id, label)
    ent = e["entitlements"].get(key)
    if not ent or ent.get("type") != "feature" or not ent.get("enabled"):
        plan = e["plan"].name if e["plan"] else "current"
        raise _deny(
            "feature_not_in_plan",
            f"{label} is not included in the {plan} plan. Upgrade to use it.",
            {"entitlement": key},
        )
    return e


def require_quota(
    db: Session, tenant_id: uuid.UUID, key: str, current: int, adding: int = 1
) -> dict[str, Any]:
    label = ENTITLEMENTS.get(key, {}).get("label", key)
    e = require_active(db, tenant_id, label)
    ent = e["entitlements"].get(key)
    if not ent or ent.get("type") != "quota":
        raise _deny(
            "entitlement_unknown", f"{label} is not available on this plan.", {"entitlement": key}
        )
    limit = ent.get("limit")
    if limit is not None and current + adding > limit:
        raise _deny("quota_exceeded", f"{label}: the plan allows {limit} and {current} are in use. Upgrade or add capacity.",
                    {"entitlement": key, "limit": limit, "used": current})  # fmt: skip
    return e


def require_meter(db: Session, tenant_id: uuid.UUID, meter: str) -> dict[str, Any]:
    """Hard-limit meters block new usage once the included amount is used up."""
    label = metering.METERS[meter]["label"]
    e = require_active(db, tenant_id, label)
    m = e["meters"].get(meter)
    if m is None or m.get("policy") != "hard":
        return e  # overage or soft policy: allowed (overage billed at the shown unit price)
    sub = e["subscription"]
    used = metering.measure(db, tenant_id, meter, sub.current_period_start, now())
    included = float(m.get("included") or 0)
    if used >= included:
        why = " during the trial" if sub.status == "trialing" else ""
        raise _deny("usage_limit_reached", f"{label}: all {included:g} included this period are used{why}. Upgrade or buy an add-on.",
                    {"meter": meter, "included": included, "used": used})  # fmt: skip
    return e
