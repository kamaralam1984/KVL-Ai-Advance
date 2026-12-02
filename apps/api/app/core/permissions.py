"""Permission catalogs (ADR-204 platform, ADR-303 tenant). Reviewed source of truth.

Two deliberately separate scopes:

- **Platform** permissions/roles (`roles`, `user_roles`) are for KVL operators.
  They never grant access to any tenant's data.
- **Tenant** permissions/roles (`tenant_roles`, `tenant_memberships`) apply only
  inside one workspace, through an active membership.

Migrations seed frozen snapshots; `tests/test_authorization.py` and
`tests/test_tenant_roles.py` fail if the database and these catalogs drift.
Naming: `<area>.<resource>.<action>`, lower-case.
"""

from __future__ import annotations

from typing import Final

# --------------------------------------------------------------------------- platform

PLATFORM_PERMISSIONS: Final[dict[str, str]] = {
    "users.read": "View user accounts across the platform.",
    "users.manage": "Create, update and disable user accounts.",
    "roles.manage": "Assign and remove platform roles.",
    "security.events.read": "View the platform security event log.",
    "security.sessions.manage": "Revoke other users' sessions.",
    "tenants.read": "List workspaces and their status (metadata only, never workspace data).",
    "tenants.manage": "Suspend or reactivate workspaces (reason required, audited).",
    # Phase 19 — platform billing administration
    "billing.admin": "Manage plans, prices, subscriptions and view invoices across workspaces.",
    "billing.financial": "Record payments, credits and refunds (reason required, audited).",
    # Phase 20 — security & operations
    "security.manage": "Manage security findings, risk acceptances and incidents.",
    "operations.read": "View platform health, backups, restore tests and releases.",
    "operations.manage": "Record backups, deployments and launch-checklist evidence.",
    "release.approve": "Record a go/no-go release approval (one per approver role).",
}
# Back-compat alias used by Phase 2 code paths.
PERMISSIONS: Final = PLATFORM_PERMISSIONS

_PLATFORM_ALL: Final = frozenset(PLATFORM_PERMISSIONS)

PLATFORM_ROLES: Final[dict[str, tuple[str, frozenset[str]]]] = {
    "platform_owner": (
        "Full platform administration. Only a platform owner can grant this role.",
        _PLATFORM_ALL,
    ),
    "platform_admin": (
        "Platform operations, security and workspace status.",
        _PLATFORM_ALL - {"billing.financial"},
    ),
    "platform_support": (
        "Read-only platform support: users, security events and workspace status.",
        frozenset({"users.read", "security.events.read", "tenants.read", "operations.read"}),
    ),
}
ROLES: Final = PLATFORM_ROLES
PROTECTED_ROLE: Final = "platform_owner"

# --------------------------------------------------------------------------- tenant

