"""Phase 6 — telephony provider integration (ADR-601..603). All tenant-owned + RLS."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

PROVIDER_STATUSES = (
    "not_configured",
    "configured",
    "testing",
    "connected",
    "degraded",
    "disconnected",
    "disabled",
    "error",
)
CALL_STATUSES = (
    "created",
    "queued",
    "initiating",
    "ringing",
    "answered",
    "in_progress",
    "completed",
    "busy",
    "no_answer",
    "failed",
    "cancelled",
    "rejected",
    "unknown",
)
WEBHOOK_STATUSES = ("received", "processed", "ignored", "failed")
# How the agent's audio reaches the call (Phase 7). provider_message = Phase 6 test call
# (the provider plays a fixed message); phone_bridge = the provider rings the agent's own
# phone, then dials the customer; softphone = the agent talks from the browser (WebRTC).
# ai_voice (Phase 8): the answered call is bridged into the AI voice engine media stream.
# inbound (Phase 15): a caller rang one of our numbers and waits in a call-center queue.
CALL_CHANNELS = (
    "provider_message",
    "phone_bridge",
    "softphone",
    "ai_voice",
    "inbound",
    "conference",
)


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


class TelephonyProvider(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "telephony_providers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_telephony_providers_tenant_id_id"),
        CheckConstraint(_in("status", PROVIDER_STATUSES), name="status_valid"),
        CheckConstraint("environment IN ('sandbox', 'production')", name="environment_valid"),
        Index("ix_telephony_providers_tenant", "tenant_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="configured", server_default="configured"
    )
    enabled: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default=text("false")
    )
    capabilities: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    config_schema_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    config_public: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    secret_reference: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    secret_hint: Mapped[str | None] = mapped_column(String(32))
    # Phase 7 softphone: encrypted API key secret (public SIDs live in config_public).
    softphone_secret_reference: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_result: Mapped[str | None] = mapped_column(String(32))
    last_test_message: Mapped[str | None] = mapped_column(String(300))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelephonySecret(UUIDPrimaryKeyMixin, Base):
    """Encrypted credential blob (Fernet). Never serialised; key lives outside the DB."""

    __tablename__ = "telephony_secrets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_telephony_secrets_tenant_id_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TelephonyNumber(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "telephony_numbers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_telephony_numbers_tenant_id_id"),
        UniqueConstraint(
            "provider_id", "provider_resource_id", name="uq_telephony_numbers_provider_resource"
        ),
        _tfk(["tenant_id", "provider_id"], "telephony_providers", "fk_telephony_numbers_provider"),
        CheckConstraint("status IN ('active', 'inactive', 'released')", name="status_valid"),
        Index("ix_telephony_numbers_tenant", "tenant_id", "provider_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    number_e164: Mapped[str | None] = mapped_column(String(20))
    display_label: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(2))
    number_type: Mapped[str | None] = mapped_column(String(24))
    capabilities: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    purpose: Mapped[str | None] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True, server_default=text("true"))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelephonyCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "telephony_calls"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_telephony_calls_tenant_id_id"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_telephony_calls_idempotency"),
        _tfk(
            ["tenant_id", "provider_id"],
            "telephony_providers",
            "fk_telephony_calls_provider",
            "RESTRICT",
        ),
        CheckConstraint(_in("normalized_status", CALL_STATUSES), name="status_valid"),
        CheckConstraint("direction IN ('outbound', 'inbound')", name="direction_valid"),
        CheckConstraint(
            "source_type IN ('test', 'manual', 'system', 'inbound')", name="source_valid"
        ),
        CheckConstraint(_in("channel", CALL_CHANNELS), name="channel_valid"),
        CheckConstraint(
            f"agent_leg_status IS NULL OR {_in('agent_leg_status', CALL_STATUSES)}",
            name="agent_leg_status_valid",
        ),
        Index("ix_telephony_calls_tenant_created", "tenant_id", "created_at"),
        Index("ix_telephony_calls_tenant_status", "tenant_id", "normalized_status"),
        Index("ix_telephony_calls_provider_call", "provider_id", "provider_call_id"),
        Index("ix_telephony_calls_lead", "tenant_id", "contact_id"),
        Index("ix_telephony_calls_owner", "tenant_id", "initiated_by_user_id", "created_at"),
        Index("ix_telephony_calls_customer_leg", "provider_id", "customer_leg_call_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_call_id: Mapped[str | None] = mapped_column(String(64))
    caller_resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    direction: Mapped[str] = mapped_column(
        String(8), nullable=False, default="outbound", server_default="outbound"
    )
    from_e164: Mapped[str | None] = mapped_column(String(20))
    destination: Mapped[str] = mapped_column(String(20), nullable=False)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    initiated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(String(64))
    normalized_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="created", server_default="created"
    )
    provider_status: Mapped[str | None] = mapped_column(String(32))
    start_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ring_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    provider_error_code: Mapped[str | None] = mapped_column(String(32))
    safe_error_message: Mapped[str | None] = mapped_column(String(300))
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    last_event_sequence: Mapped[int | None] = mapped_column(Integer)
    # Phase 7 (bridge/softphone): provider_call_id is the agent leg; the lifecycle above
    # tracks the customer leg, whose provider id is stored here once the provider reports it.
    channel: Mapped[str] = mapped_column(
        String(16), nullable=False, default="provider_message", server_default="provider_message"
    )
    agent_phone_e164: Mapped[str | None] = mapped_column(String(20))
    agent_leg_status: Mapped[str | None] = mapped_column(String(16))
    customer_leg_call_id: Mapped[str | None] = mapped_column(String(64))


class TelephonyCallEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "telephony_call_events"
    __table_args__ = (
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_telephony_call_events_call"),
        Index("ix_telephony_call_events_call", "tenant_id", "call_id", "received_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    normalized_status: Mapped[str | None] = mapped_column(String(16))
    provider_status: Mapped[str | None] = mapped_column(String(32))
    event_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    applied: Mapped[bool] = mapped_column(nullable=False, default=True, server_default=text("true"))
    details: Mapped[dict[str, Any]] = mapped_column(
        "event_metadata_redacted",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )


class TelephonyWebhookEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verified webhook envelope (stored only after signature verification)."""

    __tablename__ = "telephony_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "provider_id", "provider_event_id", name="uq_telephony_webhook_events_dedupe"
        ),
        _tfk(
            ["tenant_id", "provider_id"],
            "telephony_providers",
            "fk_telephony_webhook_events_provider",
        ),
        CheckConstraint(_in("processing_status", WEBHOOK_STATUSES), name="status_valid"),
        Index("ix_telephony_webhook_events_tenant", "tenant_id", "provider_id", "received_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    provider_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload_redacted: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    processing_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="received", server_default="received"
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_error_safe: Mapped[str | None] = mapped_column(String(300))
