"""Phase 8 — AI voice engine sessions (ADR-801, spec §16, §22).

- One `voice_sessions` row per AI conversation, linked to its Phase 6 call. Latency
  summaries and counters are stored on the session row as one aggregate at the end
  (no per-frame rows).
- `voice_session_events` is the redacted lifecycle timeline (reason codes and counts,
  never transcript text or audio).
- `voice_turns` keeps transcript text only when the session's policy enabled
  persistence (off by default). Partial transcripts are never stored.
All tables are tenant-owned with RLS. Raw audio is never stored.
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
from app.services.voice.state_machine import STATES

VOICE_TRANSPORTS = ("twilio_media_streams",)
TURN_SPEAKERS = ("caller", "ai")


class VoiceSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "voice_sessions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_voice_sessions_tenant_id_id"),
        UniqueConstraint("stream_token_hash", name="uq_voice_sessions_stream_token"),
        ForeignKeyConstraint(
            ["tenant_id", "call_id"],
            ["telephony_calls.tenant_id", "telephony_calls.id"],
            ondelete="CASCADE",
            name="fk_voice_sessions_call",
        ),
        CheckConstraint(_in("state", STATES), name="state_valid"),
        CheckConstraint(_in("transport", VOICE_TRANSPORTS), name="transport_valid"),
        Index("ix_voice_sessions_tenant_created", "tenant_id", "created_at"),
        Index("ix_voice_sessions_tenant_state", "tenant_id", "state"),
        Index("ix_voice_sessions_call", "tenant_id", "call_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # Phase 10: the agent and the exact published version this call is pinned to.
    agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    agent_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_agent_versions.id", ondelete="SET NULL")
    )
    # Phase 11: the voice profile version this call is pinned to (None = ad-hoc voice).
    voice_profile_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("voice_profile_versions.id", ondelete="SET NULL")
    )
    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default="created")
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    engine_config_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    transport: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="twilio_media_streams"
    )
    stt_provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    stt_model_key: Mapped[str | None] = mapped_column(String(64))
    llm_provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    llm_model_key: Mapped[str | None] = mapped_column(String(64))
    tts_provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    tts_model_key: Mapped[str | None] = mapped_column(String(64))
    # Frozen policy snapshot for this session (spec §14); never shown to the model.
    policy: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    # What the engine needs at stream time (instructions, voice, language, models).
    # Never credentials: provider keys stay in server settings.
    runtime_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    persist_transcripts: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Single-use stream credential: only its SHA-256 is stored.
    stream_token_hash: Mapped[str | None] = mapped_column(String(64))
    stream_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stream_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_stream_id: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    termination_reason: Mapped[str | None] = mapped_column(String(48))
    error_summary_safe: Mapped[str | None] = mapped_column(String(300))
    latency_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    counters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


def _session_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "session_id"],
        ["voice_sessions.tenant_id", "voice_sessions.id"],
        ondelete="CASCADE",
        name=name,
    )


class VoiceSessionEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "voice_session_events"
    __table_args__ = (
        _session_fk("fk_voice_session_events_session"),
        UniqueConstraint("tenant_id", "session_id", "seq", name="uq_voice_session_events_seq"),
        Index("ix_voice_session_events_session", "tenant_id", "session_id", "event_timestamp"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata_redacted", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class VoiceTurn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "voice_turns"
    __table_args__ = (
        _session_fk("fk_voice_turns_session"),
        UniqueConstraint("tenant_id", "session_id", "seq", name="uq_voice_turns_seq"),
        CheckConstraint(_in("speaker", TURN_SPEAKERS), name="speaker_valid"),
        CheckConstraint("turn_state IN ('final', 'interrupted')", name="turn_state_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(8), nullable=False)
    text_redacted: Mapped[str | None] = mapped_column(Text)
    turn_state: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    redaction: Mapped[dict[str, Any]] = mapped_column(
        "redaction_metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
