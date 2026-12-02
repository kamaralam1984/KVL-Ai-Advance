"""Phase 11 — Voice Design Studio (ADR-1101).

- `voice_catalog_entries` / `voice_catalog_refreshes`: platform-wide cache of the
  provider's *premade* voice catalogue (public provider metadata, no tenant data, so no
  RLS). Refreshed on demand with a TTL.
- `voice_studio_settings`: per-workspace provider enablement and allowed models
  (secrets stay in server settings, referenced by name only).
- `voice_favorites`: per-user favourite voices.
- `voice_profiles` / `voice_profile_versions`: one editable draft per profile
  (optimistic revision) and immutable published versions (a DB trigger rejects UPDATE).
- `voice_preview_jobs`: preview usage records for quotas and diagnostics. Never the
  preview text or audio.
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

PROFILE_STATUSES = ("draft", "published", "disabled", "archived")
PREVIEW_STATUSES = ("succeeded", "failed", "cancelled")


class VoiceCatalogEntry(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "voice_catalog_entries"
    __table_args__ = (
        UniqueConstraint("provider_key", "voice_id", name="uq_voice_catalog_voice"),
        CheckConstraint(_in("status", ("available", "removed")), name="status_valid"),
    )

    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    voice_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="available")
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Own-voice models (ADR-1103) belong to one workspace; NULL = platform-wide voice.
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )


class VoiceCatalogRefresh(Base):
    __tablename__ = "voice_catalog_refreshes"

    provider_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40))
    voice_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class VoiceStudioSettings(TimestampMixin, Base):
    __tablename__ = "voice_studio_settings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider_key", name="uq_voice_studio_settings"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    allowed_models: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    default_model: Mapped[str | None] = mapped_column(String(64))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class VoiceFavorite(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "voice_favorites"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "user_id", "provider_key", "voice_id", name="uq_voice_favorite"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    voice_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class VoiceProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "voice_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_voice_profiles_tenant_id_id"),
        CheckConstraint(_in("status", PROFILE_STATUSES), name="status_valid"),
        Index(
            "uq_voice_profiles_name",
            "tenant_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("status <> 'archived'"),
        ),
        Index("ix_voice_profiles_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    draft_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    validation_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validated_revision: Mapped[int | None] = mapped_column(Integer)
    published_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VoiceProfileVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "voice_profile_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_voice_profile_versions_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "profile_id"],
            ["voice_profiles.tenant_id", "voice_profiles.id"],
            ondelete="CASCADE",
            name="fk_voice_profile_versions_profile",
        ),
        UniqueConstraint(
            "tenant_id", "profile_id", "version_number", name="uq_voice_profile_version_no"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    capability_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    validation_report: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    change_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    source_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class VoicePreviewJob(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "voice_preview_jobs"
    __table_args__ = (
        CheckConstraint(_in("status", PREVIEW_STATUSES), name="status_valid"),
        Index("ix_voice_preview_jobs_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    provider_key: Mapped[str] = mapped_column(String(32), nullable=False)
    model_key: Mapped[str] = mapped_column(String(64), nullable=False)
    voice_id: Mapped[str] = mapped_column(String(64), nullable=False)
    output: Mapped[str] = mapped_column(String(16), nullable=False)  # telephone | studio
    characters: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    audio_bytes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
