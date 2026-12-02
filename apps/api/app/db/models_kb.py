"""Phase 9 — knowledge base (ADR-901): collections, documents, versions, chunks, jobs
and ingestion events. All tables are tenant-owned with RLS. Original files live in the
storage adapter (never in the database); chunks carry text, a generated `tsvector`
(simple config: language-neutral, safe for Devanagari) and an optional embedding."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Final

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models_crm import _in

EMBEDDING_DIMENSION: Final = 1024
COLLECTION_STATUSES = ("active", "archived")
COLLECTION_ACCESS = ("all_members", "restricted")
SOURCE_TYPES = ("pdf", "docx", "txt", "markdown", "csv", "html", "text")
DOCUMENT_STATUSES = (
    "queued",
    "extracting",
    "normalizing",
    "chunking",
    "embedding",
    "indexing",
    "ready",
    "failed",
    "cancelled",
    "stale",
)
VERSION_STATUSES = ("processing", "ready", "failed", "cancelled", "superseded")
JOB_TYPES = ("ingest", "reprocess", "delete")
JOB_STATUSES = ("queued", "running", "succeeded", "failed", "dead", "cancelled")


def _tfk(
    cols: list[str], target: str, name: str, ondelete: str = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", *cols], [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete, name=name
    )


class KbCollection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "kb_collections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_kb_collections_tenant_id_id"),
        CheckConstraint(_in("status", COLLECTION_STATUSES), name="status_valid"),
        CheckConstraint(_in("access", COLLECTION_ACCESS), name="access_valid"),
        Index(
            "uq_kb_collections_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    purpose: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    access: Mapped[str] = mapped_column(String(16), nullable=False, server_default="all_members")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbCollectionMember(UUIDPrimaryKeyMixin, Base):
    """Who may use a `restricted` collection (besides kb.manage holders)."""

    __tablename__ = "kb_collection_members"
    __table_args__ = (
        _tfk(["collection_id"], "kb_collections", "fk_kb_collection_members_collection"),
        UniqueConstraint("tenant_id", "collection_id", "user_id", name="uq_kb_collection_members"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    collection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class KbDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "kb_documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_kb_documents_tenant_id_id"),
        _tfk(["collection_id"], "kb_collections", "fk_kb_documents_collection", "RESTRICT"),
        CheckConstraint(_in("source_type", SOURCE_TYPES), name="source_type_valid"),
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status_valid"),
        CheckConstraint("priority BETWEEN 0 AND 100", name="priority_valid"),
        Index("ix_kb_documents_collection", "tenant_id", "collection_id", "status"),
        Index("ix_kb_documents_hash", "tenant_id", "content_hash"),
        Index("ix_kb_documents_updated", "tenant_id", "updated_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    collection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_name: Mapped[str | None] = mapped_column(String(255))  # original filename
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha-256 hex
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    language: Mapped[str | None] = mapped_column(String(16))
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default=text("'{}'::varchar[]")
    )
    # Higher wins when sources conflict (explicit, configurable; spec §3.12).
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("50"))
    review_by: Mapped[date | None] = mapped_column(Date)  # freshness / expiry review date
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    safe_error: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbDocumentVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "kb_document_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_kb_document_versions_tenant_id_id"),
        _tfk(["document_id"], "kb_documents", "fk_kb_document_versions_document"),
        UniqueConstraint(
            "tenant_id", "document_id", "version_number", name="uq_kb_document_version_no"
        ),
        CheckConstraint(_in("status", VERSION_STATUSES), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(100))
    # Pages/rows/characters, warnings (e.g. "no text on page 3"), extractor version.
    extraction: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    processing_version: Mapped[str | None] = mapped_column(String(40))  # extractor+chunker
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="processing")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KbChunk(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "kb_chunks"
    __table_args__ = (
        _tfk(["version_id"], "kb_document_versions", "fk_kb_chunks_version"),
        UniqueConstraint("tenant_id", "version_id", "chunk_index", name="uq_kb_chunks_index"),
        Index("ix_kb_chunks_scope", "tenant_id", "collection_id", "document_id"),
        Index("ix_kb_chunks_tsv", "tsv", postgresql_using="gin"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    collection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    # Attribute `content` (column "text"): a class attribute named `text` would shadow
    # sqlalchemy.text() used by the defaults below.
    content: Mapped[str] = mapped_column("text", Text, nullable=False)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple'::regconfig, text)", persisted=True)
    )
    token_estimate: Mapped[int] = mapped_column(Integer, nullable=False)
    # page / section / heading / row anchors, as reliable as the extractor allows
    anchors: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSION))
    embedding_model: Mapped[str | None] = mapped_column(String(64))
    embedding_dimension: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class KbJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "kb_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_kb_jobs_tenant_id_id"),
        CheckConstraint(_in("job_type", JOB_TYPES), name="job_type_valid"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status_valid"),
        Index("ix_kb_jobs_claim", "status", "run_after"),
        Index("ix_kb_jobs_document", "tenant_id", "document_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_type: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="queued")
    stage: Mapped[str | None] = mapped_column(String(16))
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("3"))
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    error_code: Mapped[str | None] = mapped_column(String(48))
    safe_error: Mapped[str | None] = mapped_column(String(300))
    stage_timestamps: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class KbIngestionEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "kb_ingestion_events"
    __table_args__ = (
        _tfk(["job_id"], "kb_jobs", "fk_kb_ingestion_events_job"),
        Index("ix_kb_ingestion_events_job", "tenant_id", "job_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
