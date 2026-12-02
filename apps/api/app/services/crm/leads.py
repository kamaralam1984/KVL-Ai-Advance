"""Lead CRUD, listing/search, notes, activity, tags, DNC/consent, bulk and export.

Every function takes a validated `TenantContext`; queries also filter by
`tenant_id` explicitly (RLS is the second layer, ADR-301).
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final, Literal

from sqlalchemy import Select, and_, delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models import TenantMembership, User
from app.db.models_crm import (
    CONSENT_STATUSES,
    LEAD_SOURCES,
    LEAD_STATUSES,
    PRIORITIES,
    Lead,
    LeadActivityEvent,
    LeadCustomFieldDefinition,
    LeadCustomFieldValue,
    LeadNote,
    LeadTag,
    LeadTagAssignment,
)
from app.services.crm import normalize as n
from app.services.crm.settings import coerce_value
from app.services.tenant_audit import record_tenant_event

PAGE_SIZE_DEFAULT: Final = 25
PAGE_SIZE_MAX: Final = 100
BULK_IDS_MAX: Final = 500
BULK_FILTER_MAX: Final = 5000
EXPORT_MAX: Final = 50_000


def utcnow() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ access helpers


def can_edit(ctx: TenantContext, lead: Lead) -> bool:
    return ctx.can("crm.leads.edit_all") or (
        ctx.can("crm.leads.edit_assigned") and lead.assigned_user_id == ctx.user_id
    )


def require_edit(ctx: TenantContext, lead: Lead) -> None:
    if not can_edit(ctx, lead):
        raise ForbiddenError("You can only edit leads assigned to you.", code="lead_edit_forbidden")


def get_lead(ctx: TenantContext, lead_id: uuid.UUID, *, include_archived: bool = True) -> Lead:
    lead = ctx.db.scalar(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == ctx.tenant_id))
    if lead is None or (lead.archived_at is not None and not include_archived):
        raise NotFoundError("Lead not found.", code="lead_not_found")
    return lead


def validate_assignee(ctx: TenantContext, user_id: uuid.UUID | None) -> uuid.UUID | None:
    """Assignee must be an ACTIVE member of this workspace."""
    if user_id is None:
        return None
    ok = ctx.db.scalar(
        select(TenantMembership.id).where(
            TenantMembership.tenant_id == ctx.tenant_id,
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
        )
    )
    if ok is None:
        raise AppError(
            "Assignee must be an active member of this workspace.",
            code="invalid_assignee",
            details={"field": "assigned_user_id"},
        )
    return user_id


def record_activity(
    db: Session,
    tenant_id: uuid.UUID,
    lead: Lead,
    event_type: str,
    actor: uuid.UUID | None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        LeadActivityEvent(
            tenant_id=tenant_id,
            lead_id=lead.id,
            actor_user_id=actor,
            event_type=event_type,
            details=details or {},
        )
    )
    lead.last_activity_at = utcnow()
    from app.services.workflows.events import from_activity  # local: avoids import cycle

    from_activity(db, tenant_id, lead, event_type, actor, details or {})


# ------------------------------------------------------------------ field handling

CORE_TEXT: Final[dict[str, int]] = {
    "first_name": 100,
    "last_name": 100,
    "display_name": 200,
    "company_name": 200,
    "job_title": 150,
    "source_detail": 200,
    "next_action_note": 200,
}
ADDRESS_KEYS: Final = ("line1", "line2", "city", "region", "postal_code", "country")


def apply_fields(
    ctx: TenantContext, lead: Lead, data: dict[str, Any], region: str | None
) -> dict[str, Any]:
    """Validate + apply editable core fields. Returns {field: (old, new)} for history.

    DNC can only be *set* here; clearing it and consent changes use dedicated,
    permission-gated endpoints.
    """
    changes: dict[str, Any] = {}

    def setv(name: str, value: Any) -> None:
        old = getattr(lead, name)
        if old != value:
            setattr(lead, name, value)
            changes[name] = value

    for name, max_len in CORE_TEXT.items():
        if name in data:
            setv(name, n.clean_text(data[name], name, max_len))
    if "phone" in data:
        setv("phone_e164", n.normalize_phone(data["phone"], region))
    if "email" in data:
        setv("email", n.normalize_email(data["email"]))
    if "website" in data:
        setv("website", n.normalize_website(data["website"]))
    if "preferred_language" in data:
        setv("preferred_language", n.normalize_language(data["preferred_language"]))
    if "source" in data and data["source"] is not None:
        if data["source"] not in LEAD_SOURCES:
            raise n.FieldError("source", "Unknown source.")
        setv("source", data["source"])
    if "status" in data and data["status"] is not None:
        if data["status"] not in LEAD_STATUSES:
            raise n.FieldError("status", "Unknown status.")
        setv("status", data["status"])
    if "priority" in data:
        if data["priority"] is not None and data["priority"] not in PRIORITIES:
            raise n.FieldError("priority", "Unknown priority.")
        setv("priority", data["priority"])
    if "next_action_at" in data:
        setv("next_action_at", data["next_action_at"])
    if "address" in data:
        addr = data["address"] or {}
        cleaned = {k: n.clean_text(addr.get(k), f"address.{k}", 120) for k in ADDRESS_KEYS}
        setv("address", {k: v for k, v in cleaned.items() if v})
    if data.get("do_not_contact") is True and not lead.do_not_contact:
        lead.do_not_contact, lead.dnc_at = True, utcnow()
        lead.dnc_reason = (
            n.clean_text(data.get("dnc_reason"), "dnc_reason", 200) or "Marked do-not-contact"
        )
        changes["do_not_contact"] = True
    elif data.get("do_not_contact") is False and lead.do_not_contact:
        raise ForbiddenError(
            "Clearing do-not-contact needs the dedicated action (owner/admin, reason required).",
            code="dnc_protected",
        )
    if not any(
        getattr(lead, f)
        for f in ("first_name", "last_name", "display_name", "email", "phone_e164", "company_name")
    ):
        raise n.FieldError("first_name", "Give the lead at least a name, phone, email or company.")
    return changes


def apply_custom_fields(ctx: TenantContext, lead: Lead, values: dict[str, Any] | None) -> list[str]:
    if not values:
        return []
    defs = {
        f.field_key: f
        for f in ctx.db.scalars(
            select(LeadCustomFieldDefinition).where(
                LeadCustomFieldDefinition.tenant_id == ctx.tenant_id
            )
        )
    }
    unknown = set(values) - set(defs)
    if unknown:
        raise AppError(
            "Unknown custom field.", code="invalid_field", details={"field": sorted(unknown)[0]}
        )
    changed = []
    for key, raw in values.items():
        f = defs[key]
        value = coerce_value(f, raw)
        existing = ctx.db.get(LeadCustomFieldValue, (lead.id, f.id))
        if value is None:
            if existing is not None:
                ctx.db.delete(existing)
                changed.append(key)
        elif existing is None:
            ctx.db.add(
                LeadCustomFieldValue(
                    tenant_id=ctx.tenant_id, lead_id=lead.id, field_id=f.id, value=value
                )
            )
            changed.append(key)
        elif existing.value != value:
            existing.value = value
            changed.append(key)
    return changed


def check_required_custom_fields(ctx: TenantContext, lead_id: uuid.UUID) -> None:
    missing = ctx.db.scalars(
        select(LeadCustomFieldDefinition.label).where(
            LeadCustomFieldDefinition.tenant_id == ctx.tenant_id,
            LeadCustomFieldDefinition.required.is_(True),
            ~exists().where(
                LeadCustomFieldValue.tenant_id == ctx.tenant_id,
                LeadCustomFieldValue.lead_id == lead_id,
                LeadCustomFieldValue.field_id == LeadCustomFieldDefinition.id,
            ),
        )
    ).all()
    if missing:
        raise AppError(
            f"{missing[0]} is required.", code="invalid_field", details={"field": missing[0]}
        )


# ------------------------------------------------------------------ duplicates


@dataclass(frozen=True)
class DuplicateCandidate:
    lead: Lead
    matched_on: list[str]


def find_duplicates(
    db: Session,
    tenant_id: uuid.UUID,
    phone: str | None,
    email: str | None,
    exclude: uuid.UUID | None = None,
) -> list[DuplicateCandidate]:
    """Tenant-scoped exact match on normalised phone (E.164) or lower-cased email."""
    conds = []
    if phone:
        conds.append(Lead.phone_e164 == phone)
    if email:
        conds.append(Lead.email == email)
    if not conds:
        return []
    stmt = select(Lead).where(Lead.tenant_id == tenant_id, or_(*conds)).limit(10)
    if exclude is not None:
        stmt = stmt.where(Lead.id != exclude)
    out = []
    for lead in db.scalars(stmt):
        matched = [
            k
            for k, ok in (
                ("phone", phone and lead.phone_e164 == phone),
                ("email", email and lead.email == email),
            )
            if ok
        ]
        out.append(DuplicateCandidate(lead, matched))
    return out


class DuplicateLeadError(AppError):
    status_code = 409
    code = "duplicate_lead"


def display_name(lead: Lead) -> str:
    return (
        lead.display_name
        or " ".join(p for p in (lead.first_name, lead.last_name) if p)
        or lead.company_name
        or lead.email
        or lead.phone_e164
        or "Unnamed lead"
    )


# ------------------------------------------------------------------ create / update / archive


def create_lead(ctx: TenantContext, data: dict[str, Any], *, allow_duplicate: bool) -> Lead:
    region = n.default_region(ctx.tenant.settings)
    lead = Lead(
        tenant_id=ctx.tenant_id,
        created_by_user_id=ctx.user_id,
        source=data.get("source") or "manual",
    )
    apply_fields(ctx, lead, data, region)
    from app.services.privacy.service import apply_suppression  # Phase 20: erased stays uncallable

    apply_suppression(ctx.db, ctx.tenant_id, lead)
    # Consent is never implied by creation; DNC may be set (it is the restrictive choice).
    if data.get("assigned_user_id") is not None:
        if not ctx.can("crm.leads.assign") and data["assigned_user_id"] != ctx.user_id:
            raise ForbiddenError(
                "You can only assign new leads to yourself.", code="assign_forbidden"
            )
        lead.assigned_user_id = validate_assignee(ctx, data["assigned_user_id"])
    elif (
        not ctx.can("crm.leads.assign")
        and ctx.can("crm.leads.edit_assigned")
        and not ctx.can("crm.leads.edit_all")
    ):
        lead.assigned_user_id = ctx.user_id  # agents own what they create
    dups = find_duplicates(ctx.db, ctx.tenant_id, lead.phone_e164, lead.email)
    if dups and not allow_duplicate:
        raise DuplicateLeadError(
            "A lead with the same phone or email already exists.",
            details={
                "candidates": [
                    {
                        "id": str(d.lead.id),
                        "name": display_name(d.lead),
                        "matched_on": d.matched_on,
                        "archived": d.lead.archived_at is not None,
                    }
                    for d in dups
                ]
            },
        )
    ctx.db.add(lead)
    ctx.db.flush()
    apply_custom_fields(ctx, lead, data.get("custom_fields"))
    check_required_custom_fields(ctx, lead.id)
    if data.get("tag_ids"):
        set_tags(ctx, lead, data["tag_ids"], record=False)
    record_activity(
        ctx.db,
        ctx.tenant_id,
        lead,
        "lead.created",
        ctx.user_id,
        {"source": lead.source, "duplicate_override": bool(dups)},
    )
    ctx.db.commit()
    return lead


def update_lead(
    ctx: TenantContext, lead_id: uuid.UUID, data: dict[str, Any], *, allow_duplicate: bool
) -> Lead:
    lead = get_lead(ctx, lead_id)
    require_edit(ctx, lead)
    if lead.archived_at is not None:
        raise AppError("Restore the lead before editing it.", code="lead_archived")
    old_status, old_assignee = lead.status, lead.assigned_user_id
    changes = apply_fields(ctx, lead, data, n.default_region(ctx.tenant.settings))
    if "assigned_user_id" in data and data["assigned_user_id"] != lead.assigned_user_id:
        if not ctx.can("crm.leads.assign"):
            raise ForbiddenError("You cannot reassign leads.", code="assign_forbidden")
        lead.assigned_user_id = validate_assignee(ctx, data["assigned_user_id"])
    if {"phone_e164", "email"} & set(changes):
        dups = find_duplicates(
            ctx.db,
            ctx.tenant_id,
            lead.phone_e164 if "phone_e164" in changes else None,
            lead.email if "email" in changes else None,
            exclude=lead.id,
        )
        if dups and not allow_duplicate:
            ctx.db.rollback()
            raise DuplicateLeadError(
                "Another lead already uses this phone or email.",
                details={
                    "candidates": [
                        {
                            "id": str(d.lead.id),
                            "name": display_name(d.lead),
                            "matched_on": d.matched_on,
                            "archived": d.lead.archived_at is not None,
                        }
                        for d in dups
                    ]
                },
            )
    custom_changed = apply_custom_fields(ctx, lead, data.get("custom_fields"))
    ctx.db.flush()
    check_required_custom_fields(ctx, lead.id)
    if lead.status != old_status:
        record_activity(
            ctx.db,
            ctx.tenant_id,
            lead,
            "lead.status_changed",
            ctx.user_id,
            {"from": old_status, "to": lead.status},
        )
    if lead.assigned_user_id != old_assignee:
        record_activity(
            ctx.db,
            ctx.tenant_id,
            lead,
            "lead.assigned",
            ctx.user_id,
            {
                "from": str(old_assignee) if old_assignee else None,
                "to": str(lead.assigned_user_id) if lead.assigned_user_id else None,
            },
        )
    if changes.get("do_not_contact"):
        record_activity(
            ctx.db, ctx.tenant_id, lead, "lead.dnc_set", ctx.user_id, {"reason": lead.dnc_reason}
        )
    fields = sorted(
        (set(changes) - {"status", "do_not_contact"}) | {f"custom.{k}" for k in custom_changed}
    )
    if fields:
        record_activity(
            ctx.db, ctx.tenant_id, lead, "lead.updated", ctx.user_id, {"fields": fields}
        )
    ctx.db.commit()
    return lead


def set_archived(ctx: TenantContext, lead: Lead, archived: bool) -> bool:
    if (lead.archived_at is not None) == archived:
        return False
    lead.archived_at = utcnow() if archived else None
    record_activity(
        ctx.db, ctx.tenant_id, lead, "lead.archived" if archived else "lead.restored", ctx.user_id
    )
    return True


def hard_delete(ctx: TenantContext, lead_id: uuid.UUID) -> None:
    """Retention policy: only archived leads; cascades notes, history, tags, values."""
    lead = get_lead(ctx, lead_id)
    if lead.archived_at is None:
        raise AppError("Archive the lead before deleting it permanently.", code="lead_not_archived")
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "crm.lead.deleted",
        actor_user_id=ctx.user_id,
        resource_type="lead",
        resource_id=lead.id,
    )
    ctx.db.delete(lead)
    ctx.db.commit()


def set_dnc(ctx: TenantContext, lead_id: uuid.UUID, do_not_contact: bool, reason: str) -> Lead:
    lead = get_lead(ctx, lead_id)
    reason = n.clean_text(reason, "reason", 200) or ""
    if len(reason) < 3:
        raise n.FieldError("reason", "Give a reason (at least 3 characters).")
    if do_not_contact:
        require_edit(ctx, lead)
        if lead.do_not_contact:
            return lead
        lead.do_not_contact, lead.dnc_at, lead.dnc_reason = True, utcnow(), reason
        record_activity(
            ctx.db, ctx.tenant_id, lead, "lead.dnc_set", ctx.user_id, {"reason": reason}
        )
    else:
        ctx.require("crm.dnc.manage")
        if not lead.do_not_contact:
            return lead
        lead.do_not_contact, lead.dnc_at, lead.dnc_reason = False, None, None
        record_activity(
            ctx.db, ctx.tenant_id, lead, "lead.dnc_cleared", ctx.user_id, {"reason": reason}
        )
        record_tenant_event(
            ctx.db,
            ctx.tenant_id,
            "crm.dnc.cleared",
            actor_user_id=ctx.user_id,
            resource_type="lead",
            resource_id=lead.id,
            details={"reason": reason},
        )
    ctx.db.commit()
    return lead


def set_consent(
    ctx: TenantContext,
    lead_id: uuid.UUID,
    *,
    status: str,
    source: str | None,
    scope: str | None,
    at: datetime | None,
) -> Lead:
    ctx.require("crm.dnc.manage")
    if status not in CONSENT_STATUSES:
        raise n.FieldError("status", "Unknown consent status.")
    lead = get_lead(ctx, lead_id)
    if status == "granted" and not (source and source.strip()):
        raise n.FieldError("source", "Record where the consent came from (evidence).")
    old = lead.consent_status
    lead.consent_status = status
    lead.consent_source = n.clean_text(source, "source", 200)
    lead.consent_scope = n.clean_text(scope, "scope", 100)
    lead.consent_at = (at or utcnow()) if status != "unknown" else None
    record_activity(
        ctx.db,
        ctx.tenant_id,
        lead,
        "lead.consent_updated",
        ctx.user_id,
        {"from": old, "to": status, "scope": lead.consent_scope},
    )
    ctx.db.commit()
    return lead


# ------------------------------------------------------------------ tags on leads


def set_tags(
    ctx: TenantContext, lead: Lead, tag_ids: list[uuid.UUID], *, record: bool = True
) -> list[LeadTag]:
    tags = list(
        ctx.db.scalars(
            select(LeadTag).where(LeadTag.tenant_id == ctx.tenant_id, LeadTag.id.in_(tag_ids))
        )
    )
    if len(tags) != len(set(tag_ids)):
        raise AppError("Unknown tag.", code="tag_not_found")
    current = set(
        ctx.db.scalars(
            select(LeadTagAssignment.tag_id).where(
                LeadTagAssignment.tenant_id == ctx.tenant_id, LeadTagAssignment.lead_id == lead.id
            )
        )
    )
    wanted = {t.id for t in tags}
    for tid in wanted - current:
        ctx.db.add(LeadTagAssignment(tenant_id=ctx.tenant_id, lead_id=lead.id, tag_id=tid))
    if current - wanted:
        ctx.db.execute(
            delete(LeadTagAssignment).where(
                LeadTagAssignment.tenant_id == ctx.tenant_id,
                LeadTagAssignment.lead_id == lead.id,
                LeadTagAssignment.tag_id.in_(current - wanted),
            )
        )
    if record and wanted != current:
        names = {t.id: t.name for t in tags}
        record_activity(
            ctx.db,
            ctx.tenant_id,
            lead,
            "lead.tags_changed",
            ctx.user_id,
            {
                "added": sorted(names[t] for t in wanted - current),
                "removed_count": len(current - wanted),
            },
        )
    return tags


def tags_for(
    db: Session, tenant_id: uuid.UUID, lead_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[LeadTag]]:
    out: dict[uuid.UUID, list[LeadTag]] = {i: [] for i in lead_ids}
    if not lead_ids:
        return out
    rows = db.execute(
        select(LeadTagAssignment.lead_id, LeadTag)
        .join(
            LeadTag,
            and_(
                LeadTag.id == LeadTagAssignment.tag_id,
                LeadTag.tenant_id == LeadTagAssignment.tenant_id,
            ),
        )
        .where(LeadTagAssignment.tenant_id == tenant_id, LeadTagAssignment.lead_id.in_(lead_ids))
        .order_by(func.lower(LeadTag.name))
    ).all()
    for lead_id, tag in rows:
        out[lead_id].append(tag)
    return out


def custom_values_for(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> dict[str, Any]:
    rows = db.execute(
        select(LeadCustomFieldDefinition.field_key, LeadCustomFieldValue.value)
        .join(
            LeadCustomFieldDefinition,
            and_(
                LeadCustomFieldDefinition.id == LeadCustomFieldValue.field_id,
                LeadCustomFieldDefinition.tenant_id == LeadCustomFieldValue.tenant_id,
            ),
        )
        .where(LeadCustomFieldValue.tenant_id == tenant_id, LeadCustomFieldValue.lead_id == lead_id)
    ).all()
    return {k: v for k, v in rows}


def user_names(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    return {
        r[0]: r[1]
        for r in db.execute(select(User.id, User.full_name).where(User.id.in_(clean))).all()
    }


# ------------------------------------------------------------------ listing

SortKey = Literal[
    "created_at", "updated_at", "name", "status", "assignee", "next_action", "last_activity"
]
_STATUS_ORDER = {s: i for i, s in enumerate(LEAD_STATUSES)}


@dataclass
class LeadFilters:
    q: str | None = None
    status: list[str] = field(default_factory=list)
    assigned: str | None = None  # user uuid | "me" | "unassigned"
    source: list[str] = field(default_factory=list)
    tag_ids: list[uuid.UUID] = field(default_factory=list)
    language: str | None = None
    eligibility: list[str] = field(default_factory=list)
    dnc: bool | None = None
    archived: Literal["active", "archived", "all"] = "active"
    created_from: date | None = None
    created_to: date | None = None
    updated_from: date | None = None
    updated_to: date | None = None
    next_action: Literal["overdue", "today", "upcoming", "none"] | None = None
    custom_key: str | None = None
    custom_value: str | None = None


def _day_bounds(d: date, end: bool) -> datetime:
    return datetime.combine(d + (timedelta(days=1) if end else timedelta()), time.min, tzinfo=UTC)


def filtered_query(ctx: TenantContext, f: LeadFilters) -> Select[Lead]:
    stmt = select(Lead).where(Lead.tenant_id == ctx.tenant_id)
    if f.archived == "active":
        stmt = stmt.where(Lead.archived_at.is_(None))
    elif f.archived == "archived":
        stmt = stmt.where(Lead.archived_at.is_not(None))
    if f.q:
        q = f.q.strip()[:100]
        try:
            stmt = stmt.where(Lead.id == uuid.UUID(q))
        except ValueError:
            escaped = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            digits = re.sub(r"\D", "", q)
            conds = [Lead.search_text.like(f"%{escaped}%", escape="\\")]
            # Phone matching only for phone-like queries (digits and + - ( ) . space), so
            # "Bilal123" doesn't match every number containing 123.
            if len(digits) >= 4 and re.fullmatch(r"[\d\s+\-().]+", q):
                conds.append(Lead.phone_e164.like(f"%{digits}%"))
            stmt = stmt.where(or_(*conds))
    if f.status:
        stmt = stmt.where(Lead.status.in_(f.status))
    if f.assigned == "me":
        stmt = stmt.where(Lead.assigned_user_id == ctx.user_id)
    elif f.assigned == "unassigned":
        stmt = stmt.where(Lead.assigned_user_id.is_(None))
    elif f.assigned:
        try:
            stmt = stmt.where(Lead.assigned_user_id == uuid.UUID(f.assigned))
        except ValueError:
            raise AppError("Invalid assignee filter.", code="invalid_filter") from None
    if f.source:
        stmt = stmt.where(Lead.source.in_(f.source))
    if f.tag_ids:
        stmt = stmt.where(
            exists().where(
                LeadTagAssignment.tenant_id == ctx.tenant_id,
                LeadTagAssignment.lead_id == Lead.id,
                LeadTagAssignment.tag_id.in_(f.tag_ids),
            )
        )
    if f.language:
        stmt = stmt.where(Lead.preferred_language == f.language)
    if f.eligibility:
        stmt = stmt.where(Lead.contact_eligibility.in_(f.eligibility))
    if f.dnc is not None:
        stmt = stmt.where(Lead.do_not_contact.is_(f.dnc))
    for col, frm, to in (
        (Lead.created_at, f.created_from, f.created_to),
        (Lead.updated_at, f.updated_from, f.updated_to),
    ):
        if frm:
            stmt = stmt.where(col >= _day_bounds(frm, False))
        if to:
            stmt = stmt.where(col < _day_bounds(to, True))
    now = utcnow()
    if f.next_action == "overdue":
        stmt = stmt.where(Lead.next_action_at < now)
    elif f.next_action == "today":
        stmt = stmt.where(
            Lead.next_action_at >= now.replace(hour=0, minute=0, second=0, microsecond=0),
            Lead.next_action_at
            < now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1),
        )
    elif f.next_action == "upcoming":
        stmt = stmt.where(Lead.next_action_at >= now)
    elif f.next_action == "none":
        stmt = stmt.where(Lead.next_action_at.is_(None))
    if f.custom_key:
        fdef = ctx.db.scalar(
            select(LeadCustomFieldDefinition).where(
                LeadCustomFieldDefinition.tenant_id == ctx.tenant_id,
                LeadCustomFieldDefinition.field_key == f.custom_key,
            )
        )
        if fdef is None:
            raise AppError("Unknown custom field filter.", code="invalid_filter")
        value: Any = (
            coerce_value(fdef, f.custom_value) if f.custom_value not in (None, "") else None
        )
        sub = exists().where(
            LeadCustomFieldValue.tenant_id == ctx.tenant_id,
            LeadCustomFieldValue.lead_id == Lead.id,
            LeadCustomFieldValue.field_id == fdef.id,
        )
        if value is None:
            stmt = stmt.where(sub)
        elif fdef.field_type == "multi_select":
            stmt = stmt.where(sub.where(LeadCustomFieldValue.value.contains(value)))
        else:
            stmt = stmt.where(sub.where(LeadCustomFieldValue.value == func.to_jsonb(value)))
    return stmt


def list_leads(
    ctx: TenantContext,
    f: LeadFilters,
    *,
    sort: SortKey,
    direction: Literal["asc", "desc"],
    page: int,
    page_size: int,
) -> tuple[list[Lead], int]:
    page_size = max(1, min(page_size, PAGE_SIZE_MAX))
    base = filtered_query(ctx, f)
    total = int(
        ctx.db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0
    )
    name_expr = func.lower(
        func.coalesce(
            Lead.display_name,
            func.concat_ws(" ", Lead.first_name, Lead.last_name),
            Lead.company_name,
            Lead.email,
            Lead.phone_e164,
        )
    )
    keys = {
        "created_at": Lead.created_at,
        "updated_at": Lead.updated_at,
        "name": name_expr,
        "status": Lead.status,
        "assignee": Lead.assigned_user_id,
        "next_action": Lead.next_action_at,
        "last_activity": Lead.last_activity_at,
    }
    col = keys[sort]
    ordered = col.asc().nulls_last() if direction == "asc" else col.desc().nulls_last()
    tiebreak = Lead.id.asc() if direction == "asc" else Lead.id.desc()  # stable pagination
    rows = list(
        ctx.db.scalars(
            base.order_by(ordered, tiebreak).offset((max(page, 1) - 1) * page_size).limit(page_size)
        )
    )
    return rows, total


# ------------------------------------------------------------------ notes & activity


def add_note(ctx: TenantContext, lead_id: uuid.UUID, body: str) -> LeadNote:
    lead = get_lead(ctx, lead_id)
    body = body.strip()
    if not 1 <= len(body) <= 5000:
        raise n.FieldError("body", "Notes must be 1-5000 characters.")
    note = LeadNote(tenant_id=ctx.tenant_id, lead_id=lead.id, author_user_id=ctx.user_id, body=body)
    ctx.db.add(note)
    record_activity(ctx.db, ctx.tenant_id, lead, "lead.note_added", ctx.user_id)
    ctx.db.commit()
    return note


def delete_note(ctx: TenantContext, lead_id: uuid.UUID, note_id: uuid.UUID) -> None:
    note = ctx.db.scalar(
        select(LeadNote).where(
            LeadNote.id == note_id, LeadNote.lead_id == lead_id, LeadNote.tenant_id == ctx.tenant_id
        )
    )
    if note is None:
        raise NotFoundError("Note not found.", code="note_not_found")
    if note.author_user_id != ctx.user_id and not ctx.can("crm.leads.edit_all"):
        raise ForbiddenError("You can only delete your own notes.", code="note_delete_forbidden")
    lead = get_lead(ctx, lead_id)
    ctx.db.delete(note)
    record_activity(ctx.db, ctx.tenant_id, lead, "lead.note_deleted", ctx.user_id)
    ctx.db.commit()


def list_notes(ctx: TenantContext, lead_id: uuid.UUID) -> list[LeadNote]:
    get_lead(ctx, lead_id)
    return list(
        ctx.db.scalars(
            select(LeadNote)
            .where(LeadNote.tenant_id == ctx.tenant_id, LeadNote.lead_id == lead_id)
            .order_by(LeadNote.created_at.desc())
            .limit(200)
        )
    )


def list_activity(
    ctx: TenantContext, lead_id: uuid.UUID, before: datetime | None, limit: int
) -> tuple[list[LeadActivityEvent], datetime | None]:
    get_lead(ctx, lead_id)
    stmt = (
        select(LeadActivityEvent)
        .where(LeadActivityEvent.tenant_id == ctx.tenant_id, LeadActivityEvent.lead_id == lead_id)
        .order_by(LeadActivityEvent.created_at.desc(), LeadActivityEvent.id.desc())
        .limit(limit + 1)
    )
    if before:
        stmt = stmt.where(LeadActivityEvent.created_at < before)
    rows = list(ctx.db.scalars(stmt))
    page = rows[:limit]
    return page, (page[-1].created_at if len(rows) > limit and page else None)


# ------------------------------------------------------------------ bulk

BulkAction = Literal["assign", "status", "add_tags", "remove_tags", "archive", "restore", "set_dnc"]


@dataclass
class BulkResult:
    matched: int = 0
    succeeded: int = 0
    failed: list[dict[str, str]] = field(default_factory=list)


def bulk(
    ctx: TenantContext,
    *,
    lead_ids: list[uuid.UUID] | None,
    filters: LeadFilters | None,
    action: BulkAction,
    params: dict[str, Any],
) -> BulkResult:
    if lead_ids:
        if len(lead_ids) > BULK_IDS_MAX:
            raise AppError(f"Select at most {BULK_IDS_MAX} leads.", code="bulk_limit")
        leads = list(
            ctx.db.scalars(
                select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id.in_(lead_ids))
            )
        )
    elif filters is not None:
        stmt = filtered_query(ctx, filters)
        count = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        if count > BULK_FILTER_MAX:
            raise AppError(
                f"This filter matches {count} leads; narrow it to {BULK_FILTER_MAX} or fewer.",
                code="bulk_limit",
                details={"matched": count},
            )
        leads = list(ctx.db.scalars(stmt))
    else:
        raise AppError("Select leads or a filter.", code="bulk_empty")

    perm = {
        "assign": "crm.leads.assign",
        "archive": "crm.leads.archive",
        "restore": "crm.leads.archive",
    }.get(action)
    if perm:
        ctx.require(perm)
    result = BulkResult(matched=len(leads))
    found = {lead.id for lead in leads}
    result.failed.extend(
        {"id": str(i), "reason": "not_found"} for i in (lead_ids or []) if i not in found
    )

    tag_objs: list[LeadTag] = []
    if action in ("add_tags", "remove_tags"):
        tag_ids = [uuid.UUID(str(t)) for t in params.get("tag_ids") or []]
        tag_objs = list(
            ctx.db.scalars(
                select(LeadTag).where(LeadTag.tenant_id == ctx.tenant_id, LeadTag.id.in_(tag_ids))
            )
        )
        if not tag_ids or len(tag_objs) != len(set(tag_ids)):
            raise AppError("Unknown tag.", code="tag_not_found")
    assignee = (
        validate_assignee(ctx, uuid.UUID(str(params["user_id"])) if params.get("user_id") else None)
        if action == "assign"
        else None
    )
    if action == "status" and params.get("status") not in LEAD_STATUSES:
        raise n.FieldError("status", "Unknown status.")

    for lead in leads:
        if action not in ("archive", "restore", "assign") and not can_edit(ctx, lead):
            result.failed.append({"id": str(lead.id), "reason": "forbidden"})
            continue
        if action == "assign":
            if lead.assigned_user_id != assignee:
                old = lead.assigned_user_id
                lead.assigned_user_id = assignee
                record_activity(
                    ctx.db,
                    ctx.tenant_id,
                    lead,
                    "lead.assigned",
                    ctx.user_id,
                    {
                        "from": str(old) if old else None,
                        "to": str(assignee) if assignee else None,
                        "bulk": True,
                    },
                )
        elif action == "status":
            if lead.status != params["status"]:
                record_activity(
                    ctx.db,
                    ctx.tenant_id,
                    lead,
                    "lead.status_changed",
                    ctx.user_id,
                    {"from": lead.status, "to": params["status"], "bulk": True},
                )
                lead.status = params["status"]
        elif action == "add_tags":
            current = set(
                ctx.db.scalars(
                    select(LeadTagAssignment.tag_id).where(
                        LeadTagAssignment.tenant_id == ctx.tenant_id,
                        LeadTagAssignment.lead_id == lead.id,
                    )
                )
            )
            added = [t for t in tag_objs if t.id not in current]
            for t in added:
                ctx.db.add(LeadTagAssignment(tenant_id=ctx.tenant_id, lead_id=lead.id, tag_id=t.id))
            if added:
                record_activity(
                    ctx.db,
                    ctx.tenant_id,
                    lead,
                    "lead.tags_changed",
                    ctx.user_id,
                    {"added": [t.name for t in added], "removed_count": 0, "bulk": True},
                )
        elif action == "remove_tags":
            removed = ctx.db.execute(
                delete(LeadTagAssignment).where(
                    LeadTagAssignment.tenant_id == ctx.tenant_id,
                    LeadTagAssignment.lead_id == lead.id,
                    LeadTagAssignment.tag_id.in_([t.id for t in tag_objs]),
                )
            ).rowcount  # type: ignore[attr-defined]  # DML returns CursorResult
            if removed:
                record_activity(
                    ctx.db,
                    ctx.tenant_id,
                    lead,
                    "lead.tags_changed",
                    ctx.user_id,
                    {"added": [], "removed_count": int(removed), "bulk": True},
                )
        elif action in ("archive", "restore"):
            set_archived(ctx, lead, action == "archive")
        elif action == "set_dnc" and not lead.do_not_contact:
            lead.do_not_contact, lead.dnc_at = True, utcnow()
            lead.dnc_reason = (
                n.clean_text(params.get("reason"), "reason", 200) or "Bulk do-not-contact"
            )
            record_activity(
                ctx.db,
                ctx.tenant_id,
                lead,
                "lead.dnc_set",
                ctx.user_id,
                {"reason": lead.dnc_reason, "bulk": True},
            )
        result.succeeded += 1
    ctx.db.commit()
    return result


# ------------------------------------------------------------------ export

EXPORT_COLUMNS: Final = (
    "id",
    "name",
    "first_name",
    "last_name",
    "phone",
    "email",
    "company",
    "job_title",
    "status",
    "priority",
    "source",
    "source_detail",
    "preferred_language",
    "assigned_to",
    "tags",
    "contact_eligibility",
    "do_not_contact",
    "consent_status",
    "next_action_at",
    "created_at",
)
_FORMULA_PREFIXES: Final = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: Any) -> str:
    """Neutralise spreadsheet formula injection (OWASP): prefix risky cells with '."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(_FORMULA_PREFIXES) else text


