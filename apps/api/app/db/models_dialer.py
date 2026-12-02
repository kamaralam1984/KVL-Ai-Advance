"""Phase 7 — manual dialer: per-user settings, favorites, call notes, dispositions and
follow-ups. Calls themselves are Phase 6 `telephony_calls` rows (never duplicated).
All tables are tenant-owned with RLS."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

DISPOSITION_CODES = (
    "connected",
    "no_answer",
    "busy",
    "failed",
    "callback_requested",
    "not_interested",
    "qualified",
    "unqualified",
    "wrong_number",
    "other",
)
FOLLOW_UP_STATUSES = ("pending", "done", "cancelled")
DIALER_CHANNELS = ("phone_bridge", "softphone")


def _call_fk(name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "call_id"],
        ["telephony_calls.tenant_id", "telephony_calls.id"],
        ondelete="CASCADE",
        name=name,
    )


class DialerSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per (workspace, user): how this agent places manual calls."""

    __tablename__ = "dialer_settings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_dialer_settings_user"),
        CheckConstraint(
            f"preferred_channel IS NULL OR {_in('preferred_channel', DIALER_CHANNELS)}",
            name="channel_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # The agent's own phone, rung first in phone-bridge calls.
    bridge_phone_e164: Mapped[str | None] = mapped_column(String(20))
    preferred_channel: Mapped[str | None] = mapped_column(String(16))
    default_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    default_number_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class DialerFavorite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-scoped speed-dial entry. Never called automatically."""

    __tablename__ = "dialer_favorites"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", "destination", name="uq_dialer_favorites_dest"),
        Index("ix_dialer_favorites_user", "tenant_id", "user_id", "sort_order"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL")
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    destination: Mapped[str] = mapped_column(String(20), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class CallNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "call_notes"
    __table_args__ = (
        _call_fk("fk_call_notes_call"),
        Index("ix_call_notes_call", "tenant_id", "call_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL")
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CallDisposition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The outcome of a call (one per call; re-saving replaces it, audited)."""

    __tablename__ = "call_dispositions"
    __table_args__ = (
        _call_fk("fk_call_dispositions_call"),
        UniqueConstraint("tenant_id", "call_id", name="uq_call_dispositions_call"),
        CheckConstraint(_in("code", DISPOSITION_CODES), name="code_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))


class CallFollowUp(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Callback reminder metadata. Never places a call by itself."""

    __tablename__ = "call_follow_ups"
    __table_args__ = (
        _call_fk("fk_call_follow_ups_call"),
        CheckConstraint(_in("status", FOLLOW_UP_STATUSES), name="status_valid"),
        Index("ix_call_follow_ups_call", "tenant_id", "call_id"),
        Index("ix_call_follow_ups_due", "tenant_id", "status", "follow_up_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    follow_up_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # IANA zone the user picked the time in (display only; follow_up_at is UTC).
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    # Phase 15: who should make the callback (defaults to the creator).
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
