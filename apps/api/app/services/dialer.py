"""Phase 7 — manual dialer.

Thin layer over Phase 5 (CRM) and Phase 6 (telephony): every call is placed through
`telephony.service.initiate_call` (all policy checks live there), and the dialer adds
per-user settings, destination validation, contact context, notes, dispositions,
follow-ups and favorites. Nothing here contacts a provider directly.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final

import phonenumbers
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext
from app.db.models_crm import Lead, LeadActivityEvent
from app.db.models_dialer import (
    DISPOSITION_CODES,
    CallDisposition,
    CallFollowUp,
    CallNote,
    DialerFavorite,
    DialerSettings,
)
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.services.crm import leads as crm
from app.services.crm import normalize
from app.services.telephony import service as tel
from app.services.telephony.adapters.twilio import mask_e164
from app.services.telephony.lifecycle import TERMINAL, is_terminal
from app.services.tenant_audit import record_tenant_event
from app.services.tenant_service import valid_timezone

NOTE_MAX: Final = 2000
FAVORITES_MAX: Final = 50
ACTIVE_WINDOW: Final = timedelta(hours=6)
FOLLOW_UP_MAX_AHEAD: Final = timedelta(days=366)
DIALABLE: Final = re.compile(r"^[0-9+*#()\-.\s]{1,40}$")


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, resource_id: uuid.UUID | None, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="telephony_call" if event.startswith("dialer.") else "dialer",
        resource_id=resource_id,
        details=details,
    )


# ------------------------------------------------------------------ settings & config


def get_settings_row(ctx: TenantContext) -> DialerSettings | None:
    return ctx.db.scalar(
        select(DialerSettings).where(
            DialerSettings.tenant_id == ctx.tenant_id, DialerSettings.user_id == ctx.user_id
        )
    )


def region_for(ctx: TenantContext) -> str | None:
    return normalize.default_region(ctx.tenant.settings)


def _usable_provider(p: TelephonyProvider) -> str | None:
    """None when the provider can place calls, else the reason it can't."""
    if p.deleted_at is not None:
        return "Removed."
    if not p.enabled:
        return "Not activated. Test and activate it under Telecom."
    if p.status not in ("connected", "degraded"):
        return f"Provider is {p.status.replace('_', ' ')}."
    if not p.capabilities.get("outbound_calls"):
        return "Provider does not support outbound calls."
    return None


def _usable_number(n: TelephonyNumber) -> str | None:
    if n.status != "active":
        return f"Number is {n.status}."
    if not n.enabled:
        return "Turned off for calling under Telecom → Numbers."
    if not n.capabilities.get("outbound"):
        return "No outbound voice on this number."
    return None


def update_settings(ctx: TenantContext, changes: dict[str, Any]) -> DialerSettings:
    row = get_settings_row(ctx)
    if row is None:
        row = DialerSettings(tenant_id=ctx.tenant_id, user_id=ctx.user_id)
        ctx.db.add(row)
    changed: list[str] = []
    if "bridge_phone" in changes:
        raw = changes["bridge_phone"]
        value = normalize.normalize_phone(raw, region_for(ctx)) if raw else None
        if value and _dnc_lead(ctx, value):
            raise AppError(
                "That number belongs to a do-not-contact lead and can't be a bridge phone.",
                code="invalid_bridge_phone",
            )
        if value != row.bridge_phone_e164:
            row.bridge_phone_e164 = value
            changed.append("bridge_phone")
    if "preferred_channel" in changes and changes["preferred_channel"] != row.preferred_channel:
        row.preferred_channel = changes["preferred_channel"]
        changed.append("preferred_channel")
    for key in ("default_provider_id", "default_number_id"):
        if key in changes and changes[key] != getattr(row, key):
            setattr(row, key, changes[key])
            changed.append(key)
    if row.default_provider_id is not None:
        tel.get_provider(ctx, row.default_provider_id)  # 404 when not in this workspace
    if row.default_number_id is not None:
        n = tel.get_number(ctx, row.default_number_id)
        if row.default_provider_id is not None and n.provider_id != row.default_provider_id:
            raise AppError(
                "The default number belongs to another provider.", code="invalid_default"
            )
    if changed:
        # The bridge phone is the one value with outward effect (it gets rung), so it's
        # audited — masked, like every phone number in the audit log.
        _audit(
            ctx,
            "dialer.settings.updated",
            None,
            changed=changed,
            bridge_phone=mask_e164(row.bridge_phone_e164),
        )
    ctx.db.commit()
    return row


