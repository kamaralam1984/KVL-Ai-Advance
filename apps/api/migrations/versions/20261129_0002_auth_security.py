"""Phase 2: users, sessions, email tokens, RBAC, security events, rate limits.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29

The role/permission seed below is a frozen snapshot of app/core/permissions.py at
the time of writing (migrations must not import mutable application code).
Catalog changes ship as new migrations; a test fails if code and DB drift.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

PERMISSIONS = {
    "dashboard.read": "View the Control Center dashboard.",
    "users.read": "View user accounts.",
    "users.manage": "Create, update and disable user accounts.",
    "roles.manage": "Assign and remove roles for other users.",
    "settings.read": "View application settings.",
    "settings.manage": "Change application settings.",
    "security.events.read": "View the security event log for all users.",
    "security.sessions.manage": "Revoke other users' sessions.",
}
_ALL = list(PERMISSIONS)
ROLES = {
    "owner": ("Full control. Only an owner can grant or remove the owner role.", _ALL),
    "admin": ("Administers users, roles, settings and security.", _ALL),
    "manager": (
        "Supervises teams and reads settings.",
        ["dashboard.read", "users.read", "settings.read"],
    ),
    "agent": ("Works calls and leads (capabilities arrive in later phases).", ["dashboard.read"]),
    "viewer": ("Read-only access to the dashboard.", ["dashboard.read"]),
}


def _uuid_pk() -> sa.Column[object]:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _ts(name: str, *, nullable: bool = False, default: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def upgrade() -> None:
    op.create_table(
        "users",
        _uuid_pk(),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        _ts("email_verified_at", nullable=True),
        _ts("password_changed_at", nullable=True),
        _ts("last_login_at", nullable=True),
        _ts("created_at", default=True),
        _ts("updated_at", default=True),
        sa.CheckConstraint("email = lower(email)", name="email_lowercase"),
        sa.CheckConstraint("status IN ('active', 'disabled')", name="status_valid"),
        sa.UniqueConstraint("email"),
    )

    op.create_table(
        "user_sessions",
        _uuid_pk(),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(64), nullable=False),
        _ts("created_at", default=True),
        _ts("last_seen_at"),
        _ts("expires_at"),
        _ts("revoked_at", nullable=True),
        sa.Column("revoke_reason", sa.String(32)),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("user_agent", sa.String(256)),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])

    op.create_table(
        "auth_tokens",
        _uuid_pk(),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        _ts("created_at", default=True),
        _ts("expires_at"),
        _ts("used_at", nullable=True),
        sa.CheckConstraint(
            "purpose IN ('email_verification', 'password_reset')", name="purpose_valid"
        ),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_auth_tokens_user_id_purpose", "auth_tokens", ["user_id", "purpose"])

    op.create_table(
        "roles",
        _uuid_pk(),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        _ts("created_at", default=True),
        _ts("updated_at", default=True),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "permissions",
        _uuid_pk(),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        _ts("created_at", default=True),
        sa.UniqueConstraint("key"),
    )
    op.create_table(
        "role_permissions",
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "permission_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("permissions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_table(
        "user_roles",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("roles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "granted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        _ts("created_at", default=True),
    )

    op.create_table(
        "security_events",
        _uuid_pk(),
        _ts("created_at", default=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("user_agent", sa.String(256)),
        sa.Column("request_id", sa.String(128)),
        sa.Column(
            "details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.CheckConstraint("outcome IN ('success', 'failure')", name="outcome_valid"),
    )
    op.create_index("ix_security_events_created_at", "security_events", ["created_at"])
    op.create_index("ix_security_events_event_type", "security_events", ["event_type"])
    op.create_index("ix_security_events_user_id", "security_events", ["user_id"])

    op.create_table(
        "rate_limit_buckets",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("window_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        _ts("expires_at"),
    )
    op.create_index("ix_rate_limit_buckets_expires_at", "rate_limit_buckets", ["expires_at"])

    # ---- Seed the reviewed permission catalog and initial roles ----
    conn = op.get_bind()
    for key, description in PERMISSIONS.items():
        conn.execute(
            sa.text("INSERT INTO permissions (key, description) VALUES (:k, :d)"),
            {"k": key, "d": description},
        )
    for name, (description, perms) in ROLES.items():
        conn.execute(
            sa.text("INSERT INTO roles (name, description) VALUES (:n, :d)"),
            {"n": name, "d": description},
        )
        for key in perms:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :n AND p.key = :k"
                ),
                {"n": name, "k": key},
            )
    conn.execute(
        sa.text("INSERT INTO app_metadata (key, value) VALUES ('schema_auth', CAST(:v AS jsonb))"),
        {"v": '{"phase": 2, "description": "Authentication & security foundation"}'},
    )


def downgrade() -> None:
    op.execute("DELETE FROM app_metadata WHERE key = 'schema_auth'")
    op.drop_index("ix_rate_limit_buckets_expires_at", table_name="rate_limit_buckets")
    op.drop_table("rate_limit_buckets")
    op.drop_index("ix_security_events_user_id", table_name="security_events")
    op.drop_index("ix_security_events_event_type", table_name="security_events")
    op.drop_index("ix_security_events_created_at", table_name="security_events")
    op.drop_table("security_events")
    op.drop_table("user_roles")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
    op.drop_index("ix_auth_tokens_user_id_purpose", table_name="auth_tokens")
    op.drop_table("auth_tokens")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_table("users")
