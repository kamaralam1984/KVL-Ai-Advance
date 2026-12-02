"""ORM models: foundation metadata (Phase 1) and identity/security (Phase 2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class AppMetadata(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Non-secret key/value application metadata (e.g. foundation schema marker).

    Never store credentials or secrets here.
    """

    __tablename__ = "app_metadata"

    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


# ---------------------------------------------------------------------------
# Phase 2 — identity, sessions, authorization and security events (ADR-201..204)
# ---------------------------------------------------------------------------

USER_STATUSES = ("active", "disabled")
TOKEN_PURPOSES = ("email_verification", "password_reset")


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Application-managed user identity. Email is stored lower-cased."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("status IN ('active', 'disabled')", name="status_valid"),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Argon2id PHC string. Never logged, never serialised.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(UUIDPrimaryKeyMixin, Base):
    """Server-side session. Only SHA-256 hashes of the cookie tokens are stored."""

    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(32))
    # Phase 20: set when the second factor was verified for this session (platform tools need it).
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    # Server-side active workspace (ADR-302). Re-validated on every request.
    active_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="SET NULL")
    )


class AuthToken(UUIDPrimaryKeyMixin, Base):
    """Single-use, expiring email token (verification / password reset). Hash only."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('email_verification', 'password_reset')", name="purpose_valid"
        ),
        Index("ix_auth_tokens_user_id_purpose", "user_id", "purpose"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Permission(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "permissions"
    __table_args__ = (CheckConstraint("scope IN ('platform', 'tenant')", name="scope_valid"),)

    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    # platform = operator permissions (roles/user_roles); tenant = workspace permissions.
    scope: Mapped[str] = mapped_column(
        String(16), nullable=False, default="platform", server_default="platform"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class UserRole(Base):
    """Platform role assignment (operators). Workspace roles live in tenant_memberships."""

    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SecurityEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only security audit record. Never contains passwords, tokens or links."""

    __tablename__ = "security_events"
    __table_args__ = (CheckConstraint("outcome IN ('success', 'failure')", name="outcome_valid"),)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    request_id: Mapped[str | None] = mapped_column(String(128))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )


class RateLimitBucket(Base):
    """Fixed-window counter shared by all API instances. Keys contain hashes only."""

    __tablename__ = "rate_limit_buckets"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


# ---------------------------------------------------------------------------
# Phase 3 — multi-tenancy (ADR-301..305). Tables below are protected by
# PostgreSQL row-level security (migration 0003); see docs/architecture/tenant-isolation.md.
# ---------------------------------------------------------------------------

TENANT_STATUSES = ("active", "suspended", "archived")
MEMBERSHIP_STATUSES = ("active", "suspended", "removed")
INVITATION_STATUSES = ("pending", "accepted", "revoked")


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A workspace (business/organization). `settings` holds validated, non-secret values."""

    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended', 'archived')", name="status_valid"),
        CheckConstraint("slug ~ '^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$'", name="slug_format"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    slug: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    status_reason: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantRole(UUIDPrimaryKeyMixin, Base):
    """Workspace role. System roles have tenant_id NULL; custom roles are reserved."""

    __tablename__ = "tenant_roles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "key", name="uq_tenant_roles_tenant_id_key"),
        Index(
            "uq_tenant_roles_system_key",
            "key",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE")
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_system_role: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TenantRolePermission(Base):
    __tablename__ = "tenant_role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_key: Mapped[str] = mapped_column(
        String(128), ForeignKey("permissions.key", ondelete="CASCADE"), primary_key=True
    )


class TenantMembership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User <-> tenant link. One row per (tenant, user); lifecycle via `status`."""

    __tablename__ = "tenant_memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_tenant_memberships_tenant_id_user_id"),
        CheckConstraint("status IN ('active', 'suspended', 'removed')", name="status_valid"),
        Index("ix_tenant_memberships_user_id", "user_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_roles.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantInvitation(UUIDPrimaryKeyMixin, Base):
    """Email invitation. Only the SHA-256 of the token is stored."""

    __tablename__ = "tenant_invitations"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="status_valid"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        Index("ix_tenant_invitations_tenant_id_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_roles.id", ondelete="RESTRICT"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantAuditEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only workspace audit record (the app DB role cannot UPDATE/DELETE)."""

    __tablename__ = "tenant_audit_events"
    __table_args__ = (
        Index("ix_tenant_audit_events_tenant_id_created_at", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(64))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    details: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    request_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


from app.db.models_agents import *  # noqa: E402,F403  (register Phase 10 tables on the metadata)
from app.db.models_analytics import *  # noqa: E402,F403  (register Phase 18 tables on the metadata)
from app.db.models_billing import *  # noqa: E402,F403  (register Phase 19 tables on the metadata)
from app.db.models_callcenter import *  # noqa: E402,F403  (register Phase 15 tables on the metadata)
from app.db.models_campaigns import *  # noqa: E402,F403  (register Phase 13 tables on the metadata)
from app.db.models_crm import *  # noqa: E402,F403  (register Phase 5 tables on the metadata)
from app.db.models_dialer import *  # noqa: E402,F403  (register Phase 7 tables on the metadata)
from app.db.models_execution import *  # noqa: E402,F403  (register Phase 14 tables on the metadata)
from app.db.models_intelligence import *  # noqa: E402,F403  (register Phase 16 tables on the metadata)
from app.db.models_kb import *  # noqa: E402,F403  (register Phase 9 tables on the metadata)
from app.db.models_ops import *  # noqa: E402,F403  (register Phase 20 tables on the metadata)
from app.db.models_telephony import *  # noqa: E402,F403  (register Phase 6 tables on the metadata)
from app.db.models_testing import *  # noqa: E402,F403  (register Phase 12 tables on the metadata)
from app.db.models_voice import *  # noqa: E402,F403  (register Phase 8 tables on the metadata)
from app.db.models_voice_clone import *  # noqa: E402,F403  (register own-voice studio tables)
from app.db.models_voice_studio import *  # noqa: E402,F403  (register Phase 11 tables on the metadata)
from app.db.models_workflows import *  # noqa: E402,F403  (register Phase 17 tables on the metadata)


class UserUiPreferences(TimestampMixin, Base):
    """Per-user interface layout (panel order/visibility, sidebar width).

    Cosmetic only: it never grants access. Modules the user cannot open stay hidden or
    disabled regardless of what is stored here; the server enforces every permission.
    """

    __tablename__ = "user_ui_preferences"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(preferences) = 'object' AND pg_column_size(preferences) <= 16384",
            name="preferences_shape",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    preferences: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
