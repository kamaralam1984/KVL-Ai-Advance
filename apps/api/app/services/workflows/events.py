# ruff: noqa: E501
"""Event outbox (spec §6). Producers call `emit` inside their own transaction; a row is
written only when some published workflow (or a waiting execution) listens for that
event type, so nothing is stored for no reason. Delivery to workflows is at-least-once
from the worker; executions are idempotent per (workflow version, event)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models_workflows import WorkflowEvent
from app.services.workflows.catalog import TRIGGERS

logger = logging.getLogger("kvl.workflows")


def _listening(db: Session, tenant_id: uuid.UUID, event_type: str) -> bool:
    return bool(db.execute(text(
        "SELECT 1 FROM workflow_versions v JOIN workflows w ON w.tenant_id = v.tenant_id AND w.current_version_id = v.id"
        " WHERE v.tenant_id = :t AND w.status = 'published' AND v.trigger_type = 'event' AND v.trigger_event = :e"
        " UNION ALL SELECT 1 FROM workflow_executions x WHERE x.tenant_id = :t AND x.status = 'waiting' AND x.wait_event = :e LIMIT 1"),
        {"t": tenant_id, "e": event_type}).first())  # fmt: skip


def emit(db: Session, tenant_id: uuid.UUID, event_type: str, *, record_id: Any, payload: dict[str, Any], actor: uuid.UUID | None = None,
         dedupe: str | None = None) -> None:  # fmt: skip
    """Never raises into the producer: automation must not break CRM or calls."""
    if event_type not in TRIGGERS:
        return
    try:
        with db.begin_nested():
            if not _listening(db, tenant_id, event_type):
                return
            from app.services.workflows.actions import DEPTH

            eid = uuid.uuid4()
            depth = DEPTH.get()
            if depth:
                payload = {
                    **payload,
                    "_depth": depth,
                }  # caused by a workflow action (loop protection)
            db.add(WorkflowEvent(tenant_id=tenant_id, event_id=eid, event_type=event_type, source_module=TRIGGERS[event_type]["module"],
                                 source_record_id=str(record_id) if record_id else None, correlation_id=uuid.uuid4(), actor_user_id=actor,
                                 payload=payload, dedupe_key=(dedupe or f"{event_type}:{eid}")[:120], occurred_at=datetime.now(UTC)))  # fmt: skip
            db.flush()
    except Exception:
        logger.warning("workflow_emit_failed", extra={"event_type": event_type}, exc_info=True)


def lead_payload(db: Session, lead: Any, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.db.models_crm import LeadTag, LeadTagAssignment

    tags = list(db.scalars(select(LeadTag.name).join(LeadTagAssignment, LeadTagAssignment.tag_id == LeadTag.id).where(
        LeadTagAssignment.tenant_id == lead.tenant_id, LeadTagAssignment.lead_id == lead.id)))  # fmt: skip
    return {"lead_id": str(lead.id), "status": lead.status, "source": lead.source, "priority": lead.priority,
            "assigned_user_id": str(lead.assigned_user_id) if lead.assigned_user_id else None, "consent_status": lead.consent_status,
            "eligibility": lead.contact_eligibility, "do_not_contact": lead.do_not_contact, "tags": sorted(tags),
            "has_phone": bool(lead.phone_e164), "has_email": bool(lead.email), **(extra or {})}  # fmt: skip


# CRM activity type → workflow event (record_activity is the single CRM change point).
ACTIVITY_EVENTS: dict[str, str] = {
    "lead.created": "lead.created",
    "lead.updated": "lead.updated",
    "lead.status_changed": "lead.status_changed",
    "lead.assigned": "lead.assigned",
    "lead.dnc_set": "lead.do_not_contact_set",
    "call.outcome_set": "call.disposition_saved",
    "call.follow_up_set": "call.followup_created",
}


def from_activity(
    db: Session,
    tenant_id: uuid.UUID,
    lead: Any,
    activity: str,
    actor: uuid.UUID | None,
    details: dict[str, Any],
) -> None:
    if activity == "lead.tags_changed":
        if details.get("added"):
            emit(
                db,
                tenant_id,
                "lead.tag_added",
                record_id=lead.id,
                payload=lead_payload(db, lead, {"added_tags": details["added"]}),
                actor=actor,
            )
        if details.get("removed_count"):
            emit(
                db,
                tenant_id,
                "lead.tag_removed",
                record_id=lead.id,
                payload=lead_payload(db, lead),
                actor=actor,
            )
        return
    ev = ACTIVITY_EVENTS.get(activity)
    if ev is None:
        return
    extra: dict[str, Any] = {}
    if activity == "lead.status_changed":
        extra = {"from_status": details.get("from"), "to_status": details.get("to")}
    if ev.startswith("call."):
        extra = {
            "call_id": details.get("call_id"),
            "outcome": details.get("outcome"),
            "follow_up_at": details.get("follow_up_at"),
        }
        payload = {"lead_id": str(lead.id), **{k: v for k, v in extra.items() if v is not None}}
        emit(db, tenant_id, ev, record_id=details.get("call_id"), payload=payload, actor=actor)
        return
    emit(db, tenant_id, ev, record_id=lead.id, payload=lead_payload(db, lead, extra), actor=actor)


def call_ended(db: Session, call: Any, status: str) -> None:
    emit(db, call.tenant_id, "call.ended", record_id=call.id, dedupe=f"call.ended:{call.id}", payload={
        "call_id": str(call.id), "lead_id": str(call.contact_id) if call.contact_id else None, "direction": call.direction,
        "channel": call.channel, "status": status, "duration_seconds": call.duration_seconds,
        "agent_user_id": str(call.initiated_by_user_id) if call.initiated_by_user_id else None})  # fmt: skip
