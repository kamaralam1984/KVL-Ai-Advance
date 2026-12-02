"""Tenant audit trail (spec §5.5). Append-only for the app DB role; RLS-scoped.

Details are small, allow-listed values: never secrets, tokens or raw email addresses.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import redact, request_id_var
from app.db.models import TenantAuditEvent

logger = logging.getLogger("kvl.audit")

TENANT_EVENT_TYPES: Final = frozenset(
    {
        "tenant.created",
        "tenant.updated",
        "tenant.archived",
        "tenant.suspended",
        "tenant.reactivated",
        "member.invited",
        "invitation.revoked",
        "invitation.accepted",
        "member.role_changed",
        "member.suspended",
        "member.reactivated",
        "member.removed",
        "member.left",
        "ownership.transferred",
        # Phase 5 — CRM
        "crm.import.completed",
        "crm.export",
        "crm.lead.deleted",
        "crm.dnc.cleared",
        "crm.tag.deleted",
        "crm.field.created",
        "crm.field.updated",
        "crm.field.deleted",
        # Phase 6 — telephony
        "telephony.provider.created",
        "telephony.provider.updated",
        "telephony.provider.credentials_rotated",
        "telephony.provider.tested",
        "telephony.provider.activated",
        "telephony.provider.disabled",
        "telephony.provider.deleted",
        "telephony.numbers.synced",
        "telephony.number.updated",
        "telephony.call.accepted",
        "telephony.call.ambiguous",
        "telephony.call.failed",
        "telephony.call.blocked",
        "telephony.call.hangup",
        "telephony.call.reconciled",
        "telephony.webhook.replayed",
        # Phase 7 — dialer
        "telephony.call.authorized",
        "telephony.provider.softphone_enabled",
        "telephony.provider.softphone_disabled",
        "dialer.settings.updated",
        "dialer.note.created",
        "dialer.note.updated",
        "dialer.disposition.saved",
        "dialer.follow_up.created",
        "dialer.follow_up.updated",
        "dialer.favorite.created",
        "dialer.favorite.updated",
        "dialer.favorite.deleted",
        "dialer.call.lead_changed",
        # Phase 8 — AI voice engine
        "voice.test_call.requested",
        "voice.session.terminated",
        "voice.opt_out",
        "voice.handoff_requested",
        # Phase 9 — knowledge base
        "kb.collection.created",
        "kb.collection.updated",
        "kb.collection.archived",
        "kb.collection.restored",
        "kb.collection.deleted",
        "kb.collection.members_changed",
        "kb.document.created",
        "kb.document.updated",
        "kb.document.moved",
        "kb.document.version_added",
        "kb.document.reprocessed",
        "kb.document.archived",
        "kb.document.restored",
        "kb.document.deleted",
        "kb.job.retried",
        "kb.job.cancelled",
        # Phase 10 — AI agents
        "agent.created",
        "agent.updated",
        "agent.duplicated",
        "agent.validated",
        "agent.published",
        "agent.rolled_back",
        "agent.disabled",
        "agent.enabled",
        "agent.archived",
        "agent.deleted",
        # Phase 11 — voice design studio
        "voice_studio.provider_settings_updated",
        "voice_studio.catalog_refreshed",
        "voice_profile.created",
        "voice_profile.updated",
        "voice_profile.duplicated",
        "voice_profile.validated",
        "voice_profile.published",
        "voice_profile.rolled_back",
        "voice_profile.disabled",
        "voice_profile.enabled",
        "voice_profile.archived",
        "voice_profile.deleted",
        # Phase 12 — testing lab
        "testing.scenario_created",
        "testing.scenario_updated",
        "testing.scenario_archived",
        "testing.session_created",
        "testing.session_deleted",
        "testing.evaluation_overridden",
        "testing.report_exported",
        "testing.suite_created",
        "testing.suite_updated",
        "testing.suite_run_started",
        "testing.suite_run_cancelled",
        "testing.settings_updated",
        # Phase 13 — campaigns
        "campaign.created",
        "campaign.updated",
        "campaign.transition",
        "campaign.audience_snapshot",
        "campaign.approval_invalidated",
        "campaign.approved",
        "campaign.rejected",
        "campaign.report_exported",
        "campaign.settings_updated",
        "campaign.template_saved",
        # Phase 14 — auto dialing engine
        "execution.started",
        "execution.control",
        "execution.emergency_stop",
        "execution.emergency_cleared",
        "execution.limits_updated",
        "execution.job_cancelled",
        "execution.attempt_terminated",
        "execution.finished",
        # Own-voice studio
        "voice_clone.project_created",
        "voice_clone.consent_recorded",
        "voice_clone.dataset_exported",
        "voice_clone.revoked",
        "voice_clone.model_installed",
        # Phase 15 — human call center
        "callcenter.call_accepted",
        "callcenter.settings.updated",
        "callcenter.team.saved",
        "callcenter.member.saved",
        "callcenter.member.removed",
        "callcenter.queue.saved",
        "callcenter.queue.paused",
        "callcenter.queue.resumed",
        "callcenter.disposition_code.saved",
        "callcenter.call.transfer_failed",
        "callcenter.call.transferred",
        "callcenter.wrapup.completed",
        "callcenter.follow_up.updated",
        "callcenter.presence.override",
        "callcenter.call.outbound",
        "callcenter.call.hold",
        "callcenter.call.resume",
        "callcenter.call.consult_started",
        "callcenter.call.consult_cancelled",
        "callcenter.call.three_way",
        "callcenter.call.monitor",
        "callcenter.call.monitor_stopped",
        "callcenter.recording.played",
        "callcenter.recording.downloaded",
        "callcenter.recording.deleted",
        "callcenter.compliance.updated",
        # Phase 16 — call intelligence
        "intelligence.data.deleted",
        "intelligence.exported",
        "intelligence.feedback.recorded",
        "intelligence.processing.cancelled",
        "intelligence.processing.requested",
        "intelligence.review.reopened",
        "intelligence.review.started",
        "intelligence.review.submitted",
        "intelligence.settings.updated",
        "intelligence.taxonomy.deleted",
        "intelligence.taxonomy.saved",
        "intelligence.scorecard.saved",
        "intelligence.transcript.uploaded",
        "intelligence.transcript.unredacted_viewed",
        # Phase 17 — workflow automation
        "workflow.created",
        "workflow.published",
        "workflow.paused",
        "workflow.resumed",
        "workflow.archived",
        "workflow.run_manual",
        "workflow.execution_cancelled",
        "workflow.execution_replayed",
        "workflow.logs_exported",
        "workflow.approval_decided",
        "workflow.webhook_rotated",
        "workflow.endpoint_created",
        "workflow.endpoint_deleted",
        # Phase 18 — analytics
        "analytics.report_saved",
        "analytics.report_archived",
        "analytics.report_viewed",
        "analytics.exported",
        "analytics.export_downloaded",
        "analytics.schedule_created",
        "analytics.schedule_disabled",
        "analytics.report_delivered",
        "analytics.data_quality_checked",
        "billing.trial_extended",
        "billing.plan_change_requested",
        "billing.plan_changed",
        "billing.plan_change_cancelled",
        "billing.cancel_scheduled",
        "billing.cancel_reverted",
        "billing.subscription_state_changed",
        "billing.profile_updated",
        "billing.invoice_issued",
        "billing.payment_recorded",
        "billing.payment_failed",
        "billing.adjustment_requested",
        "billing.adjustment_decided",
        "billing.override_set",
        "billing.override_removed",
        "billing.addon_changed",
        "privacy.settings_changed",
        "privacy.request_created",
        "privacy.request_decided",
        "privacy.export_downloaded",
        "billing.checkout_started",
    }
)


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def record_tenant_event(
    db: Session,
    tenant_id: uuid.UUID,
    event_type: str,
    *,
    actor_user_id: uuid.UUID | None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Stage an audit row on the caller's transaction (RLS requires the tenant context)."""
    if event_type not in TENANT_EVENT_TYPES:
        raise ValueError(f"Unknown tenant event type: {event_type}")
    safe = redact(details or {})
    db.add(
        TenantAuditEvent(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            details=safe,
            request_id=request_id_var.get(),
        )
    )
    logger.info(
        "tenant_audit_event",
        extra={
            "tenant_id": str(tenant_id),
            "event_type": event_type,
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
            "resource_type": resource_type,
        },
    )


def list_tenant_events(
    db: Session, tenant_id: uuid.UUID, *, limit: int, before: datetime | None
) -> tuple[list[TenantAuditEvent], datetime | None]:
    stmt = (
        select(TenantAuditEvent)
        .where(TenantAuditEvent.tenant_id == tenant_id)  # explicit filter + RLS
        .order_by(TenantAuditEvent.created_at.desc(), TenantAuditEvent.id.desc())
        .limit(limit + 1)
    )
    if before is not None:
        stmt = stmt.where(TenantAuditEvent.created_at < before)
    rows = list(db.scalars(stmt))
    page = rows[:limit]
    return page, (page[-1].created_at if len(rows) > limit and page else None)