def config(ctx: TenantContext) -> dict[str, Any]:
    settings = get_settings_row(ctx)
    providers = tel.list_providers(ctx)
    numbers = tel.list_numbers(ctx)
    out: list[dict[str, Any]] = []
    usable_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
    for p in providers:
        reason = _usable_provider(p)
        nums = []
        for n in numbers:
            if n.provider_id != p.id or n.status == "released":
                continue
            n_reason = _usable_number(n)
            if reason is None and n_reason is None:
                usable_pairs.append((p.id, n.id))
            nums.append(
                {
                    "id": n.id,
                    "number": n.number_e164,
                    "label": n.display_label,
                    "country": n.country,
                    "usable": n_reason is None,
                    "reason": n_reason,
                }
            )
        out.append(
            {
                "id": p.id,
                "display_name": p.display_name,
                "provider_key": p.provider_key,
                "environment": p.environment,
                "status": p.status,
                "usable": reason is None,
                "reason": reason,
                "phone_bridge": bool(p.capabilities.get("phone_bridge")),
                "softphone": bool(
                    p.capabilities.get("softphone") and p.config_public.get("softphone")
                ),
                "hangup": bool(p.capabilities.get("hangup")),
                "numbers": nums,
            }
        )

    # Default-selection policy (spec §5.2): the user's own saved default if it is still
    # usable; otherwise the only usable provider+number; otherwise nothing (user picks).
    default: tuple[uuid.UUID, uuid.UUID] | None = None
    if settings and settings.default_provider_id and settings.default_number_id:
        pair = (settings.default_provider_id, settings.default_number_id)
        default = pair if pair in usable_pairs else None
    if default is None and len(usable_pairs) == 1:
        default = usable_pairs[0]

    bridge = settings.bridge_phone_e164 if settings else None
    any_bridge = any(p["usable"] and p["phone_bridge"] for p in out)
    any_soft = any(p["usable"] and p["softphone"] for p in out)
    channels = {
        "phone_bridge": {
            "available": any_bridge and bool(bridge),
            "reason": None
            if any_bridge and bridge
            else (
                "Add your bridge phone number in dialer settings."
                if any_bridge
                else "No active provider supports phone-bridge calls."
            ),
        },
        "softphone": {
            "available": any_soft,
            "reason": None
            if any_soft
            else "Enable the browser softphone on an active provider (Telecom → provider).",
        },
    }
    preferred = settings.preferred_channel if settings else None
    if preferred not in channels or not channels[preferred]["available"]:
        preferred = next((k for k, v in channels.items() if v["available"]), None)
    return {
        "providers": out,
        "channels": channels,
        "default_channel": preferred,
        "default_provider_id": default[0] if default else None,
        "default_number_id": default[1] if default else None,
        "settings": {
            "bridge_phone": bridge,
            "preferred_channel": settings.preferred_channel if settings else None,
            "default_provider_id": settings.default_provider_id if settings else None,
            "default_number_id": settings.default_number_id if settings else None,
        },
        "default_region": region_for(ctx),
        "timezone": str(ctx.tenant.settings.get("timezone") or "UTC"),
    }


# ------------------------------------------------------------------ destination


def _dnc_lead(ctx: TenantContext, e164: str) -> bool:
    return bool(
        ctx.db.scalar(
            select(func.count())
            .select_from(Lead)
            .where(
                Lead.tenant_id == ctx.tenant_id,
                Lead.phone_e164 == e164,
                Lead.contact_eligibility == "restricted",
            )
        )
    )


