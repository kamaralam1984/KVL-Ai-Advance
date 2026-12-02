# ruff: noqa: E501
"""Queues and routing (Phase 15.3 / 15.4), ADR-1501.

Inbound: Twilio rings our signed inbound webhook → the number's queue is resolved → hours,
pause, size and overflow are checked → a `telephony_calls` row (channel `inbound`) and a
queue entry are created → the caller hears the greeting and hold music. The worker
offers the entry to one eligible agent at a time (strategy below); the agent accepts →
the entry is reserved atomically → the live call is redirected (provider "modify call")
to the agent's phone or browser softphone. Nothing is assumed: a provider failure puts
the entry back in the queue.

Eligible agent: enabled member of the queue's team, required skills, presence available
with a live lease and no current call, an audio channel (bridge phone or softphone), the
`callcenter.call.inbound.handle` permission, not already holding an offer, not declined.
Strategies: round_robin, longest_idle (idle since last call end / status change),
skills (most matching skills), priority (queue priority across queues, then longest
idle), direct (one named agent). Oldest-first within a queue; priority ages with wait
time so no caller starves. No wait-time predictions are made.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext, tenant_role_permissions
from app.db.models import TenantMembership
from app.db.models_callcenter import (
    AgentPresence,
    CallCenterQueue,
    CallCenterQueueEntry,
    CallCenterTeam,
    CallCenterTeamMember,
)
from app.db.models_crm import Lead
from app.db.models_dialer import DialerSettings
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.db.session import set_rls_context
from app.services.callcenter import events
from app.services.callcenter import presence as pres
from app.services.telephony import registry
from app.services.telephony import service as tel
from app.services.telephony.adapters.base import ProviderError
from app.services.telephony.lifecycle import is_terminal
from app.services.tenant_audit import record_tenant_event

DAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OPEN: Final = ("waiting", "offered")
MAX_TRANSFERS: Final = 3
_HHMM: Final = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def _audit(
    db: Session, tenant_id: uuid.UUID, actor: uuid.UUID | None, event: str, **details: Any
) -> None:
    record_tenant_event(
        db, tenant_id, event, actor_user_id=actor, resource_type="callcenter", details=details
    )


# ------------------------------------------------------------------ business hours


def validate_hours(h: dict[str, Any]) -> dict[str, Any]:
    if not h:
        return {}
    tz = str(h.get("timezone") or "")
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise AppError(
            "Choose a valid time zone for business hours.", code="invalid_queue"
        ) from None
    days = [d for d in h.get("days") or [] if d in DAYS]
    start, end = str(h.get("start") or ""), str(h.get("end") or "")
    if not days or not _HHMM.match(start) or not _HHMM.match(end) or start >= end:
        raise AppError(
            "Business hours need days and a start before the end (HH:MM).", code="invalid_queue"
        )
    return {"timezone": tz, "days": days, "start": start, "end": end}


def is_open(q: CallCenterQueue, at: datetime | None = None) -> bool:
    h = q.business_hours or {}
    if not h:
        return True
    local = (at or now()).astimezone(ZoneInfo(h["timezone"]))
    return DAYS[local.weekday()] in h["days"] and h["start"] <= local.strftime("%H:%M") < h["end"]


# ------------------------------------------------------------------ eligibility + selection


def _permissions(
    db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, frozenset[str]]:
    rows = db.execute(select(TenantMembership.user_id, TenantMembership.role_id).where(
        TenantMembership.tenant_id == tenant_id, TenantMembership.user_id.in_(user_ids), TenantMembership.status == "active")).all()  # fmt: skip
    cache: dict[uuid.UUID, frozenset[str]] = {}
    out = {}
    for uid, rid in rows:
        if rid not in cache:
            cache[rid] = tenant_role_permissions(db, rid)
        out[uid] = cache[rid]
    return out


def agent_channel(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, provider: TelephonyProvider | None
) -> dict[str, str] | None:
    """How a call reaches this agent: their browser softphone, or their bridge phone."""
    s = db.scalar(
        select(DialerSettings).where(
            DialerSettings.tenant_id == tenant_id, DialerSettings.user_id == user_id
        )
    )
    if s is None:
        return None
    softphone_ok = (
        provider is not None
        and provider.capabilities.get("softphone")
        and provider.config_public.get("softphone")
    )
    if s.preferred_channel == "softphone" and softphone_ok:
        return {"kind": "softphone", "identity": tel.softphone_identity(user_id)}
    if s.bridge_phone_e164:
        return {"kind": "phone", "phone": s.bridge_phone_e164}
    return None


def eligible_agents(
    db: Session, q: CallCenterQueue, entry: CallCenterQueueEntry, provider: TelephonyProvider | None
) -> list[AgentPresence]:
    t = now()
    members = list(db.scalars(select(CallCenterTeamMember).where(
        CallCenterTeamMember.tenant_id == q.tenant_id, CallCenterTeamMember.team_id == q.team_id, CallCenterTeamMember.enabled.is_(True))))  # fmt: skip
    team = db.get(CallCenterTeam, q.team_id)
    if team is None or not team.enabled:
        return []
    need = set(q.skills or [])
    skills = {m.user_id: set(m.skills or []) for m in members if need <= set(m.skills or [])}
    if q.strategy == "direct":
        skills = {u: s for u, s in skills.items() if u == q.direct_user_id}
    if not skills:
        return []
    perms = _permissions(db, q.tenant_id, list(skills))
    busy_offers = set(db.scalars(select(CallCenterQueueEntry.offered_to).where(
        CallCenterQueueEntry.tenant_id == q.tenant_id, CallCenterQueueEntry.status == "offered")))  # fmt: skip
    declined = {str(x) for x in entry.declined_by or []}
    out = []
    for p in db.scalars(
        select(AgentPresence).where(
            AgentPresence.tenant_id == q.tenant_id, AgentPresence.user_id.in_(list(skills))
        )
    ):
        if (pres.effective(p, t) == "available" and p.current_call_id is None and p.user_id not in busy_offers
                and str(p.user_id) not in declined and "callcenter.call.inbound.handle" in perms.get(p.user_id, frozenset())
                and agent_channel(db, q.tenant_id, p.user_id, provider) is not None):  # fmt: skip
            out.append(p)

    def idle(p: AgentPresence) -> datetime:
        return p.last_call_ended_at or p.status_since

    if q.strategy == "round_robin":
        out.sort(key=lambda p: str(p.user_id))
        if q.rr_cursor:
            after = [p for p in out if str(p.user_id) > str(q.rr_cursor)]
            out = after + [p for p in out if p not in after]
    elif q.strategy == "skills":
        out.sort(key=lambda p: (-len(skills[p.user_id]), idle(p)))
    else:  # longest_idle, priority, direct
        out.sort(key=idle)
    return out


def _effective_priority(q: CallCenterQueue, e: CallCenterQueueEntry, t: datetime) -> float:
    # Lower = sooner. Waiting ages the priority (one step per minute): no starvation.
    return min(q.priority, e.priority) - (t - e.entered_at).total_seconds() / 60


def _provider_for(db: Session, call: TelephonyCall) -> TelephonyProvider | None:
    return db.get(TelephonyProvider, call.provider_id)


def _redirect(db: Session, call: TelephonyCall, twiml: str) -> str | None:
    """Replace what the live provider call does. Returns an error message or None."""
    p = _provider_for(db, call)
    if p is None or not call.provider_call_id:
        return "The call is not live at the provider."
    adapter = tel.adapter_for(db, p)
    try:
        adapter.update_call_twiml(call.provider_call_id, twiml)
        return None
    except ProviderError as exc:
        return exc.message
    finally:
        tel._close(adapter)


def connect(
    db: Session,
    call: TelephonyCall,
    queue: CallCenterQueue | None,
    agent_id: uuid.UUID,
    channel: dict[str, str],
) -> str | None:
    """Connect a waiting caller to an agent: a conference room when the provider supports it
    (hold, consult, monitoring, recording), otherwise a plain dial (re-test the provider)."""
    from app.services.callcenter import conference
    from app.services.telephony.adapters.twilio import connect_agent_twiml

    if conference.supported(_provider_for(db, call)):
        return conference.connect_inbound(db, call, queue, agent_id, channel)
    return _redirect(db, call, connect_agent_twiml(caller_id=call.destination, agent_phone=channel.get("phone"),
                                                   client_identity=channel.get("identity")))  # fmt: skip


def offer_next(db: Session, tenant_id: uuid.UUID) -> int:
    """Worker: expire stale offers, enforce max wait, then offer waiting entries."""
    from app.services.telephony.adapters.twilio import reject_twiml

    t = now()
    s = pres.settings(db, tenant_id)
    n = 0
    for e in db.scalars(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == tenant_id, CallCenterQueueEntry.status == "offered",
                                                           CallCenterQueueEntry.offer_expires_at < t)):  # fmt: skip
        e.declined_by = [*(e.declined_by or []), str(e.offered_to)]
        events.publish(
            db, tenant_id, "queue.call.offer_expired", str(e.offered_to), entry_id=str(e.id)
        )
        e.status, e.offered_to, e.offer_expires_at = "waiting", None, None
        n += 1
    queues = {
        q.id: q
        for q in db.scalars(select(CallCenterQueue).where(CallCenterQueue.tenant_id == tenant_id))
    }
    waiting = list(
        db.scalars(
            select(CallCenterQueueEntry).where(
                CallCenterQueueEntry.tenant_id == tenant_id,
                CallCenterQueueEntry.status == "waiting",
            )
        )
    )
    for e in sorted(waiting, key=lambda e: _effective_priority(queues[e.queue_id], e, t)):
        q = queues[e.queue_id]
        call = db.get(TelephonyCall, e.call_id)
        if call is None or is_terminal(call.normalized_status):
            e.status, e.ended_at, e.end_reason = "abandoned", t, "caller_hung_up"
            events.publish(
                db,
                tenant_id,
                "queue.call.abandoned",
                "supervisors",
                entry_id=str(e.id),
                queue_id=str(q.id),
            )
            n += 1
            continue
        if (t - e.entered_at).total_seconds() > q.max_wait_s:
            target = queues.get(q.overflow_queue_id) if q.overflow_queue_id else None
            if target is not None and target.enabled and not target.paused and target.id != q.id:
                e.status, e.ended_at, e.end_reason = "overflowed", t, f"overflow:{target.id}"
                db.add(CallCenterQueueEntry(tenant_id=tenant_id, queue_id=target.id, call_id=e.call_id, lead_id=e.lead_id,
                                            priority=e.priority, status="waiting", entered_at=e.entered_at, declined_by=[]))  # fmt: skip
                db.flush()
            else:
                e.status, e.ended_at, e.end_reason = "expired", t, "max_wait"
                _redirect(
                    db,
                    call,
                    reject_twiml(
                        q.closed_message or "Sorry, no agent is available. Please call again later."
                    ),
                )
            events.publish(
                db,
                tenant_id,
                "queue.call.expired",
                "supervisors",
                entry_id=str(e.id),
                queue_id=str(q.id),
            )
            n += 1
            continue
        if q.paused or not q.enabled:
            continue
        agents = eligible_agents(db, q, e, _provider_for(db, call))
        if not agents:
            continue
        a = agents[0]
        e.status, e.offered_to, e.offer_expires_at = (
            "offered",
            a.user_id,
            t + timedelta(seconds=s.offer_timeout_s),
        )
        q.rr_cursor = a.user_id
        db.flush()
        events.publish(db, tenant_id, "queue.call.offered", str(a.user_id), entry_id=str(e.id), queue_id=str(q.id),
                       expires_at=e.offer_expires_at.isoformat())  # fmt: skip
        n += 1
    return n


def accept(ctx: TenantContext, entry_id: uuid.UUID) -> CallCenterQueueEntry:

    ctx.require("callcenter.call.inbound.handle")
    e = ctx.db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.id == entry_id)
                      .with_for_update())  # fmt: skip
    if e is None or e.offered_to != ctx.user_id:
        raise NotFoundError("This call is not offered to you.", code="callcenter_offer_not_found")
    if e.status != "offered" or (e.offer_expires_at and e.offer_expires_at < now()):
        raise ConflictError("This offer has expired or was taken.", code="callcenter_offer_expired")
    call = ctx.db.get(TelephonyCall, e.call_id)
    if call is None or is_terminal(call.normalized_status):
        e.status, e.ended_at, e.end_reason = "abandoned", now(), "caller_hung_up"
        ctx.db.commit()
        raise ConflictError("The caller hung up.", code="callcenter_caller_gone")
    channel = agent_channel(ctx.db, ctx.tenant_id, ctx.user_id, _provider_for(ctx.db, call))
    if channel is None:
        raise AppError(
            "Set your bridge phone or enable the softphone in dialer settings first.",
            code="callcenter_no_channel",
        )
    # Reserve first (atomic under the row lock), then contact the provider.
    e.status, e.assigned_to, e.assigned_at, e.offer_expires_at = (
        "assigned",
        ctx.user_id,
        now(),
        None,
    )
    ctx.db.flush()
    err = connect(ctx.db, call, ctx.db.get(CallCenterQueue, e.queue_id), ctx.user_id, channel)
    if err:
        e.status, e.assigned_to, e.assigned_at, e.offered_to = "waiting", None, None, None
        e.declined_by = [*(e.declined_by or []), str(ctx.user_id)]
        events.publish(
            ctx.db, ctx.tenant_id, "queue.call.assign_failed", "supervisors", entry_id=str(e.id)
        )
        ctx.db.commit()
        raise AppError(
            f"The provider could not connect the call: {err}", code="callcenter_connect_failed"
        )
    call.initiated_by_user_id = ctx.user_id  # the call now belongs to this agent's history
    pres.start_call(ctx.db, ctx.tenant_id, ctx.user_id, call.id)
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "queue.call.assigned",
        "all",
        entry_id=str(e.id),
        call_id=str(call.id),
        user_id=str(ctx.user_id),
    )
    _audit(
        ctx.db,
        ctx.tenant_id,
        ctx.user_id,
        "callcenter.call_accepted",
        entry_id=str(e.id),
        call_id=str(call.id),
        channel=channel["kind"],
    )
    ctx.db.commit()
    return e


def decline(ctx: TenantContext, entry_id: uuid.UUID) -> None:
    ctx.require("callcenter.call.inbound.handle")
    e = ctx.db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.id == entry_id)
                      .with_for_update())  # fmt: skip
    if e is None or e.offered_to != ctx.user_id or e.status != "offered":
        raise NotFoundError("This call is not offered to you.", code="callcenter_offer_not_found")
    e.declined_by = [*(e.declined_by or []), str(ctx.user_id)]
    e.status, e.offered_to, e.offer_expires_at = "waiting", None, None
    events.publish(ctx.db, ctx.tenant_id, "queue.updated", "all", entry_id=str(e.id))
    ctx.db.commit()


# ------------------------------------------------------------------ inbound webhook (15.4)


def inbound(
    db: Session,
    *,
    provider_key: str,
    provider_id: uuid.UUID,
    params: dict[str, str],
    headers: dict[str, str],
) -> str:
    """Twilio: a caller rang one of our numbers. Returns TwiML (always safe to speak)."""
    from app.core.errors import ForbiddenError as Forbidden
    from app.services.crm.normalize import normalize_phone
    from app.services.telephony.adapters.twilio import queue_hold_twiml, reject_twiml

    tenant_id = db.scalar(text("SELECT kvl_telephony_provider_tenant(:p)"), {"p": provider_id})
    if tenant_id is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    set_rls_context(db, tenant_id=str(tenant_id))
    p = db.get(TelephonyProvider, provider_id)
    if p is None or p.provider_key != provider_key or p.secret_reference is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    adapter = tel.adapter_for(db, p)
    try:
        if not adapter.verify_webhook(inbound_url(provider_key, provider_id), params, headers):
            raise Forbidden("Invalid webhook signature.", code="invalid_signature")
    finally:
        tel._close(adapter)
    sid, to, caller = params.get("CallSid", ""), params.get("To", ""), params.get("From", "")
    unavailable = reject_twiml("Sorry, this number cannot take calls right now. Goodbye.")
    if not sid:
        return unavailable
    existing = db.scalar(select(TelephonyCall).where(TelephonyCall.tenant_id == tenant_id, TelephonyCall.provider_id == p.id,
                                                     TelephonyCall.provider_call_id == sid))  # fmt: skip
    if existing is not None:  # provider retry: same answer, no second queue entry
        q = _queue_for_call(db, tenant_id, existing.id)
        return queue_hold_twiml(q.greeting if q else "") if q else unavailable
    number = db.scalar(select(TelephonyNumber).where(TelephonyNumber.tenant_id == tenant_id, TelephonyNumber.provider_id == p.id,
                                                     TelephonyNumber.number_e164 == to))  # fmt: skip
    q = None
    if number is not None:
        q = next((x for x in db.scalars(select(CallCenterQueue).where(CallCenterQueue.tenant_id == tenant_id, CallCenterQueue.enabled.is_(True)))
                  if str(number.id) in (x.number_ids or [])), None)  # fmt: skip
    if q is None or not p.enabled:
        return unavailable
    if not is_open(q):
        events.publish(db, tenant_id, "queue.call.closed", "supervisors", queue_id=str(q.id))
        db.commit()
        return reject_twiml(q.closed_message)
    target = q

    def waiting(qq: CallCenterQueue) -> int:
        return int(db.scalar(select(func.count()).select_from(CallCenterQueueEntry).where(
            CallCenterQueueEntry.tenant_id == tenant_id, CallCenterQueueEntry.queue_id == qq.id, CallCenterQueueEntry.status.in_(OPEN))) or 0)  # fmt: skip

    if q.paused or waiting(q) >= q.max_size:
        ov = db.get(CallCenterQueue, q.overflow_queue_id) if q.overflow_queue_id else None
        if ov is None or not ov.enabled or ov.paused or waiting(ov) >= ov.max_size:
            events.publish(
                db, tenant_id, "queue.call.rejected_full", "supervisors", queue_id=str(q.id)
            )
            db.commit()
            return reject_twiml("All our agents are busy. Please call again later.")
        target = ov
    try:
        e164 = normalize_phone(caller, None)
    except AppError:
        e164 = None
    lead = (
        db.scalar(
            select(Lead).where(
                Lead.tenant_id == tenant_id, Lead.phone_e164 == e164, Lead.archived_at.is_(None)
            )
        )
        if e164
        else None
    )
    call = TelephonyCall(tenant_id=tenant_id, provider_id=p.id, provider_call_id=sid, caller_resource_id=number.id if number else None,
                         direction="inbound", from_e164=e164 or caller[:20] or None, destination=to[:20] or "unknown",
                         contact_id=lead.id if lead else None, source_type="inbound", source_reference=f"queue:{target.id}",
                         normalized_status="answered", provider_status=params.get("CallStatus"), start_requested_at=now(), answered_at=now(),
                         idempotency_key=f"inbound:{sid}"[:80], channel="inbound")  # fmt: skip
    db.add(call)
    db.flush()
    db.add(CallCenterQueueEntry(tenant_id=tenant_id, queue_id=target.id, call_id=call.id, lead_id=call.contact_id, priority=target.priority,
                                status="waiting", entered_at=now(), declined_by=[]))  # fmt: skip
    p.last_event_at = now()
    events.publish(
        db, tenant_id, "queue.call.waiting", "all", queue_id=str(target.id), call_id=str(call.id)
    )
    from app.services.workflows.events import emit

    emit(db, tenant_id, "callcenter.queue_entry_created", record_id=call.id, payload={
        "call_id": str(call.id), "queue_id": str(target.id), "lead_id": str(call.contact_id) if call.contact_id else None})  # fmt: skip
    db.commit()
    return queue_hold_twiml(target.greeting)


def _queue_for_call(
    db: Session, tenant_id: uuid.UUID, call_id: uuid.UUID
) -> CallCenterQueue | None:
    e = db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == tenant_id, CallCenterQueueEntry.call_id == call_id)
                  .order_by(CallCenterQueueEntry.created_at.desc()).limit(1))  # fmt: skip
    return db.get(CallCenterQueue, e.queue_id) if e else None


def inbound_url(key: str, provider_id: object) -> str:
    return f"{registry.webhook_url(key, provider_id)}/inbound"


def configure_numbers(ctx: TenantContext, q: CallCenterQueue) -> list[str]:
    """Point the queue's numbers at our inbound webhook. Returns problems (never raises)."""
    problems = []
    for nid in q.number_ids or []:
        n = ctx.db.get(TelephonyNumber, uuid.UUID(nid))
        p = ctx.db.get(TelephonyProvider, n.provider_id) if n else None
        if n is None or p is None or not p.enabled:
            problems.append(f"Number {nid[:8]}… is not on an active provider.")
            continue
        if not p.capabilities.get("inbound_calls"):
            problems.append(f"{p.display_name} does not support inbound calls.")
            continue
        adapter = tel.adapter_for(ctx.db, p)
        try:
            adapter.configure_inbound(number_resource_id=n.provider_resource_id, voice_url=inbound_url(p.provider_key, p.id),
                                      status_callback_url=registry.webhook_url(p.provider_key, p.id))  # fmt: skip
        except ProviderError as exc:
            problems.append(f"{n.number_e164}: {exc.message}")
        finally:
            tel._close(adapter)
    return problems


def ensure_member(ctx: TenantContext, user_id: uuid.UUID) -> None:
    if user_id == ctx.user_id:
        return
    if not ctx.can("callcenter.team.manage"):
        raise ForbiddenError("You can only act for yourself.", code="forbidden")