TENANT_PERMISSIONS: Final[dict[str, str]] = {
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
    # Phase 5 — CRM (ADR-503)
    "crm.leads.read": "View leads (contact details masked without crm.leads.contact_details).",
    "crm.leads.contact_details": "See full phone numbers and email addresses.",
    "crm.leads.create": "Create leads.",
    "crm.leads.edit_all": "Edit any lead.",
    "crm.leads.edit_assigned": "Edit leads assigned to you.",
    "crm.leads.assign": "Assign and reassign leads.",
    "crm.leads.archive": "Archive and restore leads.",
    "crm.leads.delete": "Permanently delete archived leads.",
    "crm.leads.import": "Import leads from CSV/XLSX.",
    "crm.leads.export": "Export leads to CSV.",
    "crm.notes.write": "Add notes to leads.",
    "crm.dnc.manage": "Clear do-not-contact flags and record consent evidence.",
    "crm.settings.manage": "Manage CRM tags and custom fields.",
    # Phase 6 — telephony (ADR-601..603)
    "telephony.providers.view": "View telephony providers and their status (never credentials).",
    "telephony.providers.manage": (
        "Add, edit, rotate credentials of and remove telephony providers."
    ),
    "telephony.providers.test": "Run provider connection tests.",
    "telephony.providers.activate": "Activate a verified provider for calling.",
    "telephony.providers.disable": "Disable a provider.",
    "telephony.numbers.view": "View phone numbers.",
    "telephony.numbers.manage": "Sync numbers and edit labels, purpose and availability.",
    "telephony.calls.view": "View call records and call event timelines.",
    "telephony.calls.initiate": "Place calls through the telephony API.",
    "telephony.calls.hangup": "Hang up calls in progress.",
    "telephony.diagnostics.view": "View provider diagnostics and webhook processing health.",
    "telephony.webhooks.replay": "Replay failed provider webhook events.",
    # Phase 7 — manual dialer
    "dialer.view": "Open the dialer workspace.",
    "dialer.use": "Place manual calls from the dialer (also needs telephony.calls.initiate).",
    "dialer.search_contacts": "Search CRM leads from the dialer.",
    "dialer.view_recent_calls": "View your own recent calls (all calls need telephony.calls.view).",
    "dialer.manage_favorites": "Manage your own dialer favorites.",
    "dialer.add_call_notes": "Add notes to calls and edit your own notes.",
    "dialer.edit_call_notes": "Edit anyone's call notes.",
    "dialer.set_disposition": "Save the outcome of a call and correct its lead.",
    "dialer.create_follow_up": "Create and update callback follow-ups.",
    # Phase 8 — AI voice engine (ADR-801)
    "voice.sessions.view": "View AI voice sessions: status, timeline and latency (no transcripts).",
    "voice.sessions.manage": "End AI voice sessions in progress.",
    "voice.transcripts.view": "Read stored AI call transcripts.",
    "voice.config.manage": "Manage AI voice engine configuration and provider keys.",
    # Phase 9 — knowledge base (ADR-901)
    "kb.view": "Search the knowledge base and read documents you have access to.",
    "kb.manage": "Create and manage knowledge collections and documents.",
    "kb.diagnostics": "View retrieval diagnostics (matched chunks, scores, index versions).",
    # Phase 10 — AI agents (ADR-1001)
    "agents.view": "View AI agents, their configuration and versions.",
    "agents.manage": "Create, edit, validate, preview, disable and archive AI agents.",
    "agents.publish": "Publish and roll back AI agent versions.",
    # Phase 11 — voice design studio (ADR-1101)
    "voice_studio.view": "Browse the voice catalog and view voice profiles and versions.",
    "voice_studio.preview": "Generate voice previews (spends provider characters, quota-limited).",
    "voice_studio.manage": "Create, edit, validate, disable and archive voice profiles.",
    "voice_studio.publish": "Publish and roll back voice profile versions.",
    "voice_studio.settings": "Enable voice providers and choose allowed models for the workspace.",
    # Phase 12 — AI call testing lab (ADR-1201)
    "testing.view": "Open the Testing Lab and view test sessions, scenarios, suites and results.",
    "testing.run": "Start test sessions and suite runs (spends model and voice provider usage).",
    "testing.scenarios.manage": "Create, edit and archive test scenarios and suites.",
    "testing.review": "Review evaluations: override results with a recorded reason.",
    "testing.export": "Export test reports (marked as simulation, redacted).",
    "testing.delete": "Delete test sessions and change Testing Lab retention settings.",
    # Phase 13 — campaign management (ADR-1301)
    "campaigns.view": (
        "View campaigns, audiences (masked), schedules, validation and approval history."
    ),
    "campaigns.manage": (
        "Create and edit campaigns, audiences, schedules and policies; "
        "validate and submit for approval."
    ),
    "campaigns.approve": "Approve or reject campaigns submitted for approval.",
    "campaigns.operate": "Schedule, pause, resume, cancel and archive approved campaigns.",
    "campaigns.export": "Download campaign audience and validation reports.",
    "campaigns.settings": "Change workspace campaign policy (approval, test evidence, time zones).",
    # Phase 14 — auto dialing engine (ADR-1401)
    "campaigns.execution.view": (
        "View campaign execution consoles, queues, attempts (masked) and dialing limits."
    ),
    "campaigns.execute": (
        "Start, pause, resume, drain and cancel campaign execution (places real calls)."
    ),
    "campaigns.emergency_stop": (
        "Trigger an emergency stop of a campaign or of all dialing in the workspace."
    ),
    "campaigns.execution.limits": (
        "Change workspace dialing limits and sandbox destinations; "
        "clear the workspace emergency stop."
    ),
    # Phase 15 — human call center (ADR-1501)
    "callcenter.workspace.view": "Open the call-center workspace.",
    "callcenter.presence.manage": "Set your own call-center presence (available, break, ...).",
    "callcenter.call.inbound.handle": "Receive and accept inbound calls from queues.",
    "callcenter.call.outbound.initiate": "Place outbound calls from the call-center workspace.",
    "callcenter.call.transfer": "Transfer your calls (where the provider supports it).",
    "callcenter.call.hold": "Hold and resume calls (where the provider supports it).",
    "callcenter.call.recording.view": "Play call recordings (where recording is enabled).",
    "callcenter.call.recording.download": "Download call recordings (where recording is enabled).",
    "callcenter.call.monitor": "Listen to live calls (where supported, never covertly).",
    "callcenter.call.whisper": "Speak to the agent only on a live call (where supported).",
    "callcenter.call.barge": "Join a live call (where supported).",
    "callcenter.queue.manage": "Create, edit, pause and resume queues.",
    "callcenter.routing.manage": "Change routing strategy, skills, hours and overflow.",
    "callcenter.team.view": "View teams, agent presence and the supervisor dashboard.",
    "callcenter.team.manage": "Manage teams and members; override agent presence with a reason.",
    "callcenter.contact.view": "View caller CRM context on calls.",
    "callcenter.contact.edit": "Edit caller CRM fields from the workspace.",
    "callcenter.disposition.manage": "Configure call disposition codes.",
    "callcenter.reports.view": "View call-center history and operational counts.",
    "callcenter.settings.manage": "Change call-center settings (wrap-up, offers, recording).",
    # Phase 16 — call intelligence
    "intelligence.view": "Open call intelligence for your own calls.",
    "intelligence.view_all": "See intelligence for every call in the workspace.",
    "intelligence.transcript.view": "Read (redacted) transcripts.",
    "intelligence.transcript.unredacted": "Read original, unredacted transcript text.",
    "intelligence.process": "Run or re-run call analysis.",
    "intelligence.review": "Review and correct AI results and quality scores.",
    "intelligence.scorecards.manage": "Configure quality scorecards.",
    "intelligence.taxonomy.manage": "Configure topics, intents and objection categories.",
    "intelligence.coaching.view": "See coaching insights (aggregated, evidence-linked).",
    "intelligence.export": "Export call intelligence data.",
    "intelligence.settings.manage": "Change intelligence, redaction and retention settings.",
    # Phase 17 — workflow automation
    "workflow.read": "View workflows and their versions.",
    "workflow.create": "Create workflows.",
    "workflow.edit": "Edit workflow drafts.",
    "workflow.test": "Run a workflow in test mode (no real actions).",
    "workflow.publish": "Publish, roll back and archive workflows.",
    "workflow.pause": "Pause and resume published workflows.",
    "workflow.execute_manual": "Run a published workflow manually.",
    "workflow.cancel_execution": "Cancel running or waiting executions.",
    "workflow.replay_step": "Replay a failed execution from its failed step.",
    "workflow.approve": "Approve or reject workflow approval steps.",
    "workflow.view_logs": "View execution history and step details.",
    "workflow.export_logs": "Export execution logs.",
    "workflow.manage_webhooks": "Create and rotate inbound workflow webhooks.",
    "workflow.manage_secrets": "Register outbound endpoints and their signing secrets.",
    # Phase 18 — analytics & reports
    "analytics.view": "View workspace analytics dashboards (aggregates).",
    "analytics.view_agent": "Break analytics down per agent.",
    "analytics.reports.manage": "Create, edit and share saved reports.",
    "analytics.export": "Export analytics data.",
    "analytics.schedule": "Schedule report delivery.",
    "analytics.data_quality": "View and resolve analytics data-quality issues.",
    # Phase 20 — privacy operations
    "privacy.manage": "Set retention and legal hold; request and approve data access/erasure.",
    # Phase 19 — billing
    "billing.view": "View the workspace plan, usage and invoices.",
    "billing.manage": "Change plan, cancel, pay invoices and edit the billing profile.",
}