def validate_destination(ctx: TenantContext, raw: str, region: str | None) -> dict[str, Any]:
    """Normalise to E.164. Never guesses a country: without a leading + the workspace
    region (or the one the user picked) is used, and with neither the number is refused."""
    text = (raw or "").strip()
    region = (region or region_for(ctx) or "").upper() or None
    result: dict[str, Any] = {
        "input": text,
        "valid": False,
        "e164": None,
        "international": None,
        "national": None,
        "region": None,
        "number_type": None,
        "reason": None,
        "lead": None,
    }
    if not text:
        result["reason"] = "Enter a number."
        return result
    if not DIALABLE.fullmatch(text) or "*" in text or "#" in text:
        result["reason"] = (
            "Only digits and a leading + can be dialled (* and # are for in-call tones)."
        )
        return result
    if not text.startswith("+") and region is None:
        result["reason"] = "Include the country code (e.g. +91…) or choose a country."
        return result
    try:
        parsed = phonenumbers.parse(text, None if text.startswith("+") else region)
    except phonenumbers.NumberParseException:
        result["reason"] = "Not a recognisable phone number."
        return result
    if not phonenumbers.is_valid_number(parsed):
        result["reason"] = "This number is not valid for its country."
        return result
    e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    ntype = phonenumbers.number_type(parsed)
    result.update(
        valid=True,
        e164=e164,
        international=phonenumbers.format_number(
            parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL
        ),
        national=phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL),
        region=phonenumbers.region_code_for_number(parsed),
        number_type={
            phonenumbers.PhoneNumberType.MOBILE: "mobile",
            phonenumbers.PhoneNumberType.FIXED_LINE: "fixed_line",
            phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "fixed_line_or_mobile",
            phonenumbers.PhoneNumberType.TOLL_FREE: "toll_free",
            phonenumbers.PhoneNumberType.VOIP: "voip",
        }.get(ntype, "other"),
    )
    if ctx.can("dialer.search_contacts") and ctx.can("crm.leads.read"):
        lead = ctx.db.scalar(
            select(Lead)
            .where(
                Lead.tenant_id == ctx.tenant_id,
                Lead.phone_e164 == e164,
                Lead.archived_at.is_(None),
            )
            .order_by(Lead.updated_at.desc())
            .limit(1)
        )
        if lead is not None:
            result["lead"] = lead_summary(ctx, lead)
    return result


# ------------------------------------------------------------------ contacts


def _phone(ctx: TenantContext, e164: str | None) -> str | None:
    return e164 if ctx.can("crm.leads.contact_details") else normalize.mask_phone(e164)


def lead_summary(ctx: TenantContext, lead: Lead) -> dict[str, Any]:
    return {
        "id": lead.id,
        "name": crm.display_name(lead),
        "company": lead.company_name,
        "phone": _phone(ctx, lead.phone_e164),
        "phone_masked": not ctx.can("crm.leads.contact_details"),
        "status": lead.status,
        "eligibility": lead.contact_eligibility,
        "do_not_contact": lead.do_not_contact,
        "consent_status": lead.consent_status,
    }


def search_contacts(ctx: TenantContext, q: str, limit: int) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if len(q) < 2:
        return []
    stmt = crm.filtered_query(ctx, crm.LeadFilters(q=q)).where(Lead.phone_e164.is_not(None))
    rows = list(
        ctx.db.scalars(stmt.order_by(Lead.last_activity_at.desc().nulls_last()).limit(limit))
    )
    tags = crm.tags_for(ctx.db, ctx.tenant_id, [r.id for r in rows])
    names = crm.user_names(ctx.db, {r.assigned_user_id for r in rows})
    return [
        {
            **lead_summary(ctx, r),
            "assigned_to": names.get(r.assigned_user_id) if r.assigned_user_id else None,
            "tags": [{"name": t.name, "color": t.color_key} for t in tags.get(r.id, [])],
        }
        for r in rows
    ]


