"""Phase 5 — CRM & lead management (ADR-501..503).

Every table is tenant-owned: `tenant_id` + RLS (migration 0004). Child tables use
composite foreign keys `(tenant_id, lead_id) -> leads(tenant_id, id)` so a row can
never reference another tenant's lead, even through a bug.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

LEAD_STATUSES = (
    "new",
    "contacted",
    "interested",
    "follow_up",
    "qualified",
    "appointment_pending",
    "converted",
    "not_interested",
)
LEAD_SOURCES = ("manual", "import", "website", "referral", "event", "partner", "other")
CONSENT_STATUSES = ("unknown", "granted", "denied", "withdrawn")
PRIORITIES = ("low", "normal", "high")
FIELD_TYPES = ("text", "number", "date", "boolean", "select", "multi_select")
TAG_COLORS = ("slate", "blue", "teal", "green", "amber", "red", "violet", "pink")
IMPORT_STATUSES = ("uploaded", "running", "completed", "failed")

ELIGIBILITY_SQL = (
    "CASE WHEN do_not_contact OR consent_status IN ('denied', 'withdrawn') THEN 'restricted' "
    "WHEN consent_status = 'granted' THEN 'eligible' ELSE 'unknown' END"
)
SEARCH_SQL = (
    "lower(coalesce(first_name, '') || ' ' || coalesce(last_name, '') || ' ' || "
    "coalesce(display_name, '') || ' ' || coalesce(email, '') || ' ' || "
    "coalesce(company_name, '') || ' ' || coalesce(phone_e164, ''))"
)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def _tenant_fk(cols: list[str], target: str, refcols: list[str], name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        cols, [f"{target}.{c}" for c in refcols], ondelete="CASCADE", name=name
    )


class Lead(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One person record: a lead becomes a customer via status `converted` (ADR-501)."""

    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_leads_tenant_id_id"),
        CheckConstraint(_in("status", LEAD_STATUSES), name="status_valid"),
        CheckConstraint(_in("source", LEAD_SOURCES), name="source_valid"),
        CheckConstraint(_in("consent_status", CONSENT_STATUSES), name="consent_valid"),
        CheckConstraint(
            f"priority IS NULL OR {_in('priority', PRIORITIES)}", name="priority_valid"
        ),
        CheckConstraint("email IS NULL OR email = lower(email)", name="email_lowercase"),
        CheckConstraint(
            "coalesce(first_name, last_name, display_name, email, phone_e164, company_name) "
            "IS NOT NULL",
            name="has_identity",
        ),
        Index("ix_leads_tenant_created", "tenant_id", "created_at", "id"),
        Index("ix_leads_tenant_status", "tenant_id", "status"),
        Index("ix_leads_tenant_assignee", "tenant_id", "assigned_user_id"),
        Index("ix_leads_tenant_phone", "tenant_id", "phone_e164"),
        Index("ix_leads_tenant_email", "tenant_id", "email"),
        Index("ix_leads_tenant_next_action", "tenant_id", "next_action_at"),
        Index(
            "ix_leads_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    display_name: Mapped[str | None] = mapped_column(String(200))
    phone_e164: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(320))
    company_name: Mapped[str | None] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(150))
    website: Mapped[str | None] = mapped_column(String(300))
    address: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual", server_default="manual"
    )
    source_detail: Mapped[str | None] = mapped_column(String(200))
    preferred_language: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="new", server_default="new"
    )
    priority: Mapped[str | None] = mapped_column(String(8))
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    consent_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unknown", server_default="unknown"
    )
    consent_source: Mapped[str | None] = mapped_column(String(200))
    consent_scope: Mapped[str | None] = mapped_column(String(100))
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    do_not_contact: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    dnc_reason: Mapped[str | None] = mapped_column(String(200))
    dnc_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contact_eligibility: Mapped[str] = mapped_column(
        String(16), Computed(ELIGIBILITY_SQL, persisted=True)
    )
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_action_note: Mapped[str | None] = mapped_column(String(200))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    search_text: Mapped[str] = mapped_column(Text, Computed(SEARCH_SQL, persisted=True))