_TENANT_ALL: Final = frozenset(TENANT_PERMISSIONS)
_TENANT_READ: Final = frozenset({"tenant.read", "dashboard.read", "crm.leads.read"})
_CRM_AGENT: Final = frozenset(
    {"crm.leads.contact_details", "crm.leads.create", "crm.leads.edit_assigned", "crm.notes.write"}
)
_TELEPHONY_READ: Final = frozenset(
    {
        "telephony.providers.view",
        "telephony.numbers.view",
        "telephony.calls.view",
        "telephony.diagnostics.view",
    }
)
# Phase 7: agents work the dialer (own calls only unless telephony.calls.view).
_DIALER_AGENT: Final = frozenset(
    {
        "dialer.view",
        "dialer.use",
        "dialer.search_contacts",
        "dialer.view_recent_calls",
        "dialer.manage_favorites",
        "dialer.add_call_notes",
        "dialer.set_disposition",
        "dialer.create_follow_up",
        "telephony.calls.initiate",
        "telephony.calls.hangup",
    }
)
_CALLCENTER_AGENT: Final = frozenset(
    {
        "callcenter.workspace.view",
        "callcenter.presence.manage",
        "callcenter.call.inbound.handle",
        "callcenter.call.outbound.initiate",
        "callcenter.call.transfer",
        "callcenter.call.hold",
        "callcenter.contact.view",
        "callcenter.contact.edit",
    }
)
_DIALER_MANAGER: Final = _DIALER_AGENT | {"dialer.edit_call_notes"}
_WORKFLOW_MANAGER: Final = frozenset(
    {
        "workflow.read",
        "workflow.create",
        "workflow.edit",
        "workflow.test",
        "workflow.publish",
        "workflow.pause",
        "workflow.execute_manual",
        "workflow.cancel_execution",
        "workflow.replay_step",
        "workflow.approve",
        "workflow.view_logs",
        "workflow.export_logs",
        "workflow.manage_webhooks",
    }
)
_INTEL_MANAGER: Final = frozenset(
    {
        "intelligence.view",
        "intelligence.view_all",
        "intelligence.transcript.view",
        "intelligence.process",
        "intelligence.review",
        "intelligence.scorecards.manage",
        "intelligence.taxonomy.manage",
        "intelligence.coaching.view",
        "intelligence.export",
    }
)
_CRM_MANAGER: Final = (
    _CRM_AGENT
    | _TELEPHONY_READ
    | {
        "crm.leads.edit_all",
        "crm.leads.assign",
        "crm.leads.archive",
        "crm.leads.import",
        "crm.leads.export",
    }
)