def export_rows(
    ctx: TenantContext, *, lead_ids: list[uuid.UUID] | None, filters: LeadFilters | None
) -> tuple[int, Iterator[str]]:
    stmt = (
        select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id.in_(lead_ids))
        if lead_ids
        else filtered_query(ctx, filters or LeadFilters())
    )
    count = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    if count > EXPORT_MAX:
        raise AppError(
            f"Exports are limited to {EXPORT_MAX} leads; narrow the filter.", code="export_limit"
        )
    leads = list(ctx.db.scalars(stmt.order_by(Lead.created_at, Lead.id)))
    names = user_names(ctx.db, {lead.assigned_user_id for lead in leads})
    tags = tags_for(ctx.db, ctx.tenant_id, [lead.id for lead in leads])
    full = ctx.can("crm.leads.contact_details")
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "crm.export",
        actor_user_id=ctx.user_id,
        resource_type="lead",
        details={"rows": count, "selection": "ids" if lead_ids else "filter"},
    )
    ctx.db.commit()

    def gen() -> Iterator[str]:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(EXPORT_COLUMNS)
        for lead in leads:
            w.writerow(
                [
                    safe_cell(v)
                    for v in (
                        lead.id,
                        display_name(lead),
                        lead.first_name,
                        lead.last_name,
                        lead.phone_e164 if full else n.mask_phone(lead.phone_e164),
                        lead.email if full else n.mask_email(lead.email),
                        lead.company_name,
                        lead.job_title,
                        lead.status,
                        lead.priority,
                        lead.source,
                        lead.source_detail,
                        lead.preferred_language,
                        names.get(lead.assigned_user_id, "") if lead.assigned_user_id else "",
                        "; ".join(t.name for t in tags.get(lead.id, [])),
                        lead.contact_eligibility,
                        "yes" if lead.do_not_contact else "no",
                        lead.consent_status,
                        lead.next_action_at.isoformat() if lead.next_action_at else "",
                        lead.created_at.isoformat(),
                    )
                ]
            )
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()
        if not leads:
            yield buf.getvalue()

    return count, gen()


