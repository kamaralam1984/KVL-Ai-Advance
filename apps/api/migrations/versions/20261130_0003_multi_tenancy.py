"""Phase 3: tenants, memberships, tenant roles, invitations, tenant audit, RLS.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30

Also:
- converts the Phase 2 global roles into *platform* roles (ADR-303 §separation);
- creates the restricted runtime role `kvl_app` (NOLOGIN, NOSUPERUSER, NOBYPASSRLS)
  that the API switches to on every connection, so row-level security applies;
- enables RLS with tenant policies on every tenant-owned table.

Catalog seeds are frozen snapshots of app/core/permissions.py (drift is tested).
The role `kvl_app` is cluster-wide and is NOT dropped on downgrade (other
databases in the cluster, e.g. the test DB, may use it).
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

APP_ROLE = "kvl_app"

PLATFORM_NEW = {
    "tenants.read": "List workspaces and their status (metadata only, never workspace data).",
    "tenants.manage": "Suspend or reactivate workspaces (reason required, audited).",
}
PLATFORM_UPDATED = {
    "users.read": "View user accounts across the platform.",
    "roles.manage": "Assign and remove platform roles.",
    "security.events.read": "View the platform security event log.",
}
PLATFORM_REMOVED = ["dashboard.read", "settings.read", "settings.manage"]

TENANT_PERMISSIONS = {
    "tenant.read": "View the workspace and use it as the active workspace.",
    "dashboard.read": "View the workspace Control Center.",
    "tenant.settings.read": "View workspace settings.",
    "tenant.settings.manage": "Change workspace name, slug, time zone and locale.",
    "tenant.members.read": "View workspace members.",
    "tenant.members.invite": "Invite people and revoke pending invitations.",
    "tenant.members.manage": "Change member roles, suspend, reactivate and remove members.",
    "tenant.roles.read": "View workspace roles and their permissions.",
    "tenant.audit.read": "View the workspace audit log.",
    "tenant.transfer_ownership": "Transfer workspace ownership.",
    "tenant.delete": "Archive the workspace.",
}
_T_ALL = list(TENANT_PERMISSIONS)
_T_READ = ["tenant.read", "dashboard.read"]
TENANT_ROLES = {
    "owner": (
        "Owner",
        "Full control of the workspace, including ownership transfer and archiving.",
        _T_ALL,
    ),
    "admin": (
        "Admin",
        "Manages settings, members and invitations. Cannot manage owners.",
        [p for p in _T_ALL if p not in ("tenant.transfer_ownership", "tenant.delete")],
    ),
    "manager": (
        "Manager",
        "Supervises operations; reads settings, members and roles.",
        [*_T_READ, "tenant.settings.read", "tenant.members.read", "tenant.roles.read"],
    ),
    "agent": (
        "Agent",
        "Works assigned calls and leads (capabilities arrive in later phases).",
        [*_T_READ, "tenant.members.read"],
    ),
    "viewer": ("Viewer", "Read-only access to the workspace.", _T_READ),
}

# RLS helper functions: read transaction-local settings set by the API (app/db/session.py).
FUNCTIONS = """
CREATE FUNCTION kvl_current_user_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
CREATE FUNCTION kvl_current_tenant_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid $$;
CREATE FUNCTION kvl_current_invite_hash() RETURNS text LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.invite_token_hash', true), '') $$;
CREATE FUNCTION kvl_platform_access() RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT coalesce(current_setting('app.platform_access', true), '') = 'on' $$;
-- Slug availability must see every tenant; exposes only a boolean.
CREATE FUNCTION kvl_tenant_slug_available(candidate text) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
  $$ SELECT NOT EXISTS (SELECT 1 FROM tenants WHERE slug = lower(candidate)) $$;
"""

POLICIES = """
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenants_select ON tenants FOR SELECT USING (
  id = kvl_current_tenant_id()
  OR kvl_platform_access()
  OR EXISTS (SELECT 1 FROM tenant_memberships m
             WHERE m.tenant_id = tenants.id AND m.user_id = kvl_current_user_id())
  OR EXISTS (SELECT 1 FROM tenant_invitations i
             WHERE i.tenant_id = tenants.id AND i.token_hash = kvl_current_invite_hash())
);
CREATE POLICY tenants_insert ON tenants FOR INSERT
  WITH CHECK (created_by_user_id = kvl_current_user_id());
