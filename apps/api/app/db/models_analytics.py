# ruff: noqa: E501
"""Phase 18 — Analytics & Reports (ADR-1801). Tenant-owned, RLS on every table.

Metrics are computed from the source modules' own tables through one registry (no
duplicated formulas). These tables hold what users create around them: saved reports,
delivery schedules, exports (short-lived, token-protected) and data-quality findings.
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
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

__all__ = [
    "AnalyticsDataQualityIssue",
    "AnalyticsExport",
    "AnalyticsReportSchedule",
    "AnalyticsSavedReport",
]


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class AnalyticsSavedReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analytics_saved_reports"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_analytics_saved_reports_tenant_id_id"),
        CheckConstraint(_in("visibility", ("private", "workspace")), name="visibility_valid"),
        Index("ix_analytics_reports_owner", "tenant_id", "owner_user_id", "archived_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    folder: Mapped[str | None] = mapped_column(String(60))
    # {"domain", "metrics": [...], "dimension", "filters": {...}, "range": {"days"| "from","to"}, "timezone", "sort"}
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    visibility: Mapped[str] = mapped_column(String(10), nullable=False, server_default="private")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    owner_user_id: Mapped[uuid.UUID | None] = _user()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AnalyticsReportSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analytics_report_schedules"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "report_id"],
            ["analytics_saved_reports.tenant_id", "analytics_saved_reports.id"],
            ondelete="CASCADE",
            name="fk_analytics_schedules_report",
        ),
        CheckConstraint(_in("channel", ("in_app", "email")), name="channel_valid"),
        Index("ix_analytics_schedules_due", "enabled", "next_run_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    schedule: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # same format as workflow schedules (DST-aware)
    recipients: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )  # workspace member user ids
    channel: Mapped[str] = mapped_column(String(8), nullable=False, server_default="in_app")
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(200))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[uuid.UUID | None] = _user()


class AnalyticsExport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analytics_exports"
    __table_args__ = (
        CheckConstraint(_in("status", ("ready", "failed", "expired")), name="status_valid"),
        CheckConstraint(_in("format", ("csv", "json")), name="format_valid"),
        UniqueConstraint("token_hash", name="uq_analytics_exports_token"),
        Index("ix_analytics_exports_expiry", "status", "expires_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    requested_by: Mapped[uuid.UUID | None] = _user()
    report_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    format: Mapped[str] = mapped_column(String(6), nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error: Mapped[str | None] = mapped_column(String(300))


class AnalyticsDataQualityIssue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analytics_data_quality_issues"
    __table_args__ = (
        CheckConstraint(_in("severity", ("info", "warning", "critical")), name="severity_valid"),
        CheckConstraint(_in("status", ("open", "resolved")), name="status_valid"),
        UniqueConstraint("tenant_id", "check_key", name="uq_analytics_dq_check"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    check_key: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    source_module: Mapped[str] = mapped_column(String(24), nullable=False)
    affected_metric: Mapped[str | None] = mapped_column(String(60))
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="open")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