class LeadTag(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "lead_tags"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_lead_tags_tenant_id_id"),
        Index("uq_lead_tags_tenant_name", "tenant_id", text("lower(name)"), unique=True),
        CheckConstraint(_in("color_key", TAG_COLORS), name="color_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    color_key: Mapped[str] = mapped_column(
        String(16), nullable=False, default="slate", server_default="slate"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LeadTagAssignment(Base):
    __tablename__ = "lead_tag_assignments"
    __table_args__ = (
        _tenant_fk(
            ["tenant_id", "lead_id"], "leads", ["tenant_id", "id"], "fk_lead_tag_assignments_lead"
        ),
        _tenant_fk(
            ["tenant_id", "tag_id"], "lead_tags", ["tenant_id", "id"], "fk_lead_tag_assignments_tag"
        ),
        Index("ix_lead_tag_assignments_tag", "tenant_id", "tag_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LeadCustomFieldDefinition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "lead_custom_field_definitions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_lead_custom_field_definitions_tenant_id_id"),
        UniqueConstraint(
            "tenant_id", "field_key", name="uq_lead_custom_field_definitions_tenant_key"
        ),
        CheckConstraint(_in("field_type", FIELD_TYPES), name="type_valid"),
        CheckConstraint("field_key ~ '^[a-z][a-z0-9_]{1,47}$'", name="key_format"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    field_key: Mapped[str] = mapped_column(String(48), nullable=False)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    field_type: Mapped[str] = mapped_column(String(16), nullable=False)
    options: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class LeadCustomFieldValue(Base):
    __tablename__ = "lead_custom_field_values"
    __table_args__ = (
        _tenant_fk(
            ["tenant_id", "lead_id"],
            "leads",
            ["tenant_id", "id"],
            "fk_lead_custom_field_values_lead",
        ),
        _tenant_fk(
            ["tenant_id", "field_id"],
            "lead_custom_field_definitions",
            ["tenant_id", "id"],
            "fk_lead_custom_field_values_field",
        ),
        Index("ix_lead_custom_field_values_field", "tenant_id", "field_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    field_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class LeadNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "lead_notes"
    __table_args__ = (
        _tenant_fk(["tenant_id", "lead_id"], "leads", ["tenant_id", "id"], "fk_lead_notes_lead"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 5000", name="body_length"),
        Index("ix_lead_notes_lead", "tenant_id", "lead_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)


class LeadActivityEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "lead_activity_events"
    __table_args__ = (
        _tenant_fk(
            ["tenant_id", "lead_id"], "leads", ["tenant_id", "id"], "fk_lead_activity_events_lead"
        ),
        Index("ix_lead_activity_events_lead", "tenant_id", "lead_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LeadImportJob(UUIDPrimaryKeyMixin, Base):
    """Parsed rows live in `rows` only until the import runs (no files on disk)."""

    __tablename__ = "lead_import_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_lead_import_jobs_tenant_id_id"),
        CheckConstraint(_in("status", IMPORT_STATUSES), name="status_valid"),
        Index("ix_lead_import_jobs_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    file_name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="uploaded", server_default="uploaded"
    )
    headers: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    rows: Mapped[list[list[str]] | None] = mapped_column(JSONB)
    mapping: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    duplicate_policy: Mapped[str | None] = mapped_column(String(16))
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    invalid_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    duplicate_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    created_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    updated_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    skipped_rows: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    error_message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LeadImportRowError(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "lead_import_row_errors"
    __table_args__ = (
        _tenant_fk(
            ["tenant_id", "import_job_id"],
            "lead_import_jobs",
            ["tenant_id", "id"],
            "fk_lead_import_row_errors_job",
        ),
        Index("ix_lead_import_row_errors_job", "tenant_id", "import_job_id", "row_number"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    import_job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    error_code: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str] = mapped_column(String(300), nullable=False)
    safe_row_context: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
