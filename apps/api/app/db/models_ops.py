# ruff: noqa: E501
"""Phase 20 — enterprise security, privacy operations and production readiness (ADR-2001).

Platform tables (no tenant RLS; reached only through platform permissions + MFA):
MFA factors and sign-in challenges, security findings / risk acceptances, incidents,
backup runs, restore tests, deployment records, release approvals, launch checklist,
worker heartbeats.

Workspace tables (RLS): privacy settings (retention + legal hold), data-subject requests,
deletion jobs (evidence of every purge) and erased-contact suppression hashes.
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
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

__all__ = ["BackupRun", "DataRequest", "DeletionJob", "DeploymentRecord", "Incident", "LaunchChecklistItem", "MfaChallenge", "OpsHeartbeat",
           "PrivacySettings", "PrivacySuppression", "ReleaseApproval", "RestoreTest", "SecurityFinding", "UserMfa"]  # fmt: skip

SEVERITIES = ("critical", "high", "medium", "low")
CHECK_STATES = ("not_tested", "passed", "failed", "needs_review", "risk_accepted")


def _user(nullable: bool = True) -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=nullable
    )


# ------------------------------------------------------------------ identity


class UserMfa(TimestampMixin, Base):
    """One TOTP factor per user. The secret is encrypted at rest (Fernet, separate key)."""

    __tablename__ = "user_mfa"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    enabled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )  # null = enrollment pending
    last_used_step: Mapped[int | None] = mapped_column(
        BigInteger
    )  # replay protection: a code works once
    recovery_code_hashes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    recovery_codes_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MfaChallenge(UUIDPrimaryKeyMixin, Base):
    """Password accepted, second factor pending. Short-lived, single use, attempt-limited."""

    __tablename__ = "mfa_challenges"
    __table_args__ = (Index("ix_mfa_challenges_user", "user_id", "created_at"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


# ------------------------------------------------------------------ security & incidents


class SecurityFinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "security_findings"
    __table_args__ = (
        CheckConstraint(_in("severity", SEVERITIES), name="severity_valid"),
        CheckConstraint(
            _in("status", ("open", "in_progress", "fixed", "risk_accepted", "false_positive")),
            name="status_valid",
        ),
    )
    key: Mapped[str | None] = mapped_column(
        String(60), unique=True
    )  # stable id for seeded findings
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    area: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # identity, tenant, api, privacy, infra, cicd, ops, dr
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    mitigation: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(120))  # role or person label
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[uuid.UUID | None] = _user()
    acceptance_reason: Mapped[str | None] = mapped_column(String(500))
    acceptance_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = _user()


class Incident(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(_in("severity", ("sev1", "sev2", "sev3", "sev4")), name="severity_valid"),
        CheckConstraint(
            _in("status", ("open", "mitigated", "resolved", "closed")), name="status_valid"
        ),
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    severity: Mapped[str] = mapped_column(String(5), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # matches a runbook key
    commander: Mapped[str | None] = mapped_column(String(120))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    timeline: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    postmortem: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = _user()


# ------------------------------------------------------------------ backups & releases


class BackupRun(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "backup_runs"
    __table_args__ = (
        CheckConstraint(_in("status", ("running", "succeeded", "failed")), name="status_valid"),
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="postgres")
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    location: Mapped[str | None] = mapped_column(String(300))  # path/URI only, never credentials
    encrypted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    source: Mapped[str] = mapped_column(String(20), nullable=False, server_default="script")
    error: Mapped[str | None] = mapped_column(String(300))


class RestoreTest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "restore_tests"
    __table_args__ = (CheckConstraint(_in("status", ("passed", "failed")), name="status_valid"),)
    backup_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backup_runs.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_s: Mapped[int] = mapped_column(Integer, nullable=False)
    data_loss_window_s: Mapped[int | None] = mapped_column(
        Integer
    )  # backup age at restore = achievable RPO evidence
    target: Mapped[str] = mapped_column(String(120), nullable=False)  # isolated database name
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class DeploymentRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "deployment_records"
    __table_args__ = (
        UniqueConstraint("version", "environment", name="uq_deployment_version_env"),
        CheckConstraint(
            _in("status", ("planned", "deployed", "rolled_back", "failed")), name="status_valid"
        ),
    )
    version: Mapped[str] = mapped_column(String(60), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    environment: Mapped[str] = mapped_column(String(20), nullable=False)  # staging | production
    artifacts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )  # image -> digest
    migration_head: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="planned")
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ReleaseApproval(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "release_approvals"
    __table_args__ = (
        UniqueConstraint("deployment_id", "role", name="uq_release_approval_role"),
        CheckConstraint(
            _in(
                "role", ("engineering", "security", "product", "operations", "privacy", "executive")
            ),
            name="role_valid",
        ),
        CheckConstraint(_in("decision", ("approved", "rejected")), name="decision_valid"),
    )
    deployment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("deployment_records.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(12), nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    approver_user_id: Mapped[uuid.UUID | None] = _user()
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class LaunchChecklistItem(Base):
    __tablename__ = "launch_checklist_items"
    __table_args__ = (CheckConstraint(_in("status", CHECK_STATES), name="status_valid"),)
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    section: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(14), nullable=False, server_default="not_tested")
    evidence: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = _user()
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OpsHeartbeat(Base):
    """Last time each background component finished a tick (stuck-worker detection)."""

    __tablename__ = "ops_heartbeats"
    component: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


# ------------------------------------------------------------------ privacy (workspace, RLS)


class PrivacySettings(TimestampMixin, Base):
    __tablename__ = "privacy_settings"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    transcript_retention_days: Mapped[int | None] = mapped_column(
        Integer
    )  # null = keep until deleted
    intelligence_retention_days: Mapped[int | None] = mapped_column(Integer)
    call_metadata_retention_days: Mapped[int | None] = mapped_column(Integer)
    legal_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    legal_hold_reason: Mapped[str | None] = mapped_column(String(300))
    legal_hold_set_by: Mapped[uuid.UUID | None] = _user()
    legal_hold_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = _user()


class DataRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Data-subject request about one CRM contact: access (export) or erasure. Four-eyes."""

    __tablename__ = "data_requests"
    __table_args__ = (
        CheckConstraint(_in("kind", ("access", "erasure")), name="kind_valid"),
        CheckConstraint(
            _in("status", ("pending_approval", "rejected", "completed", "failed", "blocked")),
            name="status_valid",
        ),
        Index("ix_data_requests_tenant", "tenant_id", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subject_label: Mapped[str] = mapped_column(
        String(120), nullable=False
    )  # masked, e.g. "A. S••• (+91•••3210)"
    verification: Mapped[str] = mapped_column(
        String(300), nullable=False
    )  # how the requester's identity was verified
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending_approval"
    )
    requested_by: Mapped[uuid.UUID | None] = _user()
    decided_by: Mapped[uuid.UUID | None] = _user()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )  # counts, never content
    export_content: Mapped[bytes | None] = mapped_column(
        LargeBinary
    )  # access export (JSON), expires
    export_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeletionJob(UUIDPrimaryKeyMixin, Base):
    """Evidence of every retention purge or erasure: what ran, counts, failures."""

    __tablename__ = "deletion_jobs"
    __table_args__ = (
        CheckConstraint(
            _in("status", ("completed", "failed", "skipped_legal_hold")), name="status_valid"
        ),
        Index("ix_deletion_jobs_tenant", "tenant_id", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)  # retention | erasure
    data_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    counts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class PrivacySuppression(Base):
    """Erased contacts who had opted out: a salted hash of the phone keeps them uncallable
    if re-imported, without retaining the number itself."""

    __tablename__ = "privacy_suppressions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    phone_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
