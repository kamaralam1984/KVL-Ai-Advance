# ruff: noqa: E501
"""Phase 14 — Auto Dialing Engine (ADR-1401). Tenant-owned, RLS on every table.

A run executes one approved campaign version against its immutable audience snapshot.
Jobs (one per eligible audience record) are reserved with a lease and dispatched by the
worker; every dispatch is a `call_attempts` row linked to a Phase 6 `telephony_calls`
row (the provider-confirmed lifecycle) and a Phase 8 `voice_sessions` row (the AI
runtime). Provider callbacks stay in the Phase 6 webhook tables (not duplicated here).
`execution_event_log` is append-only (UPDATE rejected by trigger).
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

__all__ = [
    "CallAttempt",
    "ExecutionControlRequest",
    "ExecutionEvent",
    "ExecutionJob",
    "ExecutionLimits",
    "ExecutionRun",
]

RUN_STATUSES = ("prepared", "queued", "starting", "running", "pausing", "paused", "draining", "stopping",
                "completed", "cancelled", "failed", "needs_attention")  # fmt: skip
RUN_TERMINAL = ("completed", "cancelled", "failed")
EXECUTION_MODES = ("sequential", "parallel", "sandbox")
JOB_STATUSES = ("eligible", "queued", "reserved", "dispatching", "provider_pending", "ringing", "connected",
                "runtime_starting", "in_call", "completed", "retry_pending", "excluded", "failed", "cancelled",
                "expired")  # fmt: skip
ATTEMPT_STATUSES = ("created", "dispatching", "provider_pending", "ringing", "answered", "runtime_connecting",
                    "in_call", "terminating", "completed", "failed", "cancelled", "unknown")  # fmt: skip
CONTROL_ACTIONS = ("start", "pause", "resume", "drain", "cancel", "emergency_stop", "terminate_attempt",
                   "cancel_job", "workspace_emergency_stop", "workspace_emergency_clear")  # fmt: skip


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[uuid.UUID | None]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


class ExecutionLimits(TimestampMixin, Base):
    """Workspace dialing limits + the workspace emergency stop (one row per tenant)."""

    __tablename__ = "execution_limits"
    __table_args__ = (
        CheckConstraint("max_concurrent_calls BETWEEN 1 AND 50", name="concurrency_valid"),
        CheckConstraint(
            "provider_max_concurrency BETWEEN 1 AND 50", name="provider_concurrency_valid"
        ),
        CheckConstraint("dispatch_per_minute BETWEEN 1 AND 60", name="rate_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    max_concurrent_calls: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("2")
    )
    provider_max_concurrency: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("2")
    )
    dispatch_per_minute: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("6")
    )
    # Approved test destinations for sandbox mode (E.164). Sandbox runs call nobody else.
    sandbox_destinations: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    emergency_stop: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    emergency_reason: Mapped[str | None] = mapped_column(String(300))
    emergency_by: Mapped[uuid.UUID | None] = _user()
    emergency_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    updated_by: Mapped[uuid.UUID | None] = _user()


class ExecutionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_execution_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaign_execution_runs_tenant_id_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_campaign_execution_runs_idem"),
        _tfk(["tenant_id", "campaign_id"], "campaigns", "fk_execution_runs_campaign"),
        _tfk(
            ["tenant_id", "campaign_version_id"],
            "campaign_versions",
            "fk_execution_runs_version",
            "RESTRICT",
        ),
        _tfk(
            ["tenant_id", "provider_id"],
            "telephony_providers",
            "fk_execution_runs_provider",
            "RESTRICT",
        ),
        CheckConstraint(_in("status", RUN_STATUSES), name="status_valid"),
        CheckConstraint(_in("execution_mode", EXECUTION_MODES), name="mode_valid"),
        CheckConstraint("max_concurrency BETWEEN 1 AND 50", name="concurrency_valid"),
        # One live run per campaign (concurrent start requests cannot both win).
        Index(
            "uq_execution_runs_live",
            "tenant_id",
            "campaign_id",
            unique=True,
            postgresql_where=text("status NOT IN ('completed', 'cancelled', 'failed')"),
        ),
        Index("ix_execution_runs_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    campaign_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    audience_snapshot_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_number_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="starting")
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False)
    execution_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    limit_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_by: Mapped[uuid.UUID | None] = _user()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pause_reason: Mapped[str | None] = mapped_column(String(300))
    active_call_policy: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="let_finish"
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(300))
    # Why dispatch is currently waiting (limit / contact window / ...); changes are logged.
    waiting_reason: Mapped[str | None] = mapped_column(String(48))
    waiting_detail: Mapped[str | None] = mapped_column(String(300))
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExecutionJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_execution_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_campaign_execution_jobs_tenant_id_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_campaign_execution_jobs_idem"),
        _tfk(["tenant_id", "run_id"], "campaign_execution_runs", "fk_execution_jobs_run"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status_valid"),
        Index(
            "ix_execution_jobs_claim",
            "tenant_id",
            "run_id",
            "status",
            "next_eligible_at",
            "priority",
            "position",
        ),
        Index("ix_execution_jobs_phone", "tenant_id", "phone_e164"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    audience_record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Copied from the immutable audience record (what this job may dial).
    phone_e164: Mapped[str | None] = mapped_column(String(20))
    first_name: Mapped[str | None] = mapped_column(String(100))
    timezone: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_eligible_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reserved_worker_id: Mapped[str | None] = mapped_column(String(80))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(40))
    waiting_reason: Mapped[str | None] = mapped_column(String(40))
    last_outcome: Mapped[str | None] = mapped_column(String(32))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CallAttempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_attempts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_call_attempts_tenant_id_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_call_attempts_idem"),
        UniqueConstraint("tenant_id", "job_id", "attempt_number", name="uq_call_attempts_number"),
        _tfk(["tenant_id", "run_id"], "campaign_execution_runs", "fk_call_attempts_run"),
        _tfk(["tenant_id", "job_id"], "campaign_execution_jobs", "fk_call_attempts_job"),
        CheckConstraint(_in("status", ATTEMPT_STATUSES), name="status_valid"),
        Index("ix_call_attempts_run_status", "tenant_id", "run_id", "status"),
        Index("ix_call_attempts_tenant_status", "tenant_id", "status"),
        Index("ix_call_attempts_call", "tenant_id", "telephony_call_id"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    telephony_call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    provider_call_id: Mapped[str | None] = mapped_column(String(64))
    agent_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    voice_session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="created")
    outcome: Mapped[str | None] = mapped_column(String(32))
    disposition: Mapped[str | None] = mapped_column(String(24))
    safe_error_code: Mapped[str | None] = mapped_column(String(48))
    safe_error_message: Mapped[str | None] = mapped_column(String(300))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    retry_decision: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    eligibility_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)


class ExecutionEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "execution_event_log"
    __table_args__ = (
        _tfk(["tenant_id", "run_id"], "campaign_execution_runs", "fk_execution_events_run"),
        Index("ix_execution_events_run", "tenant_id", "run_id", "occurred_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    campaign_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    level: Mapped[str] = mapped_column(String(8), nullable=False, server_default="info")
    actor_id: Mapped[uuid.UUID | None] = _user()
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = _now()


class ExecutionControlRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "execution_control_requests"
    __table_args__ = (
        CheckConstraint(_in("action", CONTROL_ACTIONS), name="action_valid"),
        CheckConstraint(_in("status", ("accepted", "completed", "rejected")), name="status_valid"),
        Index("ix_execution_controls_run", "tenant_id", "run_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = _user()
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _now()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