# ------------------------------------------------------------------ overview


def overview(ctx: TenantContext) -> dict[str, Any]:
    t, db = ctx.tenant_id, ctx.db
    active = and_(Lead.tenant_id == t, Lead.archived_at.is_(None))

    def count(*conds: Any) -> int:
        return int(db.scalar(select(func.count()).select_from(Lead).where(active, *conds)) or 0)

    by_status = dict(
        db.execute(select(Lead.status, func.count()).where(active).group_by(Lead.status)).all()
    )
    return {
        "total": sum(by_status.values()),
        "by_status": {s: int(by_status.get(s, 0)) for s in LEAD_STATUSES},
        "unassigned": count(Lead.assigned_user_id.is_(None)),
        "assigned_to_me": count(Lead.assigned_user_id == ctx.user_id),
        "do_not_contact": count(Lead.do_not_contact.is_(True)),
        "eligible": count(Lead.contact_eligibility == "eligible"),
        "follow_ups_due": count(Lead.next_action_at <= utcnow()),
        "new_last_7_days": count(Lead.created_at >= utcnow() - timedelta(days=7)),
        "archived": int(
            db.scalar(
                select(func.count())
                .select_from(Lead)
                .where(Lead.tenant_id == t, Lead.archived_at.is_not(None))
            )
            or 0
        ),
    }


def update_archived(ctx: TenantContext, lead_id: uuid.UUID, archived: bool) -> Lead:
    lead = get_lead(ctx, lead_id)
    set_archived(ctx, lead, archived)
    ctx.db.commit()
    return lead
