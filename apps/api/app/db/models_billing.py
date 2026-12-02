# ruff: noqa: E501
"""Phase 19 — Billing & SaaS monetization (ADR-1901).

Catalog tables (plans, versions, add-ons) are platform-wide and immutable per version.
Everything a workspace owns (subscription, usage, invoices, payments, adjustments,
overrides, billing profile) is tenant-scoped with RLS. Money is stored as integer minor
units (paise/cents) — never floats. Invoices are immutable once finalized; corrections go
through adjustments (credits/refunds) with a reason and an approver.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

__all__ = ["BillingAddon", "BillingAdjustment", "BillingCustomer", "BillingEntitlementOverride", "BillingInvoice", "BillingInvoiceLine",
           "BillingPayment", "BillingPlan", "BillingPlanVersion", "BillingProviderEvent", "BillingSubscription", "BillingSubscriptionAddon",
           "BillingSubscriptionEvent", "BillingUsageEvent"]  # fmt: skip

SUB_STATES = ("trialing", "active", "pending", "past_due", "grace_period", "paused", "cancel_at_period_end", "cancelled", "expired",
              "incomplete", "suspended")  # fmt: skip
INVOICE_STATES = ("draft", "open", "paid", "overdue", "void", "uncollectible")


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


# ------------------------------------------------------------------ catalog (platform-wide)


class BillingPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_plans"
    __table_args__ = (UniqueConstraint("code", name="uq_billing_plans_code"),)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    public: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )  # shown for self-service
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class BillingPlanVersion(UUIDPrimaryKeyMixin, Base):
    """Immutable: price and entitlements of a plan at one point in time."""

    __tablename__ = "billing_plan_versions"
    __table_args__ = (
        UniqueConstraint("plan_id", "version", name="uq_billing_plan_versions"),
        CheckConstraint(_in("interval", ("month", "year")), name="interval_valid"),
        CheckConstraint("base_price_minor >= 0", name="price_valid"),
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing_plans.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="INR")
    interval: Mapped[str] = mapped_column(String(6), nullable=False, server_default="month")
    base_price_minor: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=text("0")
    )
    trial_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    # {"seats": {"type": "quota", "limit": 5}, "call_intelligence": {"type": "feature", "enabled": true}, ...}
    entitlements: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # {"call_minutes": {"included": 1000, "unit_price_minor": 150, "policy": "overage"|"hard"|"soft", "cap": null}, ...}
    meters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class BillingAddon(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_addons"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_billing_addons_code_version"),)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="INR")
    # Added on top of the plan, e.g. {"seats": 5} or {"call_minutes_included": 1000}
    grants: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


# ------------------------------------------------------------------ workspace (tenant RLS)


class BillingCustomer(TimestampMixin, Base):
    __tablename__ = "billing_customers"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    legal_name: Mapped[str | None] = mapped_column(String(200))
    billing_email: Mapped[str | None] = mapped_column(String(320))
    address: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    tax_id: Mapped[str | None] = mapped_column(
        String(40)
    )  # e.g. GSTIN; stored as given, not validated as tax advice
    provider: Mapped[str] = mapped_column(String(16), nullable=False, server_default="manual")
    provider_customer_id: Mapped[str | None] = mapped_column(String(100))


class BillingSubscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_subscriptions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_billing_subscriptions_tenant_id_id"),
        UniqueConstraint(
            "tenant_id", name="uq_billing_subscriptions_tenant"
        ),  # one subscription per workspace
        CheckConstraint(_in("status", SUB_STATES), name="status_valid"),
        Index("ix_billing_subscriptions_due", "status", "current_period_end"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    plan_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("billing_plan_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    pending_plan_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing_plan_versions.id", ondelete="RESTRICT")
    )
    pending_effective: Mapped[str | None] = mapped_column(String(16))  # on_payment | period_end
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    current_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    trial_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    grace_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str] = mapped_column(String(16), nullable=False, server_default="manual")
    provider_subscription_id: Mapped[str | None] = mapped_column(String(100))
    # Sent-notice dedupe, e.g. {"2026-12:call_minutes:80": true, "trial_reminder": true}
    notices: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class BillingSubscriptionEvent(UUIDPrimaryKeyMixin, Base):
    """State history (append-only): every transition with its source."""

    __tablename__ = "billing_subscription_events"
    __table_args__ = (Index("ix_billing_sub_events", "tenant_id", "created_at"),)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    source: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # user | admin | worker | provider_webhook
    actor_user_id: Mapped[uuid.UUID | None] = _user()
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class BillingSubscriptionAddon(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_subscription_addons"
    __table_args__ = (UniqueConstraint("tenant_id", "addon_id", name="uq_billing_sub_addons"),)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    addon_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing_addons.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class BillingEntitlementOverride(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_entitlement_overrides"
    __table_args__ = (Index("ix_billing_overrides", "tenant_id", "key"),)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    key: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # same shape as a plan entitlement
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _user()


class BillingUsageEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only. Corrections are new events with negative quantity (reverses)."""

    __tablename__ = "billing_usage_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "event_key", name="uq_billing_usage_event"),
        Index("ix_billing_usage_period", "tenant_id", "meter_key", "occurred_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    event_key: Mapped[str] = mapped_column(
        String(160), nullable=False
    )  # dedupe: meter + source record
    meter_key: Mapped[str] = mapped_column(String(40), nullable=False)
    meter_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    source_module: Mapped[str] = mapped_column(String(24), nullable=False)
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    dimensions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    reverses: Mapped[str | None] = mapped_column(String(160))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class BillingInvoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_invoices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_billing_invoices_tenant_id_id"),
        UniqueConstraint("number", name="uq_billing_invoices_number"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_billing_invoices_idem"),
        CheckConstraint(_in("status", INVOICE_STATES), name="status_valid"),
        CheckConstraint("total_minor >= 0", name="total_valid"),
        Index("ix_billing_invoices_status", "status", "due_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    number: Mapped[str] = mapped_column(String(30), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="period"
    )  # period | proration
    status: Mapped[str] = mapped_column(String(14), nullable=False, server_default="open")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    subtotal_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    credits_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    tax_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    total_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tax_label: Mapped[str | None] = mapped_column(String(60))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finalized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Billing profile, plan version and pricing used, frozen at finalization.
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(120))


