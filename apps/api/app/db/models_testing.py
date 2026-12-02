# ruff: noqa: E501
"""Phase 12 — AI Call Testing Lab (ADR-1201). Every table is tenant-owned with RLS.

- Scenarios keep an editable head row plus immutable versions (trigger rejects UPDATE).
- Sessions pin an immutable configuration snapshot (agent version or a frozen draft
  snapshot, voice profile version, knowledge scope, scenario version).
- Turns, events and retrieval records are the session's evidence. No raw audio is stored.
- Suite runs and their cases are processed by the worker (claimed with SKIP LOCKED).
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
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

SCENARIO_STATUSES = ("draft", "active", "archived")
SESSION_MODES = ("text", "voice", "scenario", "suite")
SESSION_STATUSES = ("created", "active", "completed", "stopped", "failed")
SPEAKERS = ("caller", "agent", "system")
RUN_STATUSES = ("queued", "running", "completed", "cancelled", "failed")
CASE_STATUSES = (
    "queued",
    "running",
    "passed",
    "failed",
    "needs_review",
    "skipped",
    "cancelled",
    "error",
)


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user() -> Mapped[uuid.UUID | None]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class TestingSettings(TimestampMixin, Base):
    __tablename__ = "testing_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("30"))
    store_transcripts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    export_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    rubric: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    updated_by: Mapped[uuid.UUID | None] = _user()


class TestingScenario(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "testing_scenarios"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_testing_scenarios_tenant_id_id"),
        CheckConstraint(_in("status", SCENARIO_STATUSES), name="status_valid"),
        Index("ix_testing_scenarios_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False, server_default="normal")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = _user()
    updated_by: Mapped[uuid.UUID | None] = _user()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestingScenarioVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_scenario_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_testing_scenario_versions_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "scenario_id"],
            ["testing_scenarios.tenant_id", "testing_scenarios.id"],
            ondelete="CASCADE",
            name="fk_testing_scenario_versions_scenario",
        ),
        UniqueConstraint(
            "tenant_id", "scenario_id", "version_number", name="uq_testing_scenario_version_no"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    scenario_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = _now()


class TestingSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "testing_sessions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_testing_sessions_tenant_id_id"),
        CheckConstraint(_in("mode", SESSION_MODES), name="mode_valid"),
        CheckConstraint(_in("status", SESSION_STATUSES), name="status_valid"),
        CheckConstraint(
            _in("agent_source", ("published", "draft_snapshot")), name="agent_source_valid"
        ),
        Index("ix_testing_sessions_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_agent_versions.id", ondelete="SET NULL")
    )
    agent_source: Mapped[str] = mapped_column(String(16), nullable=False)
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    scenario_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("testing_scenario_versions.id", ondelete="SET NULL")
    )
    suite_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="created")
    end_reason: Mapped[str | None] = mapped_column(String(40))
    configuration_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retention_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _user()


def _session_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["tenant_id", "session_id"], ["testing_sessions.tenant_id", "testing_sessions.id"],
                                ondelete="CASCADE", name=name)  # fmt: skip


class TestingTurn(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_turns"
    __table_args__ = (
        _session_fk("fk_testing_turns_session"),
        UniqueConstraint("tenant_id", "session_id", "turn_index", name="uq_testing_turn_index"),
        CheckConstraint(_in("speaker", SPEAKERS), name="speaker_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(8), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _now()


class TestingEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_events"
    __table_args__ = (
        _session_fk("fk_testing_events_session"),
        Index("ix_testing_events_session_seq", "session_id", "seq"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    component: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    turn_index: Mapped[int | None] = mapped_column(Integer)
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = _now()


class TestingRetrieval(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_retrievals"
    __table_args__ = (_session_fk("fk_testing_retrievals_session"),)

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    query_redacted: Mapped[str] = mapped_column(String(500), nullable=False)
    collection_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    strategy: Mapped[str] = mapped_column(String(16), nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()


class TestingEvaluation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_evaluations"
    __table_args__ = (
        _session_fk("fk_testing_evaluations_session"),
        CheckConstraint(_in("status", ("passed", "failed", "needs_review")), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluator_type: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    score: Mapped[int | None] = mapped_column(Integer)
    score_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    critical_failures: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    override_status: Mapped[str | None] = mapped_column(String(16))
    override_reason: Mapped[str | None] = mapped_column(String(500))
    reviewed_by: Mapped[uuid.UUID | None] = _user()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class TestingAnnotation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_annotations"
    __table_args__ = (_session_fk("fk_testing_annotations_session"),)

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    turn_index: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = _now()


class TestingSuite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "testing_suites"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_testing_suites_tenant_id_id"),
        CheckConstraint(_in("status", ("active", "archived")), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    created_by: Mapped[uuid.UUID | None] = _user()


class TestingSuiteCase(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "testing_suite_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "suite_id"],
            ["testing_suites.tenant_id", "testing_suites.id"],
            ondelete="CASCADE",
            name="fk_testing_suite_cases_suite",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "scenario_id"],
            ["testing_scenarios.tenant_id", "testing_scenarios.id"],
            ondelete="CASCADE",
            name="fk_testing_suite_cases_scenario",
        ),
        UniqueConstraint("tenant_id", "suite_id", "scenario_id", name="uq_testing_suite_case"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    suite_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scenario_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)


class TestingSuiteRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "testing_suite_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_testing_suite_runs_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "suite_id"],
            ["testing_suites.tenant_id", "testing_suites.id"],
            ondelete="CASCADE",
            name="fk_testing_suite_runs_suite",
        ),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_testing_suite_run_idem"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    suite_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_agent_versions.id", ondelete="SET NULL")
    )
    baseline_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    run_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = _user()


class TestingSuiteRunCase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "testing_suite_run_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["testing_suite_runs.tenant_id", "testing_suite_runs.id"],
            ondelete="CASCADE",
            name="fk_testing_suite_run_cases_run",
        ),
        CheckConstraint(_in("status", CASE_STATUSES), name="status_valid"),
        Index("ix_testing_suite_run_cases_claim", "status", "run_after"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scenario_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scenario_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("testing_scenario_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    run_after: Mapped[datetime] = _now()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error_summary: Mapped[str | None] = mapped_column(String(300))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
