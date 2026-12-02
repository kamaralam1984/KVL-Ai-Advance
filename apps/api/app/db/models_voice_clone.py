# ruff: noqa: E501
"""Own-voice studio (ADR-1103): a user records their OWN voice to train a self-hosted
voice. Tenant-owned, RLS. A project belongs to one user (the speaker); only that user
records into it. Consent is a live recording of a fixed statement with a one-time code,
plus a typed attestation; the consent row is immutable (trigger). Audio lives on the
voice-data volume under keys built only from UUIDs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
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

__all__ = ["VoiceCloneConsent", "VoiceCloneProject", "VoiceCloneRecording"]

PROJECT_STATUSES = ("consent_pending", "recording", "revoked")


class VoiceCloneProject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "voice_clone_projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_voice_clone_projects_tenant_id_id"),
        CheckConstraint(_in("status", PROJECT_STATUSES), name="status_valid"),
        CheckConstraint("language IN ('hi', 'en')", name="language_valid"),
        Index("ix_voice_clone_projects_owner", "tenant_id", "speaker_user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    # The speaker: the only person who may record into this project.
    speaker_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    language: Mapped[str] = mapped_column(String(4), nullable=False, server_default="hi")
    script_version: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="consent_pending"
    )
    # One-time code the speaker must say in the consent recording (shown only to them).
    consent_code: Mapped[str] = mapped_column(String(6), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(300))
    # Trained voice installed in the self-hosted TTS service (Step 3).
    model_voice_id: Mapped[str | None] = mapped_column(String(48))
    model_meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceCloneConsent(UUIDPrimaryKeyMixin, Base):
    """Immutable consent record (UPDATE rejected by trigger)."""

    __tablename__ = "voice_clone_consents"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "project_id"], ["voice_clone_projects.tenant_id", "voice_clone_projects.id"],
                             ondelete="CASCADE", name="fk_voice_clone_consents_project"),
        UniqueConstraint("tenant_id", "project_id", name="uq_voice_clone_consent_project"),
    )  # fmt: skip

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    speaker_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    speaker_name: Mapped[str] = mapped_column(String(120), nullable=False)
    statement: Mapped[str] = mapped_column(String(1000), nullable=False)
    code: Mapped[str] = mapped_column(String(6), nullable=False)
    audio_key: Mapped[str] = mapped_column(String(200), nullable=False)
    audio_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    attestation: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    verification: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # how the spoken code was checked
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class VoiceCloneRecording(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "voice_clone_recordings"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "project_id"], ["voice_clone_projects.tenant_id", "voice_clone_projects.id"],
                             ondelete="CASCADE", name="fk_voice_clone_recordings_project"),
        UniqueConstraint("tenant_id", "project_id", "line_id", name="uq_voice_clone_recording_line"),
        CheckConstraint(_in("verdict", ("pass", "warn", "fail")), name="verdict_valid"),
    )  # fmt: skip

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line_id: Mapped[str] = mapped_column(String(16), nullable=False)
    line_text: Mapped[str] = mapped_column(String(400), nullable=False)
    audio_key: Mapped[str] = mapped_column(String(200), nullable=False)
    audio_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_dbfs: Mapped[float] = mapped_column(Float, nullable=False)
    rms_dbfs: Mapped[float] = mapped_column(Float, nullable=False)
    noise_dbfs: Mapped[float] = mapped_column(Float, nullable=False)
    snr_db: Mapped[float] = mapped_column(Float, nullable=False)
    clipped_pct: Mapped[float] = mapped_column(Float, nullable=False)
    verdict: Mapped[str] = mapped_column(String(8), nullable=False)
    issues: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
