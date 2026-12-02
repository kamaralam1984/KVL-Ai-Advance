"""Phase 20 enterprise security & operations (ADR-2001): MFA, findings, incidents, backups/restore tests, releases/approvals, launch checklist, privacy settings/requests/deletion jobs. RLS on workspace privacy tables.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-02 06:43:08.959388+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

TABLES = ("privacy_settings", "data_requests", "deletion_jobs", "privacy_suppressions")
PERMISSIONS = {
    "privacy.manage": "Set retention and legal hold; request and approve data access/erasure."
}
ROLE_GRANTS = {"owner": ["privacy.manage"], "admin": ["privacy.manage"]}
PLATFORM_PERMISSIONS = {
    "security.manage": "Manage security findings, risk acceptances and incidents.",
    "operations.read": "View platform health, backups, restore tests and releases.",
    "operations.manage": "Record backups, deployments and launch-checklist evidence.",
    "release.approve": "Record a go/no-go release approval (one per approver role).",
}
PLATFORM_GRANTS = {
    "platform_owner": list(PLATFORM_PERMISSIONS),
    "platform_admin": list(PLATFORM_PERMISSIONS),
    "platform_support": ["operations.read"],
}

# Evidence-based findings from the Phase 20 audit (2026-12-02). "fixed" rows cite the control
# and its tests; "open" rows need infrastructure or owner decisions that code cannot supply.
SEED_FINDINGS = (
    ("tenant-isolation", "Cross-tenant data access", "tenant", "critical", "fixed",
     "Tenant A must never read, change, export or subscribe to tenant B data.",
     "PostgreSQL RLS on every tenant table (runtime role kvl_app, FORCE via owner separation); tenant context derived from verified membership; worker resets context per tenant.",
     "tests/test_tenant_isolation.py and per-module isolation tests (CRM, telephony, billing, analytics...); full API suite green.", "Engineering lead"),
    ("webhook-replay", "Webhook spoofing, replay and duplicate effects", "api", "high", "fixed",
     "Telephony, workflow and payment webhooks could be forged or replayed.",
     "Provider signature verification with constant-time compare, timestamp tolerance, dedupe on provider event ids, minimized payloads, dead-letter + audited retry.",
     "tests/test_telephony*.py, tests/test_workflows.py, tests/test_billing.py (bad signature rejected, duplicate ignored).", "Engineering lead"),
    ("ssrf", "Server-side request forgery via URL-fetching features", "api", "high", "fixed",
     "Workflow HTTP actions and provider URLs could reach private networks.",
     "Registered endpoints only; SSRF guard blocks private, loopback, link-local and metadata ranges and re-validates redirects/DNS.",
     "tests/test_workflows.py SSRF cases.", "Engineering lead"),
    ("admin-mfa", "Platform administrators without a second factor", "identity", "high", "fixed",
     "A stolen password would grant platform-wide access.",
     "TOTP MFA with recovery codes; platform permissions require an MFA-verified session (PLATFORM_MFA_REQUIRED, forced on in production).",
     "tests/test_mfa.py.", "Security owner"),
    ("pentest", "No independent penetration test", "ops", "high", "open",
     "Controls are self-assessed; no external tester has attempted to break them.",
     "Commission an independent web/API penetration test against staging before broad enterprise claims.", None, "Security owner"),
    ("staging", "No staging environment that mirrors production", "infra", "high", "open",
     "Releases, migrations and failure injection cannot be rehearsed safely.",
     "Provision staging with separate database, storage, credentials and webhook secrets.", None, "Operations owner"),
    ("backups-offhost", "Backups are not yet copied off the host", "dr", "high", "open",
     "scripts/ops/backup.sh produces encrypted, checksummed dumps, but they stay on the same machine.",
     "Schedule backup.sh and ship the encrypted file to separate storage with its own credentials.", None, "Operations owner"),
    ("rpo-rto", "RPO/RTO not approved", "dr", "high", "open",
     "Recovery objectives must be approved by the business, not invented in code.",
     "Approve targets; restore tests already record measured duration and data-loss window as evidence.", None, "Executive sponsor"),
    ("branch-protection", "Production branch not protected", "cicd", "high", "open",
     "main accepts direct pushes; CI is not yet a required check.",
     "Enable branch protection: pull requests, one independent review, required CI (.github/workflows/ci.yml), no force-push.", None, "Engineering lead"),
    ("alert-routing", "Alerts not routed to an on-call channel", "ops", "high", "open",
     "Health signals are visible on the operations console but nobody is paged.",
     "Wire the alert catalogue (docs/operations/alerts.md) to email/SMS/pager with named owners.", None, "Operations owner"),
    ("object-storage", "Recordings and files on a local volume", "infra", "medium", "open",
     "No private object storage with versioning, lifecycle rules and separate credentials.",
     "Move knowledge files/exports to private S3-compatible storage with versioning and lifecycle rules.", None, "Operations owner"),
    ("db-tls", "Database connection is not TLS", "infra", "medium", "open",
     "Acceptable on a single host (private docker network); required once the database is remote.",
     "Enable sslmode=verify-full when the database moves off-host.", None, "Operations owner"),
    ("edge", "No WAF / edge protection in front of the app", "infra", "medium", "open",
     "Rate limits are application-level only.",
     "Put the app behind a TLS reverse proxy with WAF/DDoS protection; enable HSTS once HTTPS is verified.", None, "Operations owner"),
    ("dependency-scan", "Dependency and secret scanning", "cicd", "medium", "in_progress",
     "Vulnerable dependencies or leaked secrets could ship unnoticed.",
     "CI runs pip-audit, pnpm audit, gitleaks and generates an SBOM on every push.", "First CI results pending (workflow added in Phase 20).", "Engineering lead"),
)  # fmt: skip

SEED_CHECKLIST = (
    ("product", [("signoff", "Phases 1-19 formally signed off"), ("no-blockers", "No unresolved critical/high release-blocking defect"),
                 ("tenant-lifecycle", "Tenant onboarding and closure tested"), ("billing", "Billing and entitlement enforcement tested"),
                 ("dialer", "Campaign/dialer safeguards tested"), ("permissions", "Call-center, intelligence and reporting permissions tested")]),
    ("security", [("threat-model", "Threat model reviewed"), ("isolation", "Tenant-isolation tests pass"), ("mfa", "Admin MFA and session revocation verified"),
                  ("entry-points", "API/webhook/upload security tests pass"), ("secrets", "No known exposed secrets"),
                  ("tls", "TLS and security headers verified on production domain"), ("storage", "Private storage and signed access verified"),
                  ("policies", "Recording, consent, opt-out and retention policies approved"), ("privacy", "Privacy/deletion workflows tested"),
                  ("vulns", "Critical/high vulnerabilities remediated or formally risk-accepted")]),
    ("operations", [("separation", "Production/staging separation verified"), ("network", "Firewall/network access reviewed"),
                    ("private-deps", "DB, Redis and storage private and access-controlled"), ("backups", "Backups enabled and restore test passed"),
                    ("monitoring", "Monitoring, alerts and dashboards live"), ("runbooks", "Incident/support runbooks published"),
                    ("oncall", "On-call ownership confirmed"), ("load", "Load/resilience tests completed"),
                    ("providers", "Provider limits, spend limits and emergency contacts documented")]),
    ("release", [("artifact", "Reviewed commit and artifact identified"), ("migrations", "Migration and recovery plan reviewed"),
                 ("rollback", "Rollback/forward-fix plan approved"), ("smoke", "Smoke tests ready"), ("rollout", "Feature flags and staged rollout plan ready"),
                 ("comms", "Customer communication prepared"), ("go-no-go", "Go/no-go meeting completed")]),
)  # fmt: skip

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "backup_runs",
        sa.Column("kind", sa.String(length=20), server_default="postgres", nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("location", sa.String(length=300), nullable=True),
        sa.Column("encrypted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("source", sa.String(length=20), server_default="script", nullable=False),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name=op.f("ck_backup_runs_status_valid")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_backup_runs")),
    )
    op.create_table(
        "ops_heartbeats",
        sa.Column("component", sa.String(length=40), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("component", name=op.f("pk_ops_heartbeats")),
    )
    op.create_table(
        "deployment_records",
        sa.Column("version", sa.String(length=60), nullable=False),
        sa.Column("commit_sha", sa.String(length=40), nullable=False),
        sa.Column("environment", sa.String(length=20), nullable=False),
        sa.Column(
            "artifacts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("migration_head", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=12), server_default="planned", nullable=False),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('planned', 'deployed', 'rolled_back', 'failed')",
            name=op.f("ck_deployment_records_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_deployment_records_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deployment_records")),
        sa.UniqueConstraint("version", "environment", name="uq_deployment_version_env"),
    )
    op.create_table(
        "incidents",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("severity", sa.String(length=5), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="open", nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("commander", sa.String(length=120), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "timeline",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("postmortem", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "severity IN ('sev1', 'sev2', 'sev3', 'sev4')", name=op.f("ck_incidents_severity_valid")
        ),
        sa.CheckConstraint(
            "status IN ('open', 'mitigated', 'resolved', 'closed')",
            name=op.f("ck_incidents_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_incidents_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incidents")),
    )
    op.create_table(
        "launch_checklist_items",
        sa.Column("key", sa.String(length=60), nullable=False),
        sa.Column("section", sa.String(length=30), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=14), server_default="not_tested", nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('not_tested', 'passed', 'failed', 'needs_review', 'risk_accepted')",
            name=op.f("ck_launch_checklist_items_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_launch_checklist_items_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_launch_checklist_items")),
    )
    op.create_table(
        "mfa_challenges",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_mfa_challenges_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mfa_challenges")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_mfa_challenges_token_hash")),
    )
    op.create_index(
        "ix_mfa_challenges_user", "mfa_challenges", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "restore_tests",
        sa.Column("backup_run_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_s", sa.Integer(), nullable=False),
        sa.Column("data_loss_window_s", sa.Integer(), nullable=True),
        sa.Column("target", sa.String(length=120), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('passed', 'failed')", name=op.f("ck_restore_tests_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["backup_run_id"],
            ["backup_runs.id"],
            name=op.f("fk_restore_tests_backup_run_id_backup_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_restore_tests")),
    )
    op.create_table(
        "security_findings",
        sa.Column("key", sa.String(length=60), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("area", sa.String(length=40), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("mitigation", sa.Text(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("owner", sa.String(length=120), nullable=True),
        sa.Column("due_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.UUID(), nullable=True),
        sa.Column("acceptance_reason", sa.String(length=500), nullable=True),
        sa.Column("acceptance_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')",
            name=op.f("ck_security_findings_severity_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'fixed', 'risk_accepted', 'false_positive')",
            name=op.f("ck_security_findings_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by"],
            ["users.id"],
            name=op.f("fk_security_findings_accepted_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_security_findings_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_security_findings")),
        sa.UniqueConstraint("key", name=op.f("uq_security_findings_key")),
    )
    op.create_table(
        "user_mfa",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_step", sa.BigInteger(), nullable=True),
        sa.Column(
            "recovery_code_hashes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("recovery_codes_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_mfa_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_mfa")),
    )
    op.create_table(
        "data_requests",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("lead_id", sa.UUID(), nullable=False),
        sa.Column("subject_label", sa.String(length=120), nullable=False),
        sa.Column("verification", sa.String(length=300), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column(
            "status", sa.String(length=16), server_default="pending_approval", nullable=False
        ),
        sa.Column("requested_by", sa.UUID(), nullable=True),
        sa.Column("decided_by", sa.UUID(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("export_content", sa.LargeBinary(), nullable=True),
        sa.Column("export_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('access', 'erasure')", name=op.f("ck_data_requests_kind_valid")
        ),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'rejected', 'completed', 'failed', 'blocked')",
            name=op.f("ck_data_requests_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
            name=op.f("fk_data_requests_decided_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name=op.f("fk_data_requests_requested_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_data_requests_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_requests")),
    )
    op.create_index(
        "ix_data_requests_tenant", "data_requests", ["tenant_id", "created_at"], unique=False
    )
    op.create_table(
        "deletion_jobs",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("data_request_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "counts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('completed', 'failed', 'skipped_legal_hold')",
            name=op.f("ck_deletion_jobs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_deletion_jobs_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deletion_jobs")),
    )
    op.create_index(
        "ix_deletion_jobs_tenant", "deletion_jobs", ["tenant_id", "created_at"], unique=False
    )
    op.create_table(
        "privacy_settings",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("transcript_retention_days", sa.Integer(), nullable=True),
        sa.Column("intelligence_retention_days", sa.Integer(), nullable=True),
        sa.Column("call_metadata_retention_days", sa.Integer(), nullable=True),
        sa.Column("legal_hold", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("legal_hold_reason", sa.String(length=300), nullable=True),
        sa.Column("legal_hold_set_by", sa.UUID(), nullable=True),
        sa.Column("legal_hold_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["legal_hold_set_by"],
            ["users.id"],
            name=op.f("fk_privacy_settings_legal_hold_set_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_privacy_settings_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_privacy_settings_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name=op.f("pk_privacy_settings")),
    )
    op.create_table(
        "privacy_suppressions",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("phone_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_privacy_suppressions_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "phone_hash", name=op.f("pk_privacy_suppressions")),
    )
    op.create_table(
        "release_approvals",
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("role", sa.String(length=12), nullable=False),
        sa.Column("decision", sa.String(length=10), nullable=False),
        sa.Column("approver_user_id", sa.UUID(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')", name=op.f("ck_release_approvals_decision_valid")
        ),
        sa.CheckConstraint(
            "role IN ('engineering', 'security', 'product', 'operations', 'privacy', 'executive')",
            name=op.f("ck_release_approvals_role_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["approver_user_id"],
            ["users.id"],
            name=op.f("fk_release_approvals_approver_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["deployment_records.id"],
            name=op.f("fk_release_approvals_deployment_id_deployment_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_release_approvals")),
        sa.UniqueConstraint("deployment_id", "role", name="uq_release_approval_role"),
    )
    op.add_column(
        "user_sessions", sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    # ### end Alembic commands ###
    conn = op.get_bind()
    for key, desc in PERMISSIONS.items():
        conn.execute(
            sa.text("INSERT INTO permissions (key, description, scope) VALUES (:k, :d, 'tenant')"),
            {"k": key, "d": desc},
        )
    for role, keys in ROLE_GRANTS.items():
        for key in keys:
            conn.execute(
                sa.text(
                    "INSERT INTO tenant_role_permissions (role_id, permission_key) SELECT id, :p FROM tenant_roles "
                    "WHERE key = :r AND tenant_id IS NULL ON CONFLICT DO NOTHING"
                ),
                {"r": role, "p": key},
            )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        for action, clause in (
            ("select", "FOR SELECT USING (tenant_id = kvl_current_tenant_id())"),
            ("insert", "FOR INSERT WITH CHECK (tenant_id = kvl_current_tenant_id())"),
            (
                "update",
                "FOR UPDATE USING (tenant_id = kvl_current_tenant_id()) WITH CHECK (tenant_id = kvl_current_tenant_id())",
            ),
            ("delete", "FOR DELETE USING (tenant_id = kvl_current_tenant_id())"),
        ):
            op.execute(f"CREATE POLICY {table}_{action} ON {table} {clause}")
    for key, desc in PLATFORM_PERMISSIONS.items():
        conn.execute(
            sa.text(
                "INSERT INTO permissions (key, description, scope) VALUES (:k, :d, 'platform')"
            ),
            {"k": key, "d": desc},
        )
    for role, keys in PLATFORM_GRANTS.items():
        for key in keys:
            conn.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :r AND p.key = :k"
                ),
                {"r": role, "k": key},
            )
    for key, title, area, sev, status, desc, mitigation, evidence, owner in SEED_FINDINGS:
        conn.execute(
            sa.text(
                "INSERT INTO security_findings (id, key, title, area, severity, status, description, mitigation, evidence, owner) "
                "VALUES (gen_random_uuid(), :k, :t, :a, :s, :st, :d, :m, :e, :o)"
            ),
            {
                "k": key,
                "t": title,
                "a": area,
                "s": sev,
                "st": status,
                "d": desc,
                "m": mitigation,
                "e": evidence,
                "o": owner,
            },
        )
    pos = 0
    for section, items in SEED_CHECKLIST:
        for key, label in items:
            pos += 1
            conn.execute(
                sa.text(
                    "INSERT INTO launch_checklist_items (key, section, label, position, status) VALUES (:k, :s, :l, :p, 'not_tested')"
                ),
                {"k": f"{section}.{key}", "s": section, "l": label, "p": pos},
            )
    # Cross-workspace health counts for the operations console (no workspace data, counts only).
    op.execute(
        """CREATE FUNCTION kvl_ops_metrics() RETURNS jsonb
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
  $$ SELECT jsonb_build_object(
       'tenants_active', (SELECT count(*) FROM tenants WHERE status = 'active'),
       'tenants_suspended', (SELECT count(*) FROM tenants WHERE status = 'suspended'),
       'calls_24h', (SELECT count(*) FROM telephony_calls WHERE start_requested_at > now() - interval '24 hours'),
       'calls_failed_24h', (SELECT count(*) FROM telephony_calls WHERE start_requested_at > now() - interval '24 hours' AND normalized_status = 'failed'),
       'calls_unknown_stuck', (SELECT count(*) FROM telephony_calls WHERE normalized_status = 'unknown' AND start_requested_at < now() - interval '1 hour'),
       'intelligence_queued', (SELECT count(*) FROM call_intelligence_jobs WHERE status IN ('pending', 'queued', 'processing', 'transcribing', 'analyzing')),
       'intelligence_failed_24h', (SELECT count(*) FROM call_intelligence_jobs WHERE status = 'failed' AND updated_at > now() - interval '24 hours'),
       'workflow_dead_letter', (SELECT count(*) FROM workflow_executions WHERE status IN ('dead_letter', 'needs_attention')),
       'billing_events_failed', (SELECT count(*) FROM billing_provider_events WHERE status IN ('failed', 'dead_letter')),
       'invoices_overdue', (SELECT count(*) FROM billing_invoices WHERE status = 'overdue'),
       'subscriptions_suspended', (SELECT count(*) FROM billing_subscriptions WHERE status = 'suspended'),
       'deletion_failures_7d', (SELECT count(*) FROM deletion_jobs WHERE status = 'failed' AND created_at > now() - interval '7 days'),
       'data_requests_pending', (SELECT count(*) FROM data_requests WHERE status = 'pending_approval')
     ) $$"""
    )
    # Worker: workspaces with a retention policy, or with an expired access export to clear.
    op.execute(
        """CREATE FUNCTION kvl_privacy_due_tenants() RETURNS SETOF uuid
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
  $$ SELECT tenant_id FROM privacy_settings
      WHERE transcript_retention_days IS NOT NULL OR intelligence_retention_days IS NOT NULL OR call_metadata_retention_days IS NOT NULL
     UNION SELECT tenant_id FROM data_requests WHERE export_content IS NOT NULL AND export_expires_at <= now() $$"""
    )
    # Incident response: member ids of one workspace (ids only) for platform session revocation.
    op.execute(
        """CREATE FUNCTION kvl_tenant_member_ids(p_tenant uuid) RETURNS TABLE (user_id uuid)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
  $$ SELECT user_id FROM tenant_memberships WHERE tenant_id = p_tenant AND status = 'active' $$"""
    )
    for fn in ("kvl_ops_metrics()", "kvl_privacy_due_tenants()", "kvl_tenant_member_ids(uuid)"):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO kvl_app")
    # Audit trails: the application may append, never rewrite.
    op.execute("REVOKE UPDATE, DELETE ON deletion_jobs FROM kvl_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS kvl_tenant_member_ids(uuid)")
    op.execute("DROP FUNCTION IF EXISTS kvl_privacy_due_tenants()")
    op.execute("DROP FUNCTION IF EXISTS kvl_ops_metrics()")
    op.get_bind().execute(
        sa.text("DELETE FROM permissions WHERE key = ANY(:k)"), {"k": list(PLATFORM_PERMISSIONS)}
    )
    for table in TABLES:
        for action in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{action} ON {table}")
    op.get_bind().execute(
        sa.text("DELETE FROM permissions WHERE key = ANY(:k)"), {"k": list(PERMISSIONS)}
    )
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_column("user_sessions", "mfa_verified_at")
    op.drop_table("release_approvals")
    op.drop_table("privacy_suppressions")
    op.drop_table("privacy_settings")
    op.drop_index("ix_deletion_jobs_tenant", table_name="deletion_jobs")
    op.drop_table("deletion_jobs")
    op.drop_index("ix_data_requests_tenant", table_name="data_requests")
    op.drop_table("data_requests")
    op.drop_table("user_mfa")
    op.drop_table("security_findings")
    op.drop_table("restore_tests")
    op.drop_index("ix_mfa_challenges_user", table_name="mfa_challenges")
    op.drop_table("mfa_challenges")
    op.drop_table("launch_checklist_items")
    op.drop_table("incidents")
    op.drop_table("deployment_records")
    op.drop_table("ops_heartbeats")
    op.drop_table("backup_runs")
    # ### end Alembic commands ###
