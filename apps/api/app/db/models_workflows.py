# ruff: noqa: E501
"""Phase 17 — Workflow Automation (ADR-1701). Tenant-owned, RLS on every table.

A workflow has an editable draft and immutable published versions (the definition JSON
holds the node graph). Events are recorded only when some published workflow listens
for that event type (outbox written in the producer's transaction). Executions run on
the version they started with; every step is persisted (redacted snapshots), so waits,
approvals, retries and recovery survive restarts.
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

__all__ = ["UserNotification", "Workflow", "WorkflowApproval", "WorkflowEndpoint", "WorkflowEvent", "WorkflowExecution", "WorkflowExecutionStep",
           "WorkflowSchedule", "WorkflowVersion", "WorkflowWebhook"]  # fmt: skip

WORKFLOW_STATUSES = ("draft", "published", "paused", "archived")
EXECUTION_STATUSES = ("queued", "running", "waiting", "needs_approval", "retrying", "needs_attention", "completed", "failed",
                      "cancelled", "timed_out", "dead_letter")  # fmt: skip
ACTIVE_EXECUTION = ("queued", "running", "waiting", "needs_approval", "retrying")
STEP_STATUSES = ("running", "completed", "failed", "skipped", "waiting", "retrying", "dry_run")
APPROVAL_STATUSES = ("pending", "approved", "rejected", "expired", "cancelled")


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


def _uq(table: str) -> UniqueConstraint:
    return UniqueConstraint("tenant_id", "id", name=f"uq_{table}_tenant_id_id")


class Workflow(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflows"
    __table_args__ = (
        _uq("workflows"),
        CheckConstraint(_in("status", WORKFLOW_STATUSES), name="status_valid"),
        Index(
            "uq_workflows_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="draft")
    category: Mapped[str] = mapped_column(String(24), nullable=False, server_default="crm")
    # Editable draft (autosaved with optimistic concurrency).
    draft_definition: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    owner_user_id: Mapped[uuid.UUID | None] = _user()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowVersion(UUIDPrimaryKeyMixin, Base):
    """Immutable once created."""

    __tablename__ = "workflow_versions"
    __table_args__ = (
        _uq("workflow_versions"),
        _tfk(["tenant_id", "workflow_id"], "workflows", "fk_workflow_versions_workflow"),
        UniqueConstraint("workflow_id", "version_number", name="uq_workflow_versions_number"),
        Index("ix_workflow_versions_trigger", "tenant_id", "trigger_type", "trigger_event"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    workflow_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    trigger_type: Mapped[str] = mapped_column(String(12), nullable=False)
    trigger_event: Mapped[str | None] = mapped_column(String(60))
    published_by: Mapped[uuid.UUID | None] = _user()
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class WorkflowEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "workflow_events"
    __table_args__ = (
        _uq("workflow_events"),
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_workflow_events_dedupe"),
        CheckConstraint(
            _in("status", ("received", "processed", "ignored", "failed")), name="status_valid"
        ),
        Index("ix_workflow_events_pending", "status", "received_at"),
        Index("ix_workflow_events_type", "tenant_id", "event_type", "received_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    event_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    source_module: Mapped[str] = mapped_column(String(24), nullable=False)
    source_record_id: Mapped[str | None] = mapped_column(String(64))
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = _user()
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    dedupe_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="received")
    matched: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_executions"
    __table_args__ = (
        _uq("workflow_executions"),
        _tfk(["tenant_id", "workflow_id"], "workflows", "fk_workflow_executions_workflow"),
        _tfk(
            ["tenant_id", "version_id"],
            "workflow_versions",
            "fk_workflow_executions_version",
            "RESTRICT",
        ),
        CheckConstraint(_in("status", EXECUTION_STATUSES), name="status_valid"),
        CheckConstraint(
            _in("source", ("event", "schedule", "webhook", "manual", "test", "replay")),
            name="source_valid",
        ),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_workflow_executions_idem"),
        Index("ix_workflow_executions_due", "status", "next_run_at"),
        Index("ix_workflow_executions_workflow", "tenant_id", "workflow_id", "created_at"),
        Index(
            "ix_workflow_executions_wait",
            "tenant_id",
            "wait_event",
            "wait_record_id",
            postgresql_where=text("status = 'waiting' AND wait_event IS NOT NULL"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    workflow_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trigger_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    initiated_by: Mapped[uuid.UUID | None] = _user()
    correlation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    # Trigger data the steps may read (minimised; secrets never stored).
    context: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    current_node: Mapped[str | None] = mapped_column(String(40))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wait_event: Mapped[str | None] = mapped_column(String(60))
    wait_record_id: Mapped[str | None] = mapped_column(String(64))
    wait_reason: Mapped[str | None] = mapped_column(String(200))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(40))
    failure_summary: Mapped[str | None] = mapped_column(String(300))
    steps_run: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class WorkflowExecutionStep(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "workflow_execution_steps"
    __table_args__ = (
        _tfk(["tenant_id", "execution_id"], "workflow_executions", "fk_workflow_steps_execution"),
        CheckConstraint(_in("status", STEP_STATUSES), name="status_valid"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_workflow_steps_idem"),
        Index("ix_workflow_steps_execution", "tenant_id", "execution_id", "started_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    execution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    node_key: Mapped[str] = mapped_column(String(40), nullable=False)
    node_type: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="running")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    output_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    decision: Mapped[str | None] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(String(300))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_approvals"
    __table_args__ = (
        _tfk(
            ["tenant_id", "execution_id"], "workflow_executions", "fk_workflow_approvals_execution"
        ),
        CheckConstraint(_in("status", APPROVAL_STATUSES), name="status_valid"),
        Index("ix_workflow_approvals_pending", "tenant_id", "status", "expires_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    execution_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    node_key: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    details: Mapped[str | None] = mapped_column(String(1000))
    approver_user_id: Mapped[uuid.UUID | None] = _user()  # None = anyone with workflow.approve
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_by: Mapped[uuid.UUID | None] = _user()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(500))


class WorkflowWebhook(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inbound webhook trigger: a public token in the URL + an HMAC secret (encrypted)."""

    __tablename__ = "workflow_webhooks"
    __table_args__ = (
        _tfk(["tenant_id", "workflow_id"], "workflows", "fk_workflow_webhooks_workflow"),
        UniqueConstraint("token_hash", name="uq_workflow_webhooks_token"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    workflow_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_hint: Mapped[str] = mapped_column(String(12), nullable=False)
    secret_reference: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _user()


class WorkflowEndpoint(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Outbound HTTP destinations an admin registered (allowlist; SSRF-checked)."""

    __tablename__ = "workflow_endpoints"
    __table_args__ = (
        _uq("workflow_endpoints"),
        Index("uq_workflow_endpoints_name", "tenant_id", text("lower(name)"), unique=True),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    secret_reference: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )  # HMAC signing secret (encrypted)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[uuid.UUID | None] = _user()


class WorkflowSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workflow_schedules"
    __table_args__ = (
        _tfk(["tenant_id", "workflow_id"], "workflows", "fk_workflow_schedules_workflow"),
        UniqueConstraint("workflow_id", name="uq_workflow_schedules_workflow"),
        Index("ix_workflow_schedules_due", "enabled", "next_run_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    workflow_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # {"kind": "once|daily|weekly|monthly", "time": "HH:MM", "date": "YYYY-MM-DD", "weekdays": [...], "day": 1-28, "timezone": "Asia/Kolkata"}
    schedule: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class UserNotification(UUIDPrimaryKeyMixin, Base):
    """In-app notifications (workflow notify action, approvals)."""

    __tablename__ = "user_notifications"
    __table_args__ = (
        Index("ix_user_notifications_user", "tenant_id", "user_id", "read_at", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(String(1000))
    link: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(24), nullable=False, server_default="workflow")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