TENANT_ROLES: Final[dict[str, tuple[str, str, frozenset[str]]]] = {
    # key: (display name, description, permissions)
    "owner": (
        "Owner",
        "Full control of the workspace, including ownership transfer and archiving.",
        _TENANT_ALL,
    ),
    "admin": (
        "Admin",
        "Manages settings, members and invitations. Cannot manage owners.",
        _TENANT_ALL - {"tenant.transfer_ownership", "tenant.delete"},
    ),
    "manager": (
        "Manager",
        "Supervises operations; reads settings, members and roles.",
        _TENANT_READ
        | _CRM_MANAGER
        | _DIALER_MANAGER
        | {"voice.sessions.view", "voice.sessions.manage"}
        | {"kb.view", "kb.manage"}
        | {"agents.view", "agents.manage"}
        | {"voice_studio.view", "voice_studio.preview", "voice_studio.manage"}
        | {"testing.view", "testing.run", "testing.scenarios.manage", "testing.review"}
        | {"testing.export"}
        | {"campaigns.view", "campaigns.manage", "campaigns.operate", "campaigns.export"}
        | {"campaigns.execution.view", "campaigns.execute", "campaigns.emergency_stop"}
        | _CALLCENTER_AGENT
        | {"callcenter.queue.manage", "callcenter.routing.manage", "callcenter.team.view"}
        | {"callcenter.team.manage", "callcenter.disposition.manage", "callcenter.reports.view"}
        | _INTEL_MANAGER
        | _WORKFLOW_MANAGER
        | {
            "analytics.view",
            "analytics.view_agent",
            "analytics.reports.manage",
            "analytics.export",
            "analytics.schedule",
        }
        | {"tenant.settings.read", "tenant.members.read", "tenant.roles.read"},
    ),
    "agent": (
        "Agent",
        "Works leads and places manual calls from the dialer.",
        _TENANT_READ
        | _CRM_AGENT
        | _DIALER_AGENT
        | {"tenant.members.read", "kb.view", "agents.view", "voice_studio.view", "testing.view"}
        | {"campaigns.view", "campaigns.execution.view"}
        | _CALLCENTER_AGENT
        | {"intelligence.view", "intelligence.transcript.view"},  # own calls only
    ),
    "viewer": ("Viewer", "Read-only access to the workspace.", _TENANT_READ),
}
TENANT_OWNER_ROLE: Final = "owner"
# Rank used for "can only manage members below you" checks (higher = more privileged).
TENANT_ROLE_RANK: Final[dict[str, int]] = {
    "owner": 50,
    "admin": 40,
    "manager": 30,
    "agent": 20,
    "viewer": 10,
}
