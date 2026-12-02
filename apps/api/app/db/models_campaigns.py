# ruff: noqa: E501
"""Phase 13 — Campaign Management (ADR-1301). Tenant-owned, RLS on every table.

Campaigns hold an editable configuration (optimistic revision). Validation freezes it into
an immutable `campaign_versions` row together with an immutable audience snapshot
(`campaign_audience_snapshots` + `campaign_audience_records`); approvals point at that
exact version. Triggers reject UPDATE on versions, snapshots, snapshot records and
approvals. No table here dispatches calls (Phase 14).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

CAMPAIGN_TYPES = ("ai_outbound", "human_assisted", "hybrid", "follow_up", "survey", "reminder")
CAMPAIGN_STATUSES = ("draft", "validating", "needs_changes", "ready", "pending_approval", "approved", "scheduled",
                     "active", "paused", "completed", "cancelled", "archived")  # fmt: skip
ELIGIBILITY = ("eligible", "excluded", "review")


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[uuid.UUID | None]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


def _campaign_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "campaign_id"],
        ["campaigns.tenant_id", "campaigns.id"],
        ondelete="CASCADE",
        name=name,
    )


class CampaignSettings(TimestampMixin, Base):
    __tablename__ = "campaign_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    policy: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    policy_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    updated_by: Mapped[uuid.UUID | None] = _user()


class Campaign(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaigns_tenant_id_id"),
        CheckConstraint(_in("campaign_type", CAMPAIGN_TYPES), name="type_valid"),
        CheckConstraint(_in("status", CAMPAIGN_STATUSES), name="status_valid"),
        Index(
            "uq_campaigns_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("status <> 'archived'"),
        ),
        Index("ix_campaigns_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    campaign_type: Mapped[str] = mapped_column(String(24), nullable=False)
    objective: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    owner_id: Mapped[uuid.UUID | None] = _user()
    external_ref: Mapped[str | None] = mapped_column(String(120))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_validation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    audience_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    template_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = _user()
    updated_by: Mapped[uuid.UUID | None] = _user()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampaignAudienceSnapshot(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "campaign_audience_snapshots"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaign_audience_snapshots_tenant_id_id"),
        _campaign_fk("fk_campaign_audience_snapshots_campaign"),
        UniqueConstraint(
            "tenant_id", "campaign_id", "version_number", name="uq_campaign_audience_version"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = _now()


class CampaignAudienceRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "campaign_audience_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "snapshot_id"],
            ["campaign_audience_snapshots.tenant_id", "campaign_audience_snapshots.id"],
            ondelete="CASCADE",
            name="fk_campaign_audience_records_snapshot",
        ),
        CheckConstraint(_in("eligibility", ELIGIBILITY), name="eligibility_valid"),
        Index("ix_campaign_audience_records_snapshot", "snapshot_id", "eligibility"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    snapshot_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    eligibility: Mapped[str] = mapped_column(String(12), nullable=False)
    reasons: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # Only what Phase 14 needs to contact the person; nothing else is copied from the CRM.
    phone_e164: Mapped[str | None] = mapped_column(String(20))
    first_name: Mapped[str | None] = mapped_column(String(100))
    timezone: Mapped[str | None] = mapped_column(String(64))
    consent_status: Mapped[str | None] = mapped_column(String(16))
    priority: Mapped[str | None] = mapped_column(String(8))
    created_at: Mapped[datetime] = _now()


class CampaignVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "campaign_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaign_versions_tenant_id_id"),
        _campaign_fk("fk_campaign_versions_campaign"),
        UniqueConstraint(
            "tenant_id", "campaign_id", "version_number", name="uq_campaign_version_no"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_agent_versions.id", ondelete="SET NULL")
    )
    audience_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    validation: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = _now()


class CampaignApproval(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "campaign_approvals"
    __table_args__ = (
        _campaign_fk("fk_campaign_approvals_campaign"),
        CheckConstraint(
            _in("decision", ("submitted", "approved", "rejected", "auto_approved", "invalidated")),
            name="decision_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = _user()
    comment: Mapped[str | None] = mapped_column(String(1000))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _now()


class CampaignActivity(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "campaign_activity"
    __table_args__ = (
        _campaign_fk("fk_campaign_activity_campaign"),
        Index("ix_campaign_activity_campaign", "campaign_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = _user()
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str | None] = mapped_column(String(24))
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _now()


class CampaignTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_templates"
    __table_args__ = (
        CheckConstraint(_in("status", ("active", "archived")), name="status_valid"),
        CheckConstraint(_in("campaign_type", CAMPAIGN_TYPES), name="type_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    campaign_type: Mapped[str] = mapped_column(String(24), nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    template_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_by: Mapped[uuid.UUID | None] = _user()