def contact_context(ctx: TenantContext, lead_id: uuid.UUID) -> dict[str, Any]:
    lead = crm.get_lead(ctx, lead_id, include_archived=False)
    tags = crm.tags_for(ctx.db, ctx.tenant_id, [lead.id]).get(lead.id, [])
    names = crm.user_names(ctx.db, {lead.assigned_user_id})
    calls_stmt = _visible(ctx, select(TelephonyCall)).where(TelephonyCall.contact_id == lead.id)
    calls = list(ctx.db.scalars(calls_stmt.order_by(TelephonyCall.created_at.desc()).limit(5)))
    activity = list(
        ctx.db.scalars(
            select(LeadActivityEvent)
            .where(
                LeadActivityEvent.tenant_id == ctx.tenant_id,
                LeadActivityEvent.lead_id == lead.id,
            )
            .order_by(LeadActivityEvent.created_at.desc())
            .limit(6)
        )
    )
    dispositions = _dispositions_for(ctx, [c.id for c in calls])
    return {
        **lead_summary(ctx, lead),
        "assigned_to": names.get(lead.assigned_user_id) if lead.assigned_user_id else None,
        "tags": [{"name": t.name, "color": t.color_key} for t in tags],
        "priority": lead.priority,
        "next_action_at": lead.next_action_at,
        "next_action_note": lead.next_action_note,
        "last_activity_at": lead.last_activity_at,
        "recent_calls": [
            {
                "id": c.id,
                "status": c.normalized_status,
                "created_at": c.created_at,
                "duration_seconds": c.duration_seconds,
                "disposition": dispositions.get(c.id),
            }
            for c in calls
        ],
        "recent_activity": [
            {"event_type": a.event_type, "created_at": a.created_at} for a in activity
        ],
    }


# ------------------------------------------------------------------ calls


def _visible(ctx: TenantContext, stmt: Select[Any]) -> Select[Any]:
    """Supervisors (telephony.calls.view) see every call; everyone else only their own."""
    stmt = stmt.where(TelephonyCall.tenant_id == ctx.tenant_id)
    if not ctx.can("telephony.calls.view"):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id == ctx.user_id)
    return stmt