CREATE POLICY tenants_update ON tenants FOR UPDATE
  USING (id = kvl_current_tenant_id()) WITH CHECK (id = kvl_current_tenant_id());

ALTER TABLE tenant_memberships ENABLE ROW LEVEL SECURITY;
CREATE POLICY memberships_select ON tenant_memberships FOR SELECT USING (
  tenant_id = kvl_current_tenant_id() OR user_id = kvl_current_user_id() OR kvl_platform_access()
);
CREATE POLICY memberships_insert ON tenant_memberships FOR INSERT
  WITH CHECK (tenant_id = kvl_current_tenant_id());
CREATE POLICY memberships_update ON tenant_memberships FOR UPDATE
  USING (tenant_id = kvl_current_tenant_id()) WITH CHECK (tenant_id = kvl_current_tenant_id());

ALTER TABLE tenant_roles ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_roles_select ON tenant_roles FOR SELECT
  USING (tenant_id IS NULL OR tenant_id = kvl_current_tenant_id());

ALTER TABLE tenant_invitations ENABLE ROW LEVEL SECURITY;
CREATE POLICY invitations_select ON tenant_invitations FOR SELECT USING (
  tenant_id = kvl_current_tenant_id() OR token_hash = kvl_current_invite_hash()
);
CREATE POLICY invitations_insert ON tenant_invitations FOR INSERT
  WITH CHECK (tenant_id = kvl_current_tenant_id());
CREATE POLICY invitations_update ON tenant_invitations FOR UPDATE
  USING (tenant_id = kvl_current_tenant_id()) WITH CHECK (tenant_id = kvl_current_tenant_id());

ALTER TABLE tenant_audit_events ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_audit_select ON tenant_audit_events FOR SELECT
  USING (tenant_id = kvl_current_tenant_id());
CREATE POLICY tenant_audit_insert ON tenant_audit_events FOR INSERT
  WITH CHECK (tenant_id = kvl_current_tenant_id());