class BillingInvoiceLine(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "billing_invoice_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["billing_invoices.tenant_id", "billing_invoices.id"],
            ondelete="CASCADE",
            name="fk_billing_lines_invoice",
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False
    )  # base | seats | usage | addon | proration | credit
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    meter_key: Mapped[str | None] = mapped_column(String(40))
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    included: Mapped[float] = mapped_column(
        Numeric(14, 3), nullable=False, server_default=text("0")
    )
    unit_price_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class BillingPayment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["billing_invoices.tenant_id", "billing_invoices.id"],
            ondelete="CASCADE",
            name="fk_billing_payments_invoice",
        ),
        UniqueConstraint("provider", "provider_payment_id", name="uq_billing_payments_provider"),
        CheckConstraint(
            _in("status", ("pending", "succeeded", "failed", "refunded")), name="status_valid"
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_payment_id: Mapped[str] = mapped_column(String(120), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    recorded_by: Mapped[uuid.UUID | None] = _user()  # manual payments: the platform admin


class BillingAdjustment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "billing_adjustments"
    __table_args__ = (
        CheckConstraint(_in("kind", ("credit", "refund")), name="kind_valid"),
        CheckConstraint(
            _in("status", ("pending_approval", "approved", "rejected", "applied")),
            name="status_valid",
        ),
        CheckConstraint("amount_minor > 0", name="amount_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    applied_invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _user()
    approved_by: Mapped[uuid.UUID | None] = _user()


class BillingProviderEvent(UUIDPrimaryKeyMixin, Base):
    """Verified provider webhooks (deduplicated, minimized payload, retry/dead-letter)."""

    __tablename__ = "billing_provider_events"
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_billing_provider_events"),
        CheckConstraint(
            _in("status", ("received", "processed", "ignored", "failed", "dead_letter")),
            name="status_valid",
        ),
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL")
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="received")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(String(300))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