def visible_call(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    call: TelephonyCall | None = ctx.db.scalar(
        _visible(ctx, select(TelephonyCall)).where(TelephonyCall.id == call_id)
    )
    if call is None:
        raise NotFoundError("Call not found.", code="call_not_found")
    return call


def place_call(
    ctx: TenantContext,
    limiter: RateLimiter,
    *,
    channel: str,
    provider_id: uuid.UUID,
    from_number_id: uuid.UUID,
    to: str | None,
    lead_id: uuid.UUID | None,
    idempotency_key: str,
) -> tuple[TelephonyCall, bool]:
    if not ctx.can("telephony.calls.initiate"):
        ctx.require("telephony.calls.initiate")
    settings = get_settings_row(ctx)
    if to and not to.strip().startswith("+"):
        to = validate_destination(ctx, to, None)["e164"] or to
    return tel.initiate_call(
        ctx,
        limiter,
        provider_id=provider_id,
        from_number_id=from_number_id,
        to=to,
        lead_id=lead_id,
        idempotency_key=idempotency_key,
        source_type="manual",
        channel=channel,
        agent_phone=settings.bridge_phone_e164 if settings else None,
    )


def active_call(ctx: TenantContext) -> TelephonyCall | None:
    return ctx.db.scalar(
        select(TelephonyCall)
        .where(
            TelephonyCall.tenant_id == ctx.tenant_id,
            TelephonyCall.initiated_by_user_id == ctx.user_id,
            TelephonyCall.source_type == "manual",
            TelephonyCall.normalized_status.not_in(TERMINAL),
            TelephonyCall.created_at >= now() - ACTIVE_WINDOW,
        )
        .order_by(TelephonyCall.created_at.desc())
        .limit(1)
    )


@dataclass
class CallFilters:
    status: str | None = None
    direction: str | None = None
    lead_id: uuid.UUID | None = None
    owner: str | None = None  # "me" | "all" | user uuid
    provider_id: uuid.UUID | None = None
    q: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    manual_only: bool = True


def recent_calls(
    ctx: TenantContext, f: CallFilters, page: int, page_size: int
) -> tuple[list[TelephonyCall], int]:
    stmt = _visible(ctx, select(TelephonyCall))
    if f.manual_only:
        stmt = stmt.where(TelephonyCall.source_type == "manual")
    if f.status == "active":
        stmt = stmt.where(TelephonyCall.normalized_status.not_in(TERMINAL))
    elif f.status:
        stmt = stmt.where(TelephonyCall.normalized_status == f.status)
    if f.direction:
        stmt = stmt.where(TelephonyCall.direction == f.direction)
    if f.lead_id:
        stmt = stmt.where(TelephonyCall.contact_id == f.lead_id)
    if f.provider_id:
        stmt = stmt.where(TelephonyCall.provider_id == f.provider_id)
    if f.owner == "me" or (f.owner and f.owner != "all" and not ctx.can("telephony.calls.view")):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id == ctx.user_id)
    elif f.owner and f.owner != "all":
        try:
            stmt = stmt.where(TelephonyCall.initiated_by_user_id == uuid.UUID(f.owner))
        except ValueError:
            raise AppError("Invalid owner filter.", code="invalid_filter") from None
    if f.q:
        q = f.q.strip()[:100]
        digits = re.sub(r"\D", "", q)
        conds = []
        if len(digits) >= 3:
            conds.append(TelephonyCall.destination.like(f"%{digits}%"))
        if ctx.can("crm.leads.read"):
            lead_ids = crm.filtered_query(
                ctx, crm.LeadFilters(q=q, archived="all")
            ).with_only_columns(Lead.id)
            conds.append(TelephonyCall.contact_id.in_(lead_ids))
        if not conds:
            return [], 0
        stmt = stmt.where(or_(*conds))
    for d, end in ((f.date_from, False), (f.date_to, True)):
        if d:
            bound = datetime.combine(d + (timedelta(days=1) if end else timedelta()), time.min, UTC)
            stmt = stmt.where(
                TelephonyCall.created_at < bound if end else TelephonyCall.created_at >= bound
            )
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(TelephonyCall.created_at.desc(), TelephonyCall.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return rows, total


def _dispositions_for(ctx: TenantContext, call_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not call_ids:
        return {}
    return dict(
        ctx.db.execute(
            select(CallDisposition.call_id, CallDisposition.code).where(
                CallDisposition.tenant_id == ctx.tenant_id, CallDisposition.call_id.in_(call_ids)
            )
        ).all()
    )


def list_annotations(ctx: TenantContext, calls: list[TelephonyCall]) -> dict[str, Any]:
    """Per-call extras for lists: lead names, owner names, disposition, note counts."""
    ids = [c.id for c in calls]
    lead_ids = {c.contact_id for c in calls if c.contact_id}
    leads = (
        {
            lead.id: crm.display_name(lead)
            for lead in ctx.db.scalars(
                select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id.in_(lead_ids))
            )
        }
        if lead_ids and ctx.can("crm.leads.read")
        else {}
    )
    owners = crm.user_names(ctx.db, {c.initiated_by_user_id for c in calls})
    notes = (
        dict(
            ctx.db.execute(
                select(CallNote.call_id, func.count())
                .where(CallNote.tenant_id == ctx.tenant_id, CallNote.call_id.in_(ids))
                .group_by(CallNote.call_id)
            ).all()
        )
        if ids
        else {}
    )
    return {
        "leads": leads,
        "owners": owners,
        "dispositions": _dispositions_for(ctx, ids),
        "notes": {k: int(v) for k, v in notes.items()},
    }


def set_call_lead(
    ctx: TenantContext, call_id: uuid.UUID, lead_id: uuid.UUID | None
) -> TelephonyCall:
    """Controlled correction of a call's lead (audited on both sides)."""
    call = visible_call(ctx, call_id)
    if lead_id == call.contact_id:
        return call
    if lead_id is not None:
        lead = crm.get_lead(ctx, lead_id, include_archived=False)
        if lead.phone_e164 != call.destination:
            raise AppError(
                "That lead's phone number doesn't match the number that was called.",
                code="lead_phone_mismatch",
            )
    old = call.contact_id
    if old is not None:
        tel._lead_activity(ctx.db, call, "call.unlinked", ctx.user_id)
    call.contact_id = lead_id
    if lead_id is not None:
        tel._lead_activity(ctx.db, call, "call.linked", ctx.user_id)
    _audit(
        ctx,
        "dialer.call.lead_changed",
        call.id,
        old_lead_id=str(old) if old else None,
        new_lead_id=str(lead_id) if lead_id else None,
    )
    ctx.db.commit()
    return call


# ------------------------------------------------------------------ notes


def _clean_note(body: str) -> str:
    text = (body or "").replace("\r\n", "\n").strip()
    if not text:
        raise AppError("Write something first.", code="invalid_note")
    if len(text) > NOTE_MAX:
        raise AppError(f"Notes are limited to {NOTE_MAX} characters.", code="invalid_note")
    return text


def list_notes(ctx: TenantContext, call: TelephonyCall) -> list[CallNote]:
    return list(
        ctx.db.scalars(
            select(CallNote)
            .where(CallNote.tenant_id == ctx.tenant_id, CallNote.call_id == call.id)
            .order_by(CallNote.created_at, CallNote.id)
        )
    )


def can_edit_note(ctx: TenantContext, note: CallNote) -> bool:
    return ctx.can("dialer.edit_call_notes") or (
        note.author_user_id == ctx.user_id and ctx.can("dialer.add_call_notes")
    )


def add_note(ctx: TenantContext, call_id: uuid.UUID, body: str) -> CallNote:
    call = visible_call(ctx, call_id)
    note = CallNote(
        tenant_id=ctx.tenant_id,
        call_id=call.id,
        lead_id=call.contact_id,
        author_user_id=ctx.user_id,
        body=_clean_note(body),
    )
    ctx.db.add(note)
    ctx.db.flush()
    tel._lead_activity(ctx.db, call, "call.note_added", ctx.user_id, note_id=str(note.id))
    _audit(ctx, "dialer.note.created", call.id, note_id=str(note.id))
    ctx.db.commit()
    return note


def update_note(ctx: TenantContext, call_id: uuid.UUID, note_id: uuid.UUID, body: str) -> CallNote:
    call = visible_call(ctx, call_id)
    note = ctx.db.scalar(
        select(CallNote).where(
            CallNote.id == note_id, CallNote.tenant_id == ctx.tenant_id, CallNote.call_id == call.id
        )
    )
    if note is None:
        raise NotFoundError("Note not found.", code="note_not_found")
    if not can_edit_note(ctx, note):
        ctx.require("dialer.edit_call_notes")
    text = _clean_note(body)
    if text != note.body:
        note.body, note.edited_at = text, now()
        _audit(ctx, "dialer.note.updated", call.id, note_id=str(note.id))
    ctx.db.commit()
    return note


# ------------------------------------------------------------------ disposition


def get_disposition(ctx: TenantContext, call: TelephonyCall) -> CallDisposition | None:
    return ctx.db.scalar(
        select(CallDisposition).where(
            CallDisposition.tenant_id == ctx.tenant_id, CallDisposition.call_id == call.id
        )
    )


def save_disposition(
    ctx: TenantContext, call_id: uuid.UUID, code: str, note: str | None
) -> CallDisposition:
    call = visible_call(ctx, call_id)
    if code not in DISPOSITION_CODES:
        raise AppError("Unknown outcome.", code="invalid_disposition")
    if call.normalized_status == "created" and call.channel != "provider_message":
        raise AppError("Save the outcome once the call has started.", code="call_not_started")
    note = (note or "").strip()[:500] or None
    row = get_disposition(ctx, call)
    previous = row.code if row else None
    if row is None:
        row = CallDisposition(
            tenant_id=ctx.tenant_id, call_id=call.id, lead_id=call.contact_id, user_id=ctx.user_id
        )
        ctx.db.add(row)
    row.code, row.note, row.user_id, row.lead_id = code, note, ctx.user_id, call.contact_id
    try:
        ctx.db.flush()
    except IntegrityError:  # concurrent first save: retry as an update
        ctx.db.rollback()
        return save_disposition(ctx, call_id, code, note)
    if previous != code:
        tel._lead_activity(ctx.db, call, "call.outcome_set", ctx.user_id, outcome=code)
        _audit(ctx, "dialer.disposition.saved", call.id, code=code, previous=previous)
    ctx.db.commit()
    return row


# ------------------------------------------------------------------ follow-ups


def list_follow_ups(ctx: TenantContext, call: TelephonyCall) -> list[CallFollowUp]:
    return list(
        ctx.db.scalars(
            select(CallFollowUp)
            .where(CallFollowUp.tenant_id == ctx.tenant_id, CallFollowUp.call_id == call.id)
            .order_by(CallFollowUp.follow_up_at)
        )
    )


def _check_when(when: datetime, tz: str) -> datetime:
    if not valid_timezone(tz):
        raise AppError("Unknown time zone.", code="invalid_follow_up")
    if when.tzinfo is None:
        raise AppError("Send the follow-up time with its UTC offset.", code="invalid_follow_up")
    when = when.astimezone(UTC)
    if when <= now() + timedelta(minutes=1):
        raise AppError("Choose a follow-up time in the future.", code="invalid_follow_up")
    if when > now() + FOLLOW_UP_MAX_AHEAD:
        raise AppError("Follow-ups can be at most a year ahead.", code="invalid_follow_up")
    return when


def _sync_lead_next_action(ctx: TenantContext, call: TelephonyCall, fu: CallFollowUp) -> None:
    """The lead's next action mirrors its pending callback (Phase 5 field), never a call."""
    if call.contact_id is None:
        return
    lead = ctx.db.scalar(
        select(Lead).where(Lead.id == call.contact_id, Lead.tenant_id == ctx.tenant_id)
    )
    if lead is None:
        return
    if fu.status == "pending":
        lead.next_action_at = fu.follow_up_at
        lead.next_action_note = (fu.note or "Callback")[:200]
    elif lead.next_action_at == fu.follow_up_at:
        lead.next_action_at, lead.next_action_note = None, None


def create_follow_up(
    ctx: TenantContext, call_id: uuid.UUID, when: datetime, tz: str, note: str | None
) -> CallFollowUp:
    call = visible_call(ctx, call_id)
    fu = CallFollowUp(
        tenant_id=ctx.tenant_id,
        call_id=call.id,
        lead_id=call.contact_id,
        created_by=ctx.user_id,
        follow_up_at=_check_when(when, tz),
        timezone=tz,
        note=(note or "").strip()[:500] or None,
        status="pending",
    )
    ctx.db.add(fu)
    ctx.db.flush()
    _sync_lead_next_action(ctx, call, fu)
    tel._lead_activity(
        ctx.db, call, "call.follow_up_set", ctx.user_id, follow_up_at=fu.follow_up_at.isoformat()
    )
    _audit(ctx, "dialer.follow_up.created", call.id, follow_up_id=str(fu.id))
    ctx.db.commit()
    return fu


def update_follow_up(
    ctx: TenantContext, call_id: uuid.UUID, follow_up_id: uuid.UUID, changes: dict[str, Any]
) -> CallFollowUp:
    call = visible_call(ctx, call_id)
    fu = ctx.db.scalar(
        select(CallFollowUp).where(
            CallFollowUp.id == follow_up_id,
            CallFollowUp.tenant_id == ctx.tenant_id,
            CallFollowUp.call_id == call.id,
        )
    )
    if fu is None:
        raise NotFoundError("Follow-up not found.", code="follow_up_not_found")
    tz = changes.get("timezone") or fu.timezone
    if changes.get("follow_up_at") is not None:
        fu.follow_up_at, fu.timezone = _check_when(changes["follow_up_at"], tz), tz
    if "note" in changes:
        fu.note = (changes["note"] or "").strip()[:500] or None
    if changes.get("status"):
        if changes["status"] not in ("pending", "done", "cancelled"):
            raise AppError("Unknown follow-up status.", code="invalid_follow_up")
        fu.status = changes["status"]
    _sync_lead_next_action(ctx, call, fu)
    _audit(ctx, "dialer.follow_up.updated", call.id, follow_up_id=str(fu.id), status=fu.status)
    ctx.db.commit()
    return fu


# ------------------------------------------------------------------ favorites


def list_favorites(ctx: TenantContext) -> list[DialerFavorite]:
    return list(
        ctx.db.scalars(
            select(DialerFavorite)
            .where(DialerFavorite.tenant_id == ctx.tenant_id, DialerFavorite.user_id == ctx.user_id)
            .order_by(DialerFavorite.sort_order, DialerFavorite.created_at)
        )
    )


def _favorite(ctx: TenantContext, favorite_id: uuid.UUID) -> DialerFavorite:
    fav = ctx.db.scalar(
        select(DialerFavorite).where(
            DialerFavorite.id == favorite_id,
            DialerFavorite.tenant_id == ctx.tenant_id,
            DialerFavorite.user_id == ctx.user_id,  # never another user's favorites
        )
    )
    if fav is None:
        raise NotFoundError("Favorite not found.", code="favorite_not_found")
    return fav


def create_favorite(
    ctx: TenantContext, display_name: str, destination: str | None, lead_id: uuid.UUID | None
) -> DialerFavorite:
    if len(list_favorites(ctx)) >= FAVORITES_MAX:
        raise AppError(f"You can keep up to {FAVORITES_MAX} favorites.", code="favorites_full")
    if lead_id is not None:
        lead = crm.get_lead(ctx, lead_id, include_archived=False)
        if not lead.phone_e164:
            raise AppError("This lead has no phone number.", code="invalid_destination")
        e164 = lead.phone_e164
        name = display_name.strip() or crm.display_name(lead)
    else:
        v = validate_destination(ctx, destination or "", None)
        if not v["valid"]:
            raise AppError(v["reason"] or "Invalid number.", code="invalid_destination")
        e164, name = v["e164"], display_name.strip()
    if not name:
        raise AppError("Give the favorite a name.", code="invalid_favorite")
    last = max((f.sort_order for f in list_favorites(ctx)), default=-1)
    fav = DialerFavorite(
        tenant_id=ctx.tenant_id,
        user_id=ctx.user_id,
        lead_id=lead_id,
        display_name=" ".join(name.split())[:80],
        destination=e164,
        sort_order=last + 1,
    )
    ctx.db.add(fav)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError("That number is already a favorite.", code="favorite_exists") from None
    _audit(ctx, "dialer.favorite.created", None, favorite_id=str(fav.id))
    ctx.db.commit()
    return fav


def update_favorite(
    ctx: TenantContext, favorite_id: uuid.UUID, changes: dict[str, Any]
) -> DialerFavorite:
    fav = _favorite(ctx, favorite_id)
    if changes.get("display_name") is not None:
        name = " ".join(str(changes["display_name"]).split())[:80]
        if not name:
            raise AppError("Give the favorite a name.", code="invalid_favorite")
        fav.display_name = name
    if changes.get("sort_order") is not None:
        fav.sort_order = int(changes["sort_order"])
    _audit(ctx, "dialer.favorite.updated", None, favorite_id=str(fav.id))
    ctx.db.commit()
    return fav


def delete_favorite(ctx: TenantContext, favorite_id: uuid.UUID) -> None:
    fav = _favorite(ctx, favorite_id)
    ctx.db.delete(fav)
    _audit(ctx, "dialer.favorite.deleted", None, favorite_id=str(favorite_id))
    ctx.db.commit()


def favorite_lead_names(ctx: TenantContext, favs: list[DialerFavorite]) -> dict[uuid.UUID, str]:
    ids = {f.lead_id for f in favs if f.lead_id}
    if not ids or not ctx.can("crm.leads.read"):
        return {}
    return {
        lead.id: crm.display_name(lead)
        for lead in ctx.db.scalars(
            select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id.in_(ids))
        )
    }


def masked(ctx: TenantContext, e164: str | None) -> str | None:
    return e164 if ctx.can("telephony.calls.initiate") else mask_e164(e164)


def is_active(call: TelephonyCall) -> bool:
    return not is_terminal(call.normalized_status)