"""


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


def _fk(name: str, target: str, ondelete: str, *, nullable: bool = False) -> sa.Column[object]:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey(target, ondelete=ondelete),
        nullable=nullable,
    )


def upgrade() -> None:
    conn = op.get_bind()

    # ---- 1. Permission scope + platform catalog conversion --------------------
    op.add_column(
        "permissions", sa.Column("scope", sa.String(16), nullable=False, server_default="platform")
    )
    op.create_check_constraint("scope_valid", "permissions", "scope IN ('platform', 'tenant')")
    conn.execute(sa.text("DELETE FROM permissions WHERE key = ANY(:k)"), {"k": PLATFORM_REMOVED})
    for key, desc in PLATFORM_UPDATED.items():
        conn.execute(
            sa.text("UPDATE permissions SET description = :d WHERE key = :k"), {"k": key, "d": desc}
        )
    for key, desc in PLATFORM_NEW.items():
        conn.execute(
            sa.text("INSERT INTO permissions (key, description) VALUES (:k, :d)"),
            {"k": key, "d": desc},
        )

    conn.execute(sa.text("DELETE FROM roles WHERE name IN ('manager', 'agent', 'viewer')"))
    conn.execute(
        sa.text("UPDATE roles SET name = 'platform_owner', description = :d WHERE name = 'owner'"),
        {"d": "Full platform administration. Only a platform owner can grant this role."},
    )
    conn.execute(
        sa.text("UPDATE roles SET name = 'platform_admin', description = :d WHERE name = 'admin'"),
        {"d": "Platform operations, security and workspace status."},
    )
    conn.execute(
        sa.text("INSERT INTO roles (name, description) VALUES ('platform_support', :d)"),
        {"d": "Read-only platform support: users, security events and workspace status."},
    )
    grants = {
        "platform_owner": list(PLATFORM_NEW),
        "platform_admin": list(PLATFORM_NEW),
        "platform_support": ["users.read", "security.events.read", "tenants.read"],
    }
    for role, keys in grants.items():
        for key in keys:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :r AND p.key = :k"
                ),
                {"r": role, "k": key},
            )

    for key, desc in TENANT_PERMISSIONS.items():
        conn.execute(
            sa.text("INSERT INTO permissions (key, description, scope) VALUES (:k, :d, 'tenant')"),
            {"k": key, "d": desc},
        )

    # ---- 2. Tenant tables --------------------------------------------------------
    op.create_table(
        "tenants",
        _uuid_pk(),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("slug", sa.String(48), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("status_reason", sa.String(500)),
        _fk("created_by_user_id", "users.id", "SET NULL", nullable=True),
        sa.Column(
            "settings", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        _ts("deleted_at", nullable=True),
        _ts("created_at", default=True),
        _ts("updated_at", default=True),
        sa.CheckConstraint("status IN ('active', 'suspended', 'archived')", name="status_valid"),
        sa.CheckConstraint("slug ~ '^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$'", name="slug_format"),
        sa.UniqueConstraint("slug"),
    )
    op.create_table(
        "tenant_roles",
        _uuid_pk(),
        _fk("tenant_id", "tenants.id", "CASCADE", nullable=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_system_role", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _ts("created_at", default=True),
        sa.UniqueConstraint("tenant_id", "key", name="uq_tenant_roles_tenant_id_key"),
    )
    # System role keys are unique even though tenant_id is NULL (NULLs never collide in a UNIQUE).
    op.create_index(
        "uq_tenant_roles_system_key",
        "tenant_roles",
        ["key"],
        unique=True,
        postgresql_where=sa.text("tenant_id IS NULL"),
    )
    op.create_table(
        "tenant_role_permissions",
        sa.Column(
            "role_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenant_roles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "permission_key",
            sa.String(128),
            sa.ForeignKey("permissions.key", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_table(
        "tenant_memberships",
        _uuid_pk(),
        _fk("tenant_id", "tenants.id", "CASCADE"),
        _fk("user_id", "users.id", "CASCADE"),
        _fk("role_id", "tenant_roles.id", "RESTRICT"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        _ts("joined_at", nullable=True),
        _ts("created_at", default=True),
        _ts("updated_at", default=True),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_memberships_tenant_id_user_id"),
        sa.CheckConstraint("status IN ('active', 'suspended', 'removed')", name="status_valid"),
    )
    op.create_index("ix_tenant_memberships_user_id", "tenant_memberships", ["user_id"])
    op.create_table(
        "tenant_invitations",
        _uuid_pk(),
        _fk("tenant_id", "tenants.id", "CASCADE"),
        sa.Column("email", sa.String(320), nullable=False),
        _fk("role_id", "tenant_roles.id", "RESTRICT"),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        _ts("expires_at"),
        _fk("invited_by_user_id", "users.id", "SET NULL", nullable=True),
        _fk("accepted_by_user_id", "users.id", "SET NULL", nullable=True),
        _ts("created_at", default=True),
        _ts("responded_at", nullable=True),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'revoked')", name="status_valid"),
        sa.CheckConstraint("email = lower(email)", name="email_lowercase"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_tenant_invitations_tenant_id_status", "tenant_invitations", ["tenant_id", "status"]
    )
    op.create_table(
        "tenant_audit_events",
        _uuid_pk(),
        _fk("tenant_id", "tenants.id", "CASCADE"),
        _fk("actor_user_id", "users.id", "SET NULL", nullable=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64)),
        sa.Column("resource_id", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("request_id", sa.String(128)),
        _ts("created_at", default=True),
    )
    op.create_index(
        "ix_tenant_audit_events_tenant_id_created_at",
        "tenant_audit_events",
        ["tenant_id", "created_at"],
    )
    op.add_column("user_sessions", _fk("active_tenant_id", "tenants.id", "SET NULL", nullable=True))

    # ---- 3. Seed system tenant roles --------------------------------------------
    for key, (name, desc, perms) in TENANT_ROLES.items():
        conn.execute(
            sa.text("INSERT INTO tenant_roles (key, name, description) VALUES (:k, :n, :d)"),
            {"k": key, "n": name, "d": desc},
        )
        for perm in perms:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant_role_permissions (role_id, permission_key) "
                    "SELECT id, :p FROM tenant_roles WHERE key = :k AND tenant_id IS NULL"
                ),
                {"k": key, "p": perm},
            )

    # ---- 4. RLS: helper functions, runtime role, grants, policies ---------------
    op.execute(FUNCTIONS)
    op.execute(
        f"""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            CREATE ROLE {APP_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
          END IF;
        END $$;
        """
    )
    # Lets a non-superuser migration/login role `SET ROLE kvl_app` (superusers can anyway).
    op.execute(f"GRANT {APP_ROLE} TO CURRENT_USER")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {APP_ROLE}")
    # Audit trails are append-only for the application.
    op.execute(f"REVOKE UPDATE, DELETE ON security_events, tenant_audit_events FROM {APP_ROLE}")
    op.execute(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {APP_ROLE}")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(POLICIES)

    conn.execute(
        sa.text(
            "INSERT INTO app_metadata (key, value) VALUES ('schema_tenancy', CAST(:v AS jsonb))"
        ),
        {"v": json.dumps({"phase": 3, "description": "Multi-tenancy with row-level security"})},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM app_metadata WHERE key = 'schema_tenancy'"))
    # Policies reference other tables (tenants -> memberships/invitations): drop them first.
    policies = {
        "tenants": ("tenants_select", "tenants_insert", "tenants_update"),
        "tenant_memberships": ("memberships_select", "memberships_insert", "memberships_update"),
        "tenant_roles": ("tenant_roles_select",),
        "tenant_invitations": ("invitations_select", "invitations_insert", "invitations_update"),
        "tenant_audit_events": ("tenant_audit_select", "tenant_audit_insert"),
    }
    for table, names in policies.items():
        for name in names:
            op.execute(f"DROP POLICY IF EXISTS {name} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM {APP_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {APP_ROLE}")

    op.drop_column("user_sessions", "active_tenant_id")
    op.drop_table("tenant_audit_events")
    op.drop_table("tenant_invitations")
    op.drop_table("tenant_memberships")
    op.drop_table("tenant_role_permissions")
    op.drop_index("uq_tenant_roles_system_key", table_name="tenant_roles")
    op.drop_table("tenant_roles")
    op.drop_table("tenants")
    for fn in (
        "kvl_tenant_slug_available(text)",
        "kvl_platform_access()",
        "kvl_current_invite_hash()",
        "kvl_current_tenant_id()",
        "kvl_current_user_id()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
    op.execute(f"REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM {APP_ROLE}")

    # Restore the Phase 2 catalog shape (role assignments of removed roles are not restored).
    conn.execute(
        sa.text("DELETE FROM permissions WHERE scope = 'tenant' OR key = ANY(:k)"),
        {"k": list(PLATFORM_NEW)},
    )
    conn.execute(sa.text("DELETE FROM roles WHERE name = 'platform_support'"))
    conn.execute(sa.text("UPDATE roles SET name = 'owner' WHERE name = 'platform_owner'"))
    conn.execute(sa.text("UPDATE roles SET name = 'admin' WHERE name = 'platform_admin'"))
    old = {
        "dashboard.read": "View the Control Center dashboard.",
        "settings.read": "View application settings.",
        "settings.manage": "Change application settings.",
    }
    for key, desc in old.items():
        conn.execute(
            sa.text("INSERT INTO permissions (key, description) VALUES (:k, :d)"),
            {"k": key, "d": desc},
        )
        for role in ("owner", "admin"):
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :r AND p.key = :k"
                ),
                {"r": role, "k": key},
            )
    for name, desc, perms in (
        (
            "manager",
            "Supervises teams and reads settings.",
            ["dashboard.read", "users.read", "settings.read"],
        ),
        (
            "agent",
            "Works calls and leads (capabilities arrive in later phases).",
            ["dashboard.read"],
        ),
        ("viewer", "Read-only access to the dashboard.", ["dashboard.read"]),
    ):
        conn.execute(
            sa.text("INSERT INTO roles (name, description) VALUES (:n, :d)"), {"n": name, "d": desc}
        )
        for key in perms:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :r AND p.key = :k"
                ),
                {"r": name, "k": key},
            )
    op.drop_constraint("scope_valid", "permissions", type_="check")
    op.drop_column("permissions", "scope")
