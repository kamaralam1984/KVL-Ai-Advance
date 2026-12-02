# ruff: noqa: E501
"""Phase 15 — Human Call Center (ADR-1501). Tenant-owned, RLS on every table.

Calls themselves stay in the Phase 6 `telephony_calls` table (one call-state engine);
this module adds people (teams, presence), routing (queues, entries), wrap-up
(configurable disposition codes), transfers and an append-only event feed used by the
workspace for realtime updates (cursor polling). Follow-ups reuse Phase 7
`call_follow_ups` (extended with an assignee).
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
    ForeignKeyConstraint,
    Identity,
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
    "AgentPresence",
    "AgentPresenceHistory",
    "CallCenterConference",
    "CallCenterDispositionCode",
    "CallCenterEvent",
    "CallCenterParticipant",
    "CallCenterQueue",
    "CallCenterQueueEntry",
    "CallCenterRecording",
    "CallCenterSettings",
    "CallCenterTeam",
    "CallCenterTeamMember",
    "CallCenterTransfer",
    "CallCenterWrapup",
]  # fmt: skip

PRESENCE = (
    "offline",
    "available",
    "busy",
    "on_call",
    "wrap_up",
    "break",
    "training",
    "meeting",
    "do_not_disturb",
)
STRATEGIES = ("round_robin", "longest_idle", "skills", "priority", "direct")
ENTRY_STATUSES = (
    "waiting",
    "offered",
    "assigned",
    "abandoned",
    "expired",
    "overflowed",
    "cancelled",
    "closed",
)
MEMBER_ROLES = ("agent", "senior_agent", "team_lead", "supervisor")
DISPOSITION_CATEGORIES = ("interested", "not_interested", "callback", "follow_up", "info_sent", "qualified", "unqualified",
                          "no_answer", "busy", "invalid_number", "voicemail", "wrong_number", "opt_out", "escalated", "other")  # fmt: skip


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )


def _user(nullable: bool = True) -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL" if nullable else "CASCADE"),
        nullable=nullable,
    )


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


class CallCenterSettings(TimestampMixin, Base):
    __tablename__ = "callcenter_settings"
    __table_args__ = (
        CheckConstraint(_in("recording_policy", ("off", "all")), name="recording_policy_valid"),
        CheckConstraint("recording_retention_days BETWEEN 1 AND 3650", name="retention_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    # Seconds an agent stays in wrap-up after a call before becoming available again.
    wrap_up_s: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("60"))
    auto_available_after_wrap_up: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    offer_timeout_s: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("20"))
    # "off" or "all" (record every queue call). Enabling recording or monitoring needs a
    # disclosure, spoken to every caller before they are connected.
    recording_policy: Mapped[str] = mapped_column(String(16), nullable=False, server_default="off")
    recording_disclosure: Mapped[str | None] = mapped_column(String(300))
    recording_retention_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("30")
    )
    # Supervisors may listen / whisper / barge (never covert: agents are notified).
    monitoring_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    updated_by: Mapped[uuid.UUID | None] = _user()


class CallCenterTeam(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_teams"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_callcenter_teams_tenant_id_id"),
        Index("uq_callcenter_teams_name", "tenant_id", text("lower(name)"), unique=True),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class CallCenterTeamMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_team_members"
    __table_args__ = (
        _tfk(["tenant_id", "team_id"], "callcenter_teams", "fk_callcenter_members_team"),
        UniqueConstraint("tenant_id", "team_id", "user_id", name="uq_callcenter_member"),
        CheckConstraint(_in("role", MEMBER_ROLES), name="role_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = _user(nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default="agent")
    skills: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class AgentPresence(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Server-authoritative presence. `lease_expires_at` is renewed by the workspace
    heartbeat; an expired lease makes the agent offline (never routed to)."""

    __tablename__ = "agent_presence"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_agent_presence_user"),
        CheckConstraint(_in("status", PRESENCE), name="status_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user(nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="offline")
    status_reason: Mapped[str | None] = mapped_column(String(200))
    session_id: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    status_since: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    wrap_up_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_call_ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentPresenceHistory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "agent_presence_history"
    __table_args__ = (
        Index("ix_agent_presence_history_user", "tenant_id", "user_id", "created_at"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    user_id: Mapped[uuid.UUID] = _user(nullable=False)
    from_status: Mapped[str] = mapped_column(String(16), nullable=False)
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200))
    actor_user_id: Mapped[uuid.UUID | None] = _user()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CallCenterQueue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_queues"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_callcenter_queues_tenant_id_id"),
        _tfk(["tenant_id", "team_id"], "callcenter_teams", "fk_callcenter_queues_team", "RESTRICT"),
        CheckConstraint(_in("strategy", STRATEGIES), name="strategy_valid"),
        CheckConstraint("max_wait_s BETWEEN 30 AND 3600", name="max_wait_valid"),
        CheckConstraint("max_size BETWEEN 1 AND 500", name="max_size_valid"),
        Index("uq_callcenter_queues_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint(_in("recording", ("inherit", "off", "all")), name="recording_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    team_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    strategy: Mapped[str] = mapped_column(String(16), nullable=False, server_default="round_robin")
    skills: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    direct_user_id: Mapped[uuid.UUID | None] = _user()  # strategy "direct"
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    max_wait_s: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("300"))
    max_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("20"))
    overflow_queue_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # {"timezone": "Asia/Kolkata", "days": ["mon",...], "start": "09:00", "end": "18:00"} or {} = always open
    business_hours: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    greeting: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
        server_default="Thank you for calling. Please hold for the next available agent.",
    )
    closed_message: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
        server_default="We are closed right now. Please call again during business hours.",
    )
    # Approved talking points shown to agents on calls from this queue.
    script: Mapped[str] = mapped_column(String(4000), nullable=False, server_default="")
    # Inbound numbers routed here (telephony_numbers ids).
    number_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # inherit (workspace policy) | off | all
    recording: Mapped[str] = mapped_column(String(8), nullable=False, server_default="inherit")
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    rr_cursor: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True)
    )  # last agent offered (round robin)


class CallCenterQueueEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_queue_entries"
    __table_args__ = (
        _tfk(["tenant_id", "queue_id"], "callcenter_queues", "fk_callcenter_entries_queue"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_callcenter_entries_call"),
        CheckConstraint(_in("status", ENTRY_STATUSES), name="status_valid"),
        Index("ix_callcenter_entries_open", "tenant_id", "queue_id", "status", "entered_at"),
        # One open entry per call (no duplicate routing).
        Index(
            "uq_callcenter_entries_call_open",
            "tenant_id",
            "call_id",
            unique=True,
            postgresql_where=text("status IN ('waiting', 'offered')"),
        ),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    queue_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("5"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="waiting")
    entered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    offered_to: Mapped[uuid.UUID | None] = _user()
    offer_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declined_by: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    assigned_to: Mapped[uuid.UUID | None] = _user()
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(64))
    transfers: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class CallCenterDispositionCode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_disposition_codes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_callcenter_disposition_code"),
        CheckConstraint(_in("category", DISPOSITION_CATEGORIES), name="category_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    requires_note: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    requires_follow_up: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    terminal_for_campaign: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("100"))


class CallCenterWrapup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_wrapups"
    __table_args__ = (
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_callcenter_wrapups_call"),
        UniqueConstraint("tenant_id", "call_id", name="uq_callcenter_wrapup_call"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent_user_id: Mapped[uuid.UUID | None] = _user()
    disposition_code_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("callcenter_disposition_codes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(2000))
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CallCenterTransfer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_transfers"
    __table_args__ = (
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_callcenter_transfers_call"),
        CheckConstraint(
            _in("status", ("requested", "consulting", "completed", "cancelled", "failed")),
            name="status_valid",
        ),
        CheckConstraint(_in("target_type", ("agent", "queue", "number")), name="target_valid"),
        CheckConstraint(_in("transfer_type", ("blind", "consult")), name="type_valid"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    transfer_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="blind")
    source_user_id: Mapped[uuid.UUID | None] = _user()
    target_type: Mapped[str] = mapped_column(String(8), nullable=False)
    target_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    # requested → (consulting) → completed | cancelled | failed
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="requested")
    error: Mapped[str | None] = mapped_column(String(300))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


CONFERENCE_STATUSES = ("pending", "active", "ended")
PARTICIPANT_ROLES = ("customer", "agent", "consult", "supervisor")
PARTICIPANT_STATUSES = ("connecting", "joined", "left", "failed")
MONITOR_MODES = ("listen", "whisper", "barge")
RECORDING_STATUSES = ("in_progress", "completed", "failed", "deleted")


class CallCenterConference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One provider conference room per connected human call (ADR-1501 amendment):
    the caller and agent are participants, which enables hold, consult, 3-way calls,
    supervisor monitoring and recording."""

    __tablename__ = "callcenter_conferences"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_callcenter_conferences_tenant_id_id"),
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_callcenter_conferences_call"),
        CheckConstraint(_in("status", CONFERENCE_STATUSES), name="status_valid"),
        UniqueConstraint("name", name="uq_callcenter_conferences_name"),
        Index("ix_callcenter_conferences_call", "tenant_id", "call_id"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    conference_sid: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="pending")
    customer_held: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    recording: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CallCenterParticipant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "callcenter_participants"
    __table_args__ = (
        _tfk(
            ["tenant_id", "conference_id"],
            "callcenter_conferences",
            "fk_callcenter_participants_conference",
        ),
        CheckConstraint(_in("role", PARTICIPANT_ROLES), name="role_valid"),
        CheckConstraint(_in("status", PARTICIPANT_STATUSES), name="status_valid"),
        CheckConstraint(
            f"monitor_mode IS NULL OR {_in('monitor_mode', MONITOR_MODES)}",
            name="monitor_mode_valid",
        ),
        Index("ix_callcenter_participants_sid", "provider_call_sid"),
        Index("ix_callcenter_participants_conf", "tenant_id", "conference_id", "status"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    conference_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(12), nullable=False)
    user_id: Mapped[uuid.UUID | None] = _user()
    # Masked number or "browser" — never the full external number.
    target: Mapped[str | None] = mapped_column(String(40))
    provider_call_sid: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="connecting")
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    held: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    monitor_mode: Mapped[str | None] = mapped_column(String(8))
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(40))


class CallCenterRecording(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Recording metadata. The audio stays at the provider; KVL streams it to permitted
    users through a short-lived signed link and deletes it after the retention period.
    `media_path` is provider-internal and is never returned by the API or logged."""

    __tablename__ = "callcenter_recordings"
    __table_args__ = (
        _tfk(["tenant_id", "call_id"], "telephony_calls", "fk_callcenter_recordings_call"),
        CheckConstraint(_in("status", RECORDING_STATUSES), name="status_valid"),
        UniqueConstraint("provider_id", "recording_sid", name="uq_callcenter_recordings_sid"),
        Index("ix_callcenter_recordings_call", "tenant_id", "call_id"),
    )
    tenant_id: Mapped[uuid.UUID] = _tenant()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    recording_sid: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="in_progress")
    duration_s: Mapped[int | None] = mapped_column(Integer)
    media_path: Mapped[str | None] = mapped_column(String(300))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CallCenterEvent(Base):
    """Append-only realtime feed (cursor = id). Payloads carry ids and states, no PII;
    `audience` limits who receives an event (a user id, or 'supervisors')."""

    __tablename__ = "callcenter_events"
    __table_args__ = (Index("ix_callcenter_events_cursor", "tenant_id", "id"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = _tenant()
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    audience: Mapped[str] = mapped_column(String(40), nullable=False, server_default="all")
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
