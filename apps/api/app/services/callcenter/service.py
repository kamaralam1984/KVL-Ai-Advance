# ruff: noqa: E501
"""Human call center (Phase 15): settings, teams, queues, dispositions, the agent
workspace, outbound, blind transfer, wrap-up, follow-ups, supervisor view and the worker
tick. Routing/offers live in `routing.py`, presence in `presence.py`. ADR-1501.

Honesty rules: every count is a database count; wait times are measured from the queue
entry; features the provider topology cannot do are reported as unsupported with the
reason, never simulated.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext
from app.db.models import TenantMembership, User
from app.db.models_callcenter import (
    DISPOSITION_CATEGORIES,
    MEMBER_ROLES,
    STRATEGIES,
    AgentPresence,
    CallCenterConference,
    CallCenterDispositionCode,
    CallCenterQueue,
    CallCenterQueueEntry,
    CallCenterRecording,
    CallCenterSettings,
    CallCenterTeam,
    CallCenterTeamMember,
    CallCenterTransfer,
    CallCenterWrapup,
)
from app.db.models_crm import Lead
from app.db.models_dialer import CallDisposition, CallFollowUp
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.db.session import set_rls_context
from app.services import dialer
from app.services.callcenter import conference, events, routing
from app.services.callcenter import presence as pres
from app.services.telephony import service as tel
from app.services.telephony.lifecycle import TERMINAL, is_terminal
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.callcenter")

# Phase 15 category → Phase 7 outcome code (the CRM/dialer history keeps one vocabulary).
PHASE7_CODE: Final[dict[str, str]] = {
    "interested": "connected", "not_interested": "not_interested", "callback": "callback_requested",
    "follow_up": "callback_requested", "info_sent": "connected", "qualified": "qualified",
    "unqualified": "unqualified", "no_answer": "no_answer", "busy": "busy", "invalid_number": "wrong_number",
    "voicemail": "no_answer", "wrong_number": "wrong_number", "opt_out": "not_interested",
    "escalated": "connected", "other": "other",
}  # fmt: skip
DEFAULT_CODES: Final = (
    ("interested", "Interested", "interested", False, False),
    ("not_interested", "Not interested", "not_interested", False, False),
    ("callback", "Call back later", "callback", False, True),
    ("info_sent", "Information sent", "info_sent", False, False),
    ("qualified", "Qualified", "qualified", False, False),
    ("unqualified", "Not qualified", "unqualified", False, False),
    ("wrong_number", "Wrong number", "wrong_number", False, False),
    ("opt_out", "Do not call me again", "opt_out", False, False),
    ("escalated", "Escalated", "escalated", True, False),
    ("other", "Other", "other", True, False),
)
NOTES_MAX: Final = 2000


class ConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="callcenter",
        details=details,
    )


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    return {
        u.id: (u.full_name or u.email.split("@")[0])
        for u in db.scalars(select(User).where(User.id.in_(list(user_ids))))
    }


def _wait_s(e: CallCenterQueueEntry, t: datetime) -> int:
    return max(0, int(((e.assigned_at or e.ended_at or t) - e.entered_at).total_seconds()))


# ------------------------------------------------------------------ capabilities


def capabilities(provider: TelephonyProvider | None, call: TelephonyCall | None = None, *, db: Session | None = None,
                 tenant_id: uuid.UUID | None = None) -> dict[str, dict[str, Any]]:  # fmt: skip
    """What the workspace may offer (on this call). Unsupported = disabled with the reason."""
    live = bool(provider is not None and provider.enabled and provider.capabilities.get("hangup"))
    room_ok = conference.supported(provider)
    in_room = room_ok and (
        call is None
        or (db is not None and conference.active_for(db, call.tenant_id, call.id) is not None)
    )
    if not room_ok:
        no_room = "This provider has not reported conference support. Re-test it under Telephony to refresh."
    else:
        no_room = (
            "This call was connected without a call room, so in-call controls are not available."
        )
    s = pres.settings(db, tenant_id) if db is not None and tenant_id is not None else None
    monitoring = bool(s and s.monitoring_enabled)
    rec_ok = bool(provider and provider.capabilities.get("recording"))
    transferable = call is None or call.channel in ("inbound", "conference")

    def cap(ok: bool, reason: str | None) -> dict[str, Any]:
        return {"supported": ok, "reason": None if ok else reason}

    mon_reason = (
        no_room
        if not in_room
        else "Monitoring is off for this workspace (Setup → Call handling, with a caller disclosure)."
    )
    return {
        "accept": cap(live, "No active telephony provider."),
        "hangup": cap(live, "This provider cannot hang up calls."),
        "mute": cap(in_room, no_room + " On the browser softphone you can still mute locally."),
        "hold": cap(in_room, no_room),
        "dtmf": {"supported": True, "reason": "Use your phone's keypad (bridge phone) or the softphone keypad."},
        "transfer_blind": cap(live and transferable, "This call type cannot be transferred (Phase 7 dialer call)."),
        "transfer_warm": cap(in_room, no_room),
        "consult": cap(in_room, no_room),
        "conference": cap(in_room, no_room),
        "monitor": cap(in_room and monitoring, mon_reason),
        "whisper": cap(in_room and monitoring, mon_reason),
        "barge": cap(in_room and monitoring, mon_reason),
        "recording": cap(rec_ok and room_ok and bool(s and s.recording_policy == "all"),
                         "Recording is off by policy (Setup → Call handling)." if rec_ok and room_ok else no_room),
    }  # fmt: skip


# ------------------------------------------------------------------ settings


def get_settings(ctx: TenantContext) -> CallCenterSettings:
    s = pres.settings(ctx.db, ctx.tenant_id)
    ctx.db.commit()
    return s


def update_settings(
    ctx: TenantContext, changes: dict[str, Any], version: int
) -> CallCenterSettings:
    ctx.require("callcenter.settings.manage")
    s = pres.settings(ctx.db, ctx.tenant_id)
    if s.version != version:
        raise ConflictError(
            "Settings changed elsewhere. Reload and try again.", code="callcenter_conflict"
        )
    for k in ("wrap_up_s", "auto_available_after_wrap_up", "offer_timeout_s", "recording_policy", "recording_retention_days",
              "monitoring_enabled"):  # fmt: skip
        if k in changes and changes[k] is not None:
            setattr(s, k, changes[k])
    if "recording_disclosure" in changes:
        s.recording_disclosure = (changes["recording_disclosure"] or "").strip()[:300] or None
    # Callers must be told before they are recorded or could be listened to.
    if (s.recording_policy != "off" or s.monitoring_enabled) and not s.recording_disclosure:
        raise AppError("Recording or monitoring needs a disclosure that callers hear first "
                       "(e.g. “This call may be recorded and monitored for quality.”).", code="callcenter_disclosure_required")  # fmt: skip
    if "recording_policy" in changes or "monitoring_enabled" in changes:
        _audit(
            ctx,
            "callcenter.compliance.updated",
            recording_policy=s.recording_policy,
            monitoring=s.monitoring_enabled,
        )
    s.version += 1
    s.updated_by = ctx.user_id
    _audit(ctx, "callcenter.settings.updated", fields=sorted(changes))
    ctx.db.commit()
    return s


# ------------------------------------------------------------------ teams


def _tenant_user(ctx: TenantContext, user_id: uuid.UUID) -> None:
    ok = ctx.db.scalar(select(func.count()).select_from(TenantMembership).where(
        TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.user_id == user_id, TenantMembership.status == "active"))  # fmt: skip
    if not ok:
        raise AppError(
            "That person is not an active member of this workspace.", code="invalid_member"
        )


def list_teams(ctx: TenantContext) -> list[dict[str, Any]]:
    teams = list(
        ctx.db.scalars(
            select(CallCenterTeam)
            .where(CallCenterTeam.tenant_id == ctx.tenant_id)
            .order_by(CallCenterTeam.name)
        )
    )
    members = list(
        ctx.db.scalars(
            select(CallCenterTeamMember).where(CallCenterTeamMember.tenant_id == ctx.tenant_id)
        )
    )
    names = _names(ctx.db, {m.user_id for m in members})
    return [{"id": t.id, "name": t.name, "description": t.description, "enabled": t.enabled,
             "members": [{"id": m.id, "user_id": m.user_id, "name": names.get(m.user_id, "—"), "role": m.role, "skills": m.skills,
                          "enabled": m.enabled} for m in members if m.team_id == t.id]} for t in teams]  # fmt: skip


def save_team(
    ctx: TenantContext, team_id: uuid.UUID | None, data: dict[str, Any]
) -> CallCenterTeam:
    ctx.require("callcenter.team.manage")
    t = _team(ctx, team_id) if team_id else CallCenterTeam(tenant_id=ctx.tenant_id)
    t.name, t.description, t.enabled = (
        data["name"].strip(),
        (data.get("description") or "").strip() or None,
        data.get("enabled", True),
    )
    if not t.name:
        raise AppError("Give the team a name.", code="invalid_team")
    ctx.db.add(t)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "A team with this name already exists.", code="callcenter_duplicate"
        ) from None
    _audit(ctx, "callcenter.team.saved", team_id=str(t.id))
    ctx.db.commit()
    return t


def _team(ctx: TenantContext, team_id: uuid.UUID) -> CallCenterTeam:
    t = ctx.db.scalar(
        select(CallCenterTeam).where(
            CallCenterTeam.tenant_id == ctx.tenant_id, CallCenterTeam.id == team_id
        )
    )
    if t is None:
        raise NotFoundError("Team not found.", code="callcenter_team_not_found")
    return t


def save_member(
    ctx: TenantContext, team_id: uuid.UUID, data: dict[str, Any]
) -> CallCenterTeamMember:
    ctx.require("callcenter.team.manage")
    _team(ctx, team_id)
    uid = data["user_id"]
    _tenant_user(ctx, uid)
    if data.get("role", "agent") not in MEMBER_ROLES:
        raise AppError("Unknown team role.", code="invalid_member")
    skills = sorted({s.strip().lower()[:40] for s in data.get("skills") or [] if s.strip()})[:20]
    m = ctx.db.scalar(select(CallCenterTeamMember).where(CallCenterTeamMember.tenant_id == ctx.tenant_id,
                                                         CallCenterTeamMember.team_id == team_id, CallCenterTeamMember.user_id == uid))  # fmt: skip
    if m is None:
        m = CallCenterTeamMember(tenant_id=ctx.tenant_id, team_id=team_id, user_id=uid)
        ctx.db.add(m)
    m.role, m.skills, m.enabled = data.get("role", "agent"), skills, data.get("enabled", True)
    ctx.db.flush()
    _audit(ctx, "callcenter.member.saved", team_id=str(team_id), user_id=str(uid), role=m.role)
    ctx.db.commit()
    return m


def remove_member(ctx: TenantContext, team_id: uuid.UUID, member_id: uuid.UUID) -> None:
    ctx.require("callcenter.team.manage")
    m = ctx.db.scalar(select(CallCenterTeamMember).where(CallCenterTeamMember.tenant_id == ctx.tenant_id,
                                                         CallCenterTeamMember.team_id == team_id, CallCenterTeamMember.id == member_id))  # fmt: skip
    if m is None:
        raise NotFoundError("Member not found.", code="callcenter_member_not_found")
    ctx.db.delete(m)
    _audit(ctx, "callcenter.member.removed", team_id=str(team_id), user_id=str(m.user_id))
    ctx.db.commit()


# ------------------------------------------------------------------ queues


def _queue(ctx: TenantContext, queue_id: uuid.UUID) -> CallCenterQueue:
    q = ctx.db.scalar(
        select(CallCenterQueue).where(
            CallCenterQueue.tenant_id == ctx.tenant_id, CallCenterQueue.id == queue_id
        )
    )
    if q is None:
        raise NotFoundError("Queue not found.", code="callcenter_queue_not_found")
    return q


def list_queues(ctx: TenantContext) -> list[dict[str, Any]]:
    t = now()
    qs = list(
        ctx.db.scalars(
            select(CallCenterQueue)
            .where(CallCenterQueue.tenant_id == ctx.tenant_id)
            .order_by(CallCenterQueue.priority, CallCenterQueue.name)
        )
    )
    open_entries = list(ctx.db.scalars(select(CallCenterQueueEntry).where(
        CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.status.in_(routing.OPEN))))  # fmt: skip
    out = []
    for q in qs:
        mine = [e for e in open_entries if e.queue_id == q.id]
        out.append({**queue_dict(q), "waiting": len(mine), "longest_wait_s": max((_wait_s(e, t) for e in mine), default=0),
                    "open_now": routing.is_open(q, t)})  # fmt: skip
    return out


def queue_dict(q: CallCenterQueue) -> dict[str, Any]:
    return {k: getattr(q, k) for k in ("id", "team_id", "name", "strategy", "skills", "direct_user_id", "priority", "max_wait_s", "max_size",
                                       "overflow_queue_id", "business_hours", "greeting", "closed_message", "script", "number_ids",
                                       "recording", "paused", "enabled")}  # fmt: skip


def save_queue(
    ctx: TenantContext, queue_id: uuid.UUID | None, data: dict[str, Any]
) -> tuple[CallCenterQueue, list[str]]:
    ctx.require("callcenter.queue.manage")
    q = (
        _queue(ctx, queue_id)
        if queue_id
        else CallCenterQueue(tenant_id=ctx.tenant_id, rr_cursor=None, paused=False)
    )
    routing_changed = queue_id is None or any(
        data.get(k) != getattr(q, k)
        for k in ("strategy", "skills", "business_hours", "overflow_queue_id", "direct_user_id")
    )
    if routing_changed:
        ctx.require("callcenter.routing.manage")
    _team(ctx, data["team_id"])
    if data["strategy"] not in STRATEGIES:
        raise AppError("Unknown routing strategy.", code="invalid_queue")
    if data["strategy"] == "direct":
        if not data.get("direct_user_id"):
            raise AppError("Direct routing needs the agent to ring.", code="invalid_queue")
        _tenant_user(ctx, data["direct_user_id"])
    ov = data.get("overflow_queue_id")
    if ov is not None:
        if queue_id is not None and ov == queue_id:
            raise AppError("A queue cannot overflow into itself.", code="invalid_queue")
        _queue(ctx, ov)
    nums = [str(n) for n in data.get("number_ids") or []]
    for nid in nums:
        n = ctx.db.scalar(
            select(TelephonyNumber).where(
                TelephonyNumber.tenant_id == ctx.tenant_id, TelephonyNumber.id == uuid.UUID(nid)
            )
        )
        if n is None:
            raise AppError("Unknown phone number.", code="invalid_queue")
        other = next((x for x in ctx.db.scalars(select(CallCenterQueue).where(CallCenterQueue.tenant_id == ctx.tenant_id))
                      if x.id != q.id and nid in (x.number_ids or [])), None)  # fmt: skip
        if other is not None:
            raise ConflictError(
                f"{n.number_e164} already rings the queue “{other.name}”.",
                code="callcenter_number_in_use",
            )
    q.team_id, q.name, q.strategy = data["team_id"], data["name"].strip(), data["strategy"]
    q.skills = sorted({s.strip().lower()[:40] for s in data.get("skills") or [] if s.strip()})[:20]
    q.direct_user_id = data.get("direct_user_id") if data["strategy"] == "direct" else None
    q.priority, q.max_wait_s, q.max_size, q.overflow_queue_id = (
        data["priority"],
        data["max_wait_s"],
        data["max_size"],
        ov,
    )
    q.business_hours = routing.validate_hours(data.get("business_hours") or {})
    q.greeting = data["greeting"].strip()
    q.closed_message = data["closed_message"].strip()
    q.script = (data.get("script") or "").strip()
    q.number_ids, q.enabled = nums, data.get("enabled", True)
    q.recording = data.get("recording") or "inherit"
    if not q.name or not q.greeting or not q.closed_message:
        raise AppError("Name, greeting and closed message are required.", code="invalid_queue")
    ctx.db.add(q)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "A queue with this name already exists.", code="callcenter_duplicate"
        ) from None
    problems = routing.configure_numbers(ctx, q) if q.enabled else []
    events.publish(ctx.db, ctx.tenant_id, "queue.updated", "all", queue_id=str(q.id))
    _audit(
        ctx,
        "callcenter.queue.saved",
        queue_id=str(q.id),
        strategy=q.strategy,
        numbers=len(nums),
        problems=len(problems),
    )
    ctx.db.commit()
    return q, problems


def pause_queue(ctx: TenantContext, queue_id: uuid.UUID, paused: bool) -> CallCenterQueue:
    ctx.require("callcenter.queue.manage")
    q = _queue(ctx, queue_id)
    q.paused = paused
    events.publish(ctx.db, ctx.tenant_id, "queue.updated", "all", queue_id=str(q.id), paused=paused)
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "supervisor.action",
        "supervisors",
        action="queue_paused" if paused else "queue_resumed",
        queue_id=str(q.id),
    )
    _audit(
        ctx, "callcenter.queue.paused" if paused else "callcenter.queue.resumed", queue_id=str(q.id)
    )
    ctx.db.commit()
    return q


# ------------------------------------------------------------------ disposition codes


def disposition_codes(ctx: TenantContext, *, seed: bool = True) -> list[CallCenterDispositionCode]:
    stmt = select(CallCenterDispositionCode).where(
        CallCenterDispositionCode.tenant_id == ctx.tenant_id
    )
    rows = list(
        ctx.db.scalars(
            stmt.order_by(CallCenterDispositionCode.position, CallCenterDispositionCode.label)
        )
    )
    if not rows and seed:
        for i, (code, label, cat, note, fu) in enumerate(DEFAULT_CODES):
            ctx.db.add(CallCenterDispositionCode(tenant_id=ctx.tenant_id, code=code, label=label, category=cat, requires_note=note,
                                                 requires_follow_up=fu, terminal_for_campaign=cat in ("opt_out", "wrong_number"),
                                                 enabled=True, position=i))  # fmt: skip
        try:
            ctx.db.commit()
        except IntegrityError:  # another request seeded first
            ctx.db.rollback()
        rows = list(
            ctx.db.scalars(
                stmt.order_by(CallCenterDispositionCode.position, CallCenterDispositionCode.label)
            )
        )
    return rows


def save_disposition_code(
    ctx: TenantContext, code_id: uuid.UUID | None, data: dict[str, Any]
) -> CallCenterDispositionCode:
    ctx.require("callcenter.disposition.manage")
    if data["category"] not in DISPOSITION_CATEGORIES:
        raise AppError("Unknown category.", code="invalid_disposition")
    if code_id:
        row = ctx.db.scalar(select(CallCenterDispositionCode).where(CallCenterDispositionCode.tenant_id == ctx.tenant_id,
                                                                    CallCenterDispositionCode.id == code_id))  # fmt: skip
        if row is None:
            raise NotFoundError("Disposition not found.", code="callcenter_disposition_not_found")
    else:
        row = CallCenterDispositionCode(tenant_id=ctx.tenant_id, code=data["code"])
        ctx.db.add(row)
    for k in (
        "label",
        "category",
        "requires_note",
        "requires_follow_up",
        "terminal_for_campaign",
        "enabled",
        "position",
    ):
        setattr(row, k, data[k])
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError("That code already exists.", code="callcenter_duplicate") from None
    _audit(ctx, "callcenter.disposition_code.saved", code=row.code, category=row.category)
    ctx.db.commit()
    return row


# ------------------------------------------------------------------ calls


def _my_call(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    call = ctx.db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.id == call_id
        )
    )
    if call is None or (
        call.initiated_by_user_id != ctx.user_id and not ctx.can("callcenter.team.manage")
    ):
        raise NotFoundError("Call not found.", code="call_not_found")
    return call


def _entry_for(
    db: Session, tenant_id: uuid.UUID, call_id: uuid.UUID
) -> CallCenterQueueEntry | None:
    return db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == tenant_id, CallCenterQueueEntry.call_id == call_id)
                     .order_by(CallCenterQueueEntry.created_at.desc()).limit(1))  # fmt: skip


def call_out(ctx: TenantContext, limiter: RateLimiter, *, channel: str, provider_id: uuid.UUID, from_number_id: uuid.UUID,
             to: str | None, lead_id: uuid.UUID | None, idempotency_key: str) -> TelephonyCall:  # fmt: skip
    ctx.require("callcenter.call.outbound.initiate")
    p = pres.get(ctx.db, ctx.tenant_id, ctx.user_id)
    if p.current_call_id is not None:
        raise ConflictError("You are already on a call.", code="callcenter_busy")
    if ctx.db.scalar(select(func.count()).select_from(CallCenterQueueEntry).where(
            CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.offered_to == ctx.user_id,
            CallCenterQueueEntry.status == "offered")):  # fmt: skip
        raise ConflictError(
            "Answer or decline the call being offered to you first.",
            code="callcenter_offer_pending",
        )
    ctx.db.commit()
    provider = ctx.db.scalar(
        select(TelephonyProvider).where(
            TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.id == provider_id
        )
    )
    if conference.supported(provider):
        # Conference room: the customer is dialled in, then your phone / browser.
        ch = routing.agent_channel(ctx.db, ctx.tenant_id, ctx.user_id, provider)
        if ch is None:
            raise AppError(
                "Set your bridge phone or enable the softphone in dialer settings first.",
                code="callcenter_no_channel",
            )
        call = conference.start_outbound(ctx, limiter, provider_id=provider_id, from_number_id=from_number_id, to=to, lead_id=lead_id,
                                         idempotency_key=idempotency_key, channel=ch)  # fmt: skip
    else:
        call, _created = dialer.place_call(ctx, limiter, channel=channel, provider_id=provider_id, from_number_id=from_number_id, to=to,
                                           lead_id=lead_id, idempotency_key=idempotency_key)  # fmt: skip
    if not is_terminal(call.normalized_status):
        pres.start_call(ctx.db, ctx.tenant_id, ctx.user_id, call.id)
        events.publish(
            ctx.db,
            ctx.tenant_id,
            "call.outbound.started",
            "all",
            call_id=str(call.id),
            user_id=str(ctx.user_id),
        )
        ctx.db.commit()
    return call


def hangup(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    _my_call(ctx, call_id)
    call = tel.hangup(ctx, call_id)
    _sync_call_end(ctx.db, ctx.tenant_id, call)
    ctx.db.commit()
    return call


def _transfers_done(ctx: TenantContext, call_id: uuid.UUID) -> int:
    return int(ctx.db.scalar(select(func.count()).select_from(CallCenterTransfer).where(
        CallCenterTransfer.tenant_id == ctx.tenant_id, CallCenterTransfer.call_id == call_id, CallCenterTransfer.status == "completed")) or 0)  # fmt: skip


def _target_agent(
    ctx: TenantContext, ref: str, provider: TelephonyProvider | None
) -> tuple[uuid.UUID, dict[str, str]]:
    try:
        uid = uuid.UUID(ref)
    except ValueError:
        raise AppError("Choose an agent.", code="invalid_transfer") from None
    if uid == ctx.user_id:
        raise AppError("Choose another agent.", code="invalid_transfer")
    ap = ctx.db.scalar(
        select(AgentPresence).where(
            AgentPresence.tenant_id == ctx.tenant_id, AgentPresence.user_id == uid
        )
    )
    if ap is None or pres.effective(ap) != "available" or ap.current_call_id is not None:
        raise ConflictError(
            "That agent is not available right now.", code="callcenter_agent_unavailable"
        )
    ch = routing.agent_channel(ctx.db, ctx.tenant_id, uid, provider)
    if ch is None:
        raise AppError("That agent has no phone or softphone set up.", code="callcenter_no_channel")
    return uid, ch


def _target_number(ref: str) -> str:
    from app.services.crm.normalize import normalize_phone

    e164 = normalize_phone(ref, None)
    if not e164:
        raise AppError("Enter the number in international format (+…).", code="invalid_transfer")
    return e164


def transfer(
    ctx: TenantContext, call_id: uuid.UUID, *, target_type: str, target_ref: str
) -> CallCenterTransfer:
    """Blind transfer: the customer is moved right away; this agent leaves the call."""
    from app.services.telephony.adapters.twilio import connect_agent_twiml, queue_hold_twiml

    ctx.require("callcenter.call.transfer")
    call = _my_call(ctx, call_id)
    if call.channel not in ("inbound", "conference"):
        raise AppError(
            capabilities(None, call)["transfer_blind"]["reason"],
            code="callcenter_transfer_unsupported",
        )
    if is_terminal(call.normalized_status):
        raise AppError("This call has ended.", code="call_not_active")
    entry = _entry_for(ctx.db, ctx.tenant_id, call.id)
    if entry is not None and entry.status != "assigned":
        entry = None
    if _transfers_done(ctx, call.id) >= routing.MAX_TRANSFERS:
        raise AppError(
            f"A call can be transferred at most {routing.MAX_TRANSFERS} times.",
            code="callcenter_transfer_limit",
        )
    provider = ctx.db.get(TelephonyProvider, call.provider_id)
    row = CallCenterTransfer(tenant_id=ctx.tenant_id, call_id=call.id, transfer_type="blind", source_user_id=ctx.user_id,
                             target_type=target_type, target_ref=target_ref[:64], status="requested")  # fmt: skip
    ctx.db.add(row)
    new_agent: uuid.UUID | None = None
    new_queue: CallCenterQueue | None = None
    err: str | None
    if target_type == "agent":
        new_agent, ch = _target_agent(ctx, target_ref, provider)
        ctx.db.flush()
        q = ctx.db.get(CallCenterQueue, entry.queue_id) if entry else None
        err = routing.connect(ctx.db, call, q, new_agent, ch)
    elif target_type == "queue":
        new_queue = _queue(ctx, uuid.UUID(target_ref))
        if not new_queue.enabled or new_queue.paused:
            raise ConflictError("That queue is paused or disabled.", code="callcenter_queue_closed")
        ctx.db.flush()
        err = routing._redirect(ctx.db, call, queue_hold_twiml(new_queue.greeting))
    elif target_type == "number":
        e164 = _target_number(target_ref)
        row.target_ref = e164
        ctx.db.flush()
        caller_id = call.destination if call.direction == "inbound" else (call.from_e164 or "")
        err = routing._redirect(
            ctx.db,
            call,
            connect_agent_twiml(caller_id=caller_id, agent_phone=e164, client_identity=None),
        )
    else:
        raise AppError("Unknown transfer target.", code="invalid_transfer")
    if err:
        row.status, row.error = "failed", err[:300]
        _audit(
            ctx, "callcenter.call.transfer_failed", call_id=str(call.id), target_type=target_type
        )
        ctx.db.commit()
        raise AppError(
            f"The provider could not transfer the call: {err}", code="callcenter_transfer_failed"
        )
    if target_type != "agent":
        old = conference.active_for(ctx.db, ctx.tenant_id, call.id)
        if old is not None:  # the customer left the room: it ends
            conference._end_local(ctx.db, old, "transferred")
    row.status, row.completed_at = "completed", now()
    pres.end_call(ctx.db, ctx.tenant_id, ctx.user_id, call.id)  # this agent goes to wrap-up
    if entry is not None:
        entry.transfers += 1
    if new_agent is not None:
        call.initiated_by_user_id = new_agent
        if entry is not None:
            entry.assigned_to, entry.assigned_at = new_agent, now()
        pres.start_call(ctx.db, ctx.tenant_id, new_agent, call.id)
        events.publish(
            ctx.db, ctx.tenant_id, "call.transferred.to_you", str(new_agent), call_id=str(call.id)
        )
    elif new_queue is not None:
        if entry is not None:
            entry.status, entry.ended_at, entry.end_reason = (
                "cancelled",
                now(),
                f"transferred:{new_queue.id}",
            )
        ctx.db.add(CallCenterQueueEntry(tenant_id=ctx.tenant_id, queue_id=new_queue.id, call_id=call.id, lead_id=call.contact_id,
                                        priority=new_queue.priority, status="waiting", entered_at=now(), declined_by=[str(ctx.user_id)],
                                        transfers=(entry.transfers if entry else 1)))  # fmt: skip
    elif entry is not None:
        entry.end_reason = "transferred:number"
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "call.transferred",
        "all",
        call_id=str(call.id),
        target_type=target_type,
    )
    _audit(ctx, "callcenter.call.transferred", call_id=str(call.id), target_type=target_type)
    ctx.db.commit()
    return row


# ------------------------------------------------------------------ in-call controls (conference)


def hold(ctx: TenantContext, call_id: uuid.UUID, on: bool) -> dict[str, Any]:
    call = _my_call(ctx, call_id)
    conf = conference.hold(ctx, call, on)
    return {"held": conf.customer_held}


def mute(ctx: TenantContext, call_id: uuid.UUID, on: bool) -> dict[str, Any]:
    call = _my_call(ctx, call_id)
    return {"muted": conference.mute(ctx, call, on).muted}


def consult(
    ctx: TenantContext,
    call_id: uuid.UUID,
    action: str,
    target_type: str | None = None,
    target_ref: str | None = None,
) -> dict[str, Any]:
    call = _my_call(ctx, call_id)
    if action == "start":
        if _transfers_done(ctx, call.id) >= routing.MAX_TRANSFERS:
            raise AppError(
                f"A call can be transferred at most {routing.MAX_TRANSFERS} times.",
                code="callcenter_transfer_limit",
            )
        provider = ctx.db.get(TelephonyProvider, call.provider_id)
        if target_type == "agent":
            uid, ch = _target_agent(ctx, target_ref or "", provider)
            row = conference.consult_start(
                ctx, call, target_type="agent", user_id=uid, number=None, channel=ch
            )
        elif target_type == "number":
            row = conference.consult_start(
                ctx,
                call,
                target_type="number",
                user_id=None,
                number=_target_number(target_ref or ""),
                channel=None,
            )
        else:
            raise AppError("Consult an agent or a number.", code="invalid_transfer")
        return {"status": row.status}
    if action == "three_way":
        conference.consult_three_way(ctx, call)
        return {"status": "conference"}
    if action == "complete":
        entry = _entry_for(ctx.db, ctx.tenant_id, call.id)
        row = conference.consult_complete(
            ctx, call, entry if entry and entry.status == "assigned" else None
        )
        return {"status": row.status}
    if action == "cancel":
        conference.consult_cancel(ctx, call)
        return {"status": "cancelled"}
    raise AppError("Unknown action.", code="invalid_transfer")


def monitor(ctx: TenantContext, call_id: uuid.UUID, mode: str | None) -> dict[str, Any]:
    ctx.require("callcenter.team.view")
    call = ctx.db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.id == call_id
        )
    )
    if call is None:
        raise NotFoundError("Call not found.", code="call_not_found")
    if mode is None:
        conference.monitor_stop(ctx, call)
        return {"mode": None}
    provider = ctx.db.get(TelephonyProvider, call.provider_id)
    ch = routing.agent_channel(ctx.db, ctx.tenant_id, ctx.user_id, provider)
    part = conference.monitor(ctx, call, mode, ch)
    return {"mode": part.monitor_mode, "status": part.status}


def room(db: Session, call: TelephonyCall, viewer: uuid.UUID) -> dict[str, Any] | None:
    conf = conference.active_for(db, call.tenant_id, call.id)
    if conf is None:
        return None
    parts = conference.participants(db, conf)
    names = _names(db, {x.user_id for x in parts if x.user_id})
    consulting = db.scalar(select(func.count()).select_from(CallCenterTransfer).where(
        CallCenterTransfer.tenant_id == call.tenant_id, CallCenterTransfer.call_id == call.id, CallCenterTransfer.status == "consulting"))  # fmt: skip
    me = next((x for x in parts if x.user_id == viewer and x.role == "agent"), None)
    return {
        "status": conf.status, "customer_held": conf.customer_held, "recording": conf.recording, "consulting": bool(consulting),
        "my_muted": bool(me and me.muted), "my_line": me.status if me else None,
        "participants": [{"role": x.role, "name": names.get(x.user_id) if x.user_id else x.target, "status": x.status, "muted": x.muted,
                          "held": x.held, "monitor_mode": x.monitor_mode, "is_me": x.user_id == viewer} for x in parts],
    }  # fmt: skip


# ------------------------------------------------------------------ recordings


def recordings(ctx: TenantContext, call_id: uuid.UUID) -> list[dict[str, Any]]:
    ctx.require("callcenter.call.recording.view")
    call = ctx.db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.id == call_id
        )
    )
    if call is None or (
        call.initiated_by_user_id != ctx.user_id and not ctx.can("callcenter.reports.view")
    ):
        raise NotFoundError("Call not found.", code="call_not_found")
    rows = ctx.db.scalars(select(CallCenterRecording).where(CallCenterRecording.tenant_id == ctx.tenant_id, CallCenterRecording.call_id == call.id)
                          .order_by(CallCenterRecording.created_at))  # fmt: skip
    return [{"id": r.id, "status": r.status, "duration_s": r.duration_s, "created_at": r.created_at, "expires_at": r.expires_at,
             "can_download": ctx.can("callcenter.call.recording.download")} for r in rows]  # fmt: skip


def remove_recording(ctx: TenantContext, rec_id: uuid.UUID) -> None:
    ctx.require("callcenter.settings.manage")
    rec = ctx.db.scalar(
        select(CallCenterRecording).where(
            CallCenterRecording.tenant_id == ctx.tenant_id, CallCenterRecording.id == rec_id
        )
    )
    if rec is None or rec.status == "deleted":
        raise NotFoundError("Recording not found.", code="callcenter_recording_not_found")
    if not conference.delete_recording(ctx.db, rec, "manual"):
        raise AppError(
            "The provider did not delete the recording. Try again.",
            code="callcenter_recording_delete_failed",
        )
    ctx.db.commit()


# ------------------------------------------------------------------ wrap-up + follow-ups


def wrap_up(ctx: TenantContext, call_id: uuid.UUID, data: dict[str, Any]) -> CallCenterWrapup:
    call = _my_call(ctx, call_id)
    if not is_terminal(call.normalized_status):
        raise AppError("Finish the call before the wrap-up.", code="callcenter_call_active")
    code = ctx.db.scalar(select(CallCenterDispositionCode).where(CallCenterDispositionCode.tenant_id == ctx.tenant_id,
                                                                 CallCenterDispositionCode.id == data["disposition_code_id"]))  # fmt: skip
    if code is None or not code.enabled:
        raise AppError("Choose an active disposition.", code="invalid_disposition")
    notes = (data.get("notes") or "").strip()[:NOTES_MAX] or None
    if code.requires_note and not notes:
        raise AppError(f"“{code.label}” needs a note.", code="callcenter_note_required")
    fu_at = data.get("follow_up_at")
    if code.requires_follow_up and not fu_at:
        raise AppError(
            f"“{code.label}” needs a follow-up time.", code="callcenter_follow_up_required"
        )
    row = ctx.db.scalar(
        select(CallCenterWrapup).where(
            CallCenterWrapup.tenant_id == ctx.tenant_id, CallCenterWrapup.call_id == call.id
        )
    )
    if row is None:
        row = CallCenterWrapup(tenant_id=ctx.tenant_id, call_id=call.id)
        ctx.db.add(row)
    row.agent_user_id, row.disposition_code_id, row.notes, row.completed_at = (
        ctx.user_id,
        code.id,
        notes,
        now(),
    )
    # Phase 7 outcome (one vocabulary for CRM / dialer history).
    d = dialer.get_disposition(ctx, call)
    if d is None:
        d = CallDisposition(tenant_id=ctx.tenant_id, call_id=call.id)
        ctx.db.add(d)
    d.code, d.note, d.user_id, d.lead_id = (
        PHASE7_CODE[code.category],
        (notes or "")[:500] or None,
        ctx.user_id,
        call.contact_id,
    )
    lead = ctx.db.get(Lead, call.contact_id) if call.contact_id else None
    if code.category == "opt_out" and lead is not None and not lead.do_not_contact:
        lead.do_not_contact, lead.dnc_reason, lead.dnc_at = (
            True,
            "Asked not to be called again (call-center wrap-up)",
            now(),
        )
        tel._lead_activity(ctx.db, call, "lead.dnc_set", ctx.user_id, source="callcenter_wrapup")
    if fu_at:
        assignee = data.get("follow_up_assignee") or ctx.user_id
        if assignee != ctx.user_id:
            if not ctx.can("callcenter.team.manage"):
                raise ForbiddenError(
                    "Only a supervisor can assign a follow-up to someone else.", code="forbidden"
                )
            _tenant_user(ctx, assignee)
        tz = data.get("follow_up_timezone") or "UTC"
        fu = CallFollowUp(tenant_id=ctx.tenant_id, call_id=call.id, lead_id=call.contact_id, created_by=ctx.user_id,
                          follow_up_at=dialer._check_when(fu_at, tz), timezone=tz, status="pending", assigned_user_id=assignee,
                          note=(data.get("follow_up_note") or "").strip()[:500] or None)  # fmt: skip
        ctx.db.add(fu)
        ctx.db.flush()
        dialer._sync_lead_next_action(ctx, call, fu)
    ctx.db.flush()
    tel._lead_activity(
        ctx.db, call, "call.outcome_set", ctx.user_id, outcome=d.code, disposition=code.code
    )
    p = pres.get(ctx.db, ctx.tenant_id, ctx.user_id)
    if p.status == "wrap_up" and p.current_call_id is None:
        pres.finish_wrap_up(ctx.db, ctx.tenant_id, ctx.user_id)
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "call.wrapup.completed",
        "all",
        call_id=str(call.id),
        user_id=str(ctx.user_id),
    )
    _audit(
        ctx,
        "callcenter.wrapup.completed",
        call_id=str(call.id),
        code=code.code,
        follow_up=bool(fu_at),
    )
    ctx.db.commit()
    return row


def my_follow_ups(ctx: TenantContext, *, include_done: bool = False) -> list[dict[str, Any]]:
    who = CallFollowUp.assigned_user_id == ctx.user_id
    stmt = select(CallFollowUp).where(
        CallFollowUp.tenant_id == ctx.tenant_id,
        who
        | ((CallFollowUp.assigned_user_id.is_(None)) & (CallFollowUp.created_by == ctx.user_id)),
    )
    if not include_done:
        stmt = stmt.where(CallFollowUp.status == "pending")
    rows = list(ctx.db.scalars(stmt.order_by(CallFollowUp.follow_up_at).limit(200)))
    leads = {
        lead.id: lead
        for lead in ctx.db.scalars(
            select(Lead).where(
                Lead.tenant_id == ctx.tenant_id, Lead.id.in_([r.lead_id for r in rows if r.lead_id])
            )
        )
    }
    return [{"id": r.id, "call_id": r.call_id, "lead_id": r.lead_id, "lead_name": _lead_name(leads.get(r.lead_id)) if r.lead_id else None,
             "follow_up_at": r.follow_up_at, "timezone": r.timezone, "note": r.note, "status": r.status,
             "overdue": r.status == "pending" and r.follow_up_at < now()} for r in rows]  # fmt: skip


def set_follow_up_status(ctx: TenantContext, follow_up_id: uuid.UUID, status: str) -> None:
    fu = ctx.db.scalar(
        select(CallFollowUp).where(
            CallFollowUp.tenant_id == ctx.tenant_id, CallFollowUp.id == follow_up_id
        )
    )
    if fu is None or (fu.assigned_user_id not in (ctx.user_id, None) and not ctx.can("callcenter.team.manage")) or (
            fu.assigned_user_id is None and fu.created_by != ctx.user_id):  # fmt: skip
        raise NotFoundError("Follow-up not found.", code="follow_up_not_found")
    if status not in ("done", "cancelled", "pending"):
        raise AppError("Unknown status.", code="invalid_follow_up")
    fu.status = status
    call = ctx.db.get(TelephonyCall, fu.call_id)
    if call is not None:
        dialer._sync_lead_next_action(ctx, call, fu)
    _audit(ctx, "callcenter.follow_up.updated", follow_up_id=str(fu.id), status=status)
    ctx.db.commit()


def _lead_name(lead: Lead | None) -> str | None:
    if lead is None:
        return None
    return (
        lead.display_name
        or " ".join(x for x in (lead.first_name, lead.last_name) if x)
        or lead.company_name
        or "Contact"
    )


# ------------------------------------------------------------------ workspace + supervisor


def _caller(ctx: TenantContext, call: TelephonyCall) -> dict[str, Any]:
    out: dict[str, Any] = {"number": dialer.masked(ctx, call.from_e164) if call.direction == "inbound" else dialer.masked(ctx, call.destination),
                           "lead": None}  # fmt: skip
    if call.contact_id and ctx.can("callcenter.contact.view"):
        try:
            out["lead"] = dialer.contact_context(ctx, call.contact_id)
        except (NotFoundError, ForbiddenError):
            out["lead"] = None
    return out


def workspace(ctx: TenantContext) -> dict[str, Any]:
    ctx.require("callcenter.workspace.view")
    t = now()
    p = pres.get(ctx.db, ctx.tenant_id, ctx.user_id)
    settings = pres.settings(ctx.db, ctx.tenant_id)
    offers = []
    for e in ctx.db.scalars(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == ctx.tenant_id,
                                                               CallCenterQueueEntry.offered_to == ctx.user_id, CallCenterQueueEntry.status == "offered")):  # fmt: skip
        q, call = ctx.db.get(CallCenterQueue, e.queue_id), ctx.db.get(TelephonyCall, e.call_id)
        if q and call:
            offers.append({"entry_id": e.id, "queue": q.name, "wait_s": _wait_s(e, t), "expires_at": e.offer_expires_at,
                           "caller": _caller(ctx, call), "transfers": e.transfers})  # fmt: skip
    current = None
    call = ctx.db.get(TelephonyCall, p.current_call_id) if p.current_call_id else None
    if call is None and p.status == "wrap_up":  # the call being wrapped up
        call = ctx.db.scalar(select(TelephonyCall).where(TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.initiated_by_user_id == ctx.user_id)
                             .order_by(TelephonyCall.created_at.desc()).limit(1))  # fmt: skip
    if call is not None:
        entry = _entry_for(ctx.db, ctx.tenant_id, call.id)
        q = ctx.db.get(CallCenterQueue, entry.queue_id) if entry else None
        wrapped = ctx.db.scalar(select(func.count()).select_from(CallCenterWrapup).where(CallCenterWrapup.tenant_id == ctx.tenant_id,
                                                                                         CallCenterWrapup.call_id == call.id))  # fmt: skip
        current = {"call_id": call.id, "direction": call.direction, "channel": call.channel, "status": call.normalized_status,
                   "answered_at": call.answered_at, "ended_at": call.ended_at, "duration_seconds": call.duration_seconds,
                   "queue": q.name if q else None, "script": q.script if q else "", "caller": _caller(ctx, call),
                   "wrapped_up": bool(wrapped), "capabilities": capabilities(ctx.db.get(TelephonyProvider, call.provider_id), call, db=ctx.db, tenant_id=ctx.tenant_id),
                   "room": room(ctx.db, call, ctx.user_id)}  # fmt: skip
    my_teams = set(ctx.db.scalars(select(CallCenterTeamMember.team_id).where(CallCenterTeamMember.tenant_id == ctx.tenant_id,
                                                                             CallCenterTeamMember.user_id == ctx.user_id,
                                                                             CallCenterTeamMember.enabled.is_(True))))  # fmt: skip
    queues = [q for q in list_queues(ctx) if q["team_id"] in my_teams]
    default_provider = ctx.db.scalar(select(TelephonyProvider).where(TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.enabled.is_(True),
                                                                     TelephonyProvider.deleted_at.is_(None)).limit(1))  # fmt: skip
    channel = routing.agent_channel(ctx.db, ctx.tenant_id, ctx.user_id, default_provider)
    ctx.db.commit()
    return {
        "presence": presence_dict(p, t), "offers": offers, "current": current, "queues": queues,
        "member_of_team": bool(my_teams), "channel": channel, "settings": {"wrap_up_s": settings.wrap_up_s, "offer_timeout_s": settings.offer_timeout_s,
                                                                             "recording_policy": settings.recording_policy},
        "capabilities": capabilities(default_provider, db=ctx.db, tenant_id=ctx.tenant_id), "cursor": events.latest_id(ctx.db, ctx.tenant_id),
    }  # fmt: skip


def presence_dict(p: AgentPresence, t: datetime) -> dict[str, Any]:
    return {"status": pres.effective(p, t), "stored_status": p.status, "reason": p.status_reason, "version": p.version,
            "since": p.status_since, "wrap_up_until": p.wrap_up_until, "current_call_id": p.current_call_id,
            "lease_expires_at": p.lease_expires_at}  # fmt: skip


def supervisor(ctx: TenantContext) -> dict[str, Any]:
    ctx.require("callcenter.team.view")
    t = now()
    members = list(
        ctx.db.scalars(
            select(CallCenterTeamMember).where(CallCenterTeamMember.tenant_id == ctx.tenant_id)
        )
    )
    teams = {
        x.id: x.name
        for x in ctx.db.scalars(
            select(CallCenterTeam).where(CallCenterTeam.tenant_id == ctx.tenant_id)
        )
    }
    presence = {
        p.user_id: p
        for p in ctx.db.scalars(
            select(AgentPresence).where(AgentPresence.tenant_id == ctx.tenant_id)
        )
    }
    names = _names(ctx.db, {m.user_id for m in members} | set(presence))
    agents: dict[uuid.UUID, dict[str, Any]] = {}
    for m in members:
        a = agents.setdefault(
            m.user_id,
            {"user_id": m.user_id, "name": names.get(m.user_id, "—"), "teams": [], "skills": set()},
        )
        a["teams"].append(teams.get(m.team_id, "—"))
        a["skills"] |= set(m.skills or [])
    for uid, a in agents.items():
        ap = presence.get(uid)
        a["skills"] = sorted(a["skills"])
        a.update(
            presence_dict(ap, t)
            if ap
            else {
                "status": "offline",
                "since": None,
                "reason": None,
                "version": 0,
                "current_call_id": None,
            }
        )
        a["status_for_s"] = int((t - ap.status_since).total_seconds()) if ap else None
    entries = list(ctx.db.scalars(select(CallCenterQueueEntry).where(
        CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.status.in_((*routing.OPEN, "assigned")),
        CallCenterQueueEntry.entered_at >= t - timedelta(hours=12))))  # fmt: skip
    qnames = {
        q.id: q.name
        for q in ctx.db.scalars(
            select(CallCenterQueue).where(CallCenterQueue.tenant_id == ctx.tenant_id)
        )
    }
    waiting: list[dict[str, Any]] = [{"entry_id": e.id, "queue": qnames.get(e.queue_id, "—"), "status": e.status, "wait_s": _wait_s(e, t),
                "offered_to": names.get(e.offered_to) if e.offered_to else None} for e in entries if e.status in routing.OPEN]  # fmt: skip
    active_ids = [e.call_id for e in entries if e.status == "assigned"]
    active_calls = list(ctx.db.scalars(select(TelephonyCall).where(TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.normalized_status.not_in(TERMINAL),
                                                                   ((TelephonyCall.id.in_(active_ids)) | (TelephonyCall.id.in_([p.current_call_id for p in presence.values() if p.current_call_id]))))))  # fmt: skip
    active = [{"call_id": c.id, "agent": names.get(c.initiated_by_user_id, "—") if c.initiated_by_user_id else "—", "direction": c.direction,
               "status": c.normalized_status, "talk_s": int((t - c.answered_at).total_seconds()) if c.answered_at else None,
               "in_room": conference.active_for(ctx.db, ctx.tenant_id, c.id) is not None, "my_monitor_mode": _my_monitor(ctx, c)}
              for c in active_calls]  # fmt: skip
    since = t.replace(hour=0, minute=0, second=0, microsecond=0)
    today = dict(ctx.db.execute(select(CallCenterQueueEntry.status, func.count()).where(
        CallCenterQueueEntry.tenant_id == ctx.tenant_id, CallCenterQueueEntry.entered_at >= since).group_by(CallCenterQueueEntry.status)).all())  # fmt: skip
    providers: list[dict[str, Any]] = [{"id": pv.id, "name": pv.display_name, "status": pv.status, "enabled": pv.enabled, "last_event_at": pv.last_event_at,
                  "last_test_result": pv.last_test_result} for pv in ctx.db.scalars(select(TelephonyProvider).where(
                      TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.deleted_at.is_(None)))]  # fmt: skip
    alerts = []
    for w in waiting:
        if w["wait_s"] > 120:
            alerts.append(
                {
                    "level": "warning",
                    "message": f"A caller has waited {w['wait_s'] // 60} min in {w['queue']}.",
                }
            )
    if waiting and not any(a["status"] == "available" for a in agents.values()):
        alerts.append(
            {"level": "critical", "message": "Callers are waiting and no agent is available."}
        )
    for pr in providers:
        if pr["enabled"] and pr["last_test_result"] == "failed":
            alerts.append(
                {
                    "level": "warning",
                    "message": f"Provider {pr['name']}: last connection test failed.",
                }
            )
    ctx.db.commit()
    return {"agents": sorted(agents.values(), key=lambda a: a["name"]), "waiting": sorted(waiting, key=lambda w: -w["wait_s"]),
            "active_calls": active, "today": {"offered_calls": sum(today.values()), "by_status": today}, "providers": providers,
            "alerts": alerts, "queues": list_queues(ctx), "generated_at": t, "cursor": events.latest_id(ctx.db, ctx.tenant_id),
            "monitoring_enabled": pres.settings(ctx.db, ctx.tenant_id).monitoring_enabled}  # fmt: skip


def _my_monitor(ctx: TenantContext, call: TelephonyCall) -> str | None:
    conf = conference.active_for(ctx.db, ctx.tenant_id, call.id)
    if conf is None:
        return None
    mine = next(
        (
            x
            for x in conference.participants(ctx.db, conf)
            if x.role == "supervisor" and x.user_id == ctx.user_id
        ),
        None,
    )
    return mine.monitor_mode if mine else None


def history(
    ctx: TenantContext, *, limit: int = 50, before: datetime | None = None
) -> list[dict[str, Any]]:
    ctx.require("callcenter.workspace.view")
    stmt = select(TelephonyCall).where(
        TelephonyCall.tenant_id == ctx.tenant_id,
        TelephonyCall.channel.in_(("inbound", "phone_bridge", "softphone", "conference")),
    )
    if not ctx.can("callcenter.reports.view"):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id == ctx.user_id)
    if before:
        stmt = stmt.where(TelephonyCall.created_at < before)
    calls = list(
        ctx.db.scalars(stmt.order_by(TelephonyCall.created_at.desc()).limit(min(limit, 100)))
    )
    ids = [c.id for c in calls]
    wraps = {
        w.call_id: w
        for w in ctx.db.scalars(
            select(CallCenterWrapup).where(
                CallCenterWrapup.tenant_id == ctx.tenant_id, CallCenterWrapup.call_id.in_(ids)
            )
        )
    }
    codes = {
        c.id: c.label
        for c in ctx.db.scalars(
            select(CallCenterDispositionCode).where(
                CallCenterDispositionCode.tenant_id == ctx.tenant_id
            )
        )
    }
    entries = {
        e.call_id: e
        for e in ctx.db.scalars(
            select(CallCenterQueueEntry).where(
                CallCenterQueueEntry.tenant_id == ctx.tenant_id,
                CallCenterQueueEntry.call_id.in_(ids),
            )
        )
    }
    qnames = {
        q.id: q.name
        for q in ctx.db.scalars(
            select(CallCenterQueue).where(CallCenterQueue.tenant_id == ctx.tenant_id)
        )
    }
    names = _names(ctx.db, {c.initiated_by_user_id for c in calls if c.initiated_by_user_id})
    leads = {
        lead.id: lead
        for lead in ctx.db.scalars(
            select(Lead).where(
                Lead.tenant_id == ctx.tenant_id,
                Lead.id.in_([c.contact_id for c in calls if c.contact_id]),
            )
        )
    }
    recs: dict[uuid.UUID, int] = {}
    if ctx.can("callcenter.call.recording.view"):
        for r in ctx.db.scalars(select(CallCenterRecording).where(CallCenterRecording.tenant_id == ctx.tenant_id, CallCenterRecording.call_id.in_(ids),
                                                                  CallCenterRecording.status == "completed")):  # fmt: skip
            recs[r.call_id] = recs.get(r.call_id, 0) + 1
    out = []
    for c in calls:
        e, w = entries.get(c.id), wraps.get(c.id)
        out.append({"call_id": c.id, "created_at": c.created_at, "direction": c.direction, "channel": c.channel, "status": c.normalized_status,
                    "duration_seconds": c.duration_seconds, "agent": names.get(c.initiated_by_user_id) if c.initiated_by_user_id else None,
                    "queue": qnames.get(e.queue_id) if e else None, "queue_outcome": e.status if e else None,
                    "wait_s": _wait_s(e, c.ended_at or now()) if e else None, "disposition": codes.get(w.disposition_code_id) if w else None,
                    "notes": w.notes if w else None, "number": dialer.masked(ctx, c.from_e164 if c.direction == "inbound" else c.destination),
                    "lead_name": _lead_name(leads.get(c.contact_id)) if c.contact_id else None,
                    "recordings": recs.get(c.id, 0)})  # fmt: skip
    return out


def assist(ctx: TenantContext, call_id: uuid.UUID, question: str) -> dict[str, Any]:
    """AI assist: knowledge-base passages for the agent's question (labelled AI; the agent decides)."""
    from app.db.models_kb import KbCollection
    from app.services.kb.embeddings import get_embedder
    from app.services.kb.search import search

    call = _my_call(ctx, call_id)
    entry = _entry_for(ctx.db, ctx.tenant_id, call.id)
    q = ctx.db.get(CallCenterQueue, entry.queue_id) if entry else None
    cols = list(
        ctx.db.scalars(
            select(KbCollection.id).where(
                KbCollection.tenant_id == ctx.tenant_id, KbCollection.status == "active"
            )
        )
    )
    res = search(ctx.db, ctx.tenant_id, cols, question, limit=3, embedder=get_embedder())
    return {"label": "AI suggestion: check before you say it", "script": q.script if q else "",
            "mode": res.mode, "degraded_reason": res.degraded_reason,
            "passages": [{"title": h.title, "collection": h.collection, "text": h.text[:600]} for h in res.hits]}  # fmt: skip


# ------------------------------------------------------------------ worker


def _sync_call_end(db: Session, tenant_id: uuid.UUID, call: TelephonyCall) -> None:
    if not is_terminal(call.normalized_status):
        return
    for conf in db.scalars(select(CallCenterConference).where(CallCenterConference.tenant_id == tenant_id, CallCenterConference.call_id == call.id,
                                                              CallCenterConference.status != "ended")):  # fmt: skip
        conference._end_local(db, conf, "call_ended")
        for part in conference.participants(db, conf, live=False):
            if part.role in ("consult", "supervisor") and part.user_id:
                conference._release(db, tenant_id, part.user_id, call.id)
    for p in db.scalars(
        select(AgentPresence).where(
            AgentPresence.tenant_id == tenant_id, AgentPresence.current_call_id == call.id
        )
    ):
        pres.end_call(db, tenant_id, p.user_id, call.id)
    for e in db.scalars(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == tenant_id, CallCenterQueueEntry.call_id == call.id,
                                                           CallCenterQueueEntry.status == "assigned", CallCenterQueueEntry.ended_at.is_(None))):  # fmt: skip
        e.ended_at, e.end_reason = call.ended_at or now(), e.end_reason or "completed"


def tick(db: Session, tenant_id: uuid.UUID) -> int:
    set_rls_context(db, tenant_id=str(tenant_id))
    n = 0
    # Agents whose call ended at the provider go to wrap-up.
    for p in list(
        db.scalars(
            select(AgentPresence).where(
                AgentPresence.tenant_id == tenant_id, AgentPresence.current_call_id.is_not(None)
            )
        )
    ):
        call = db.get(TelephonyCall, p.current_call_id)
        if call is None:
            p.current_call_id = None
            n += 1
        elif is_terminal(call.normalized_status):
            _sync_call_end(db, tenant_id, call)
            n += 1
    # Rooms whose call has ended (e.g. no agent on it) are closed.
    for conf in list(db.scalars(select(CallCenterConference).where(CallCenterConference.tenant_id == tenant_id,
                                                                   CallCenterConference.status != "ended"))):  # fmt: skip
        call = db.get(TelephonyCall, conf.call_id)
        if call is not None and is_terminal(call.normalized_status):
            _sync_call_end(db, tenant_id, call)
            n += 1
    n += routing.offer_next(db, tenant_id)
    n += pres.reconcile(db, tenant_id)
    n += conference.purge_expired(db, tenant_id)  # recordings past retention
    db.commit()
    return n


def run_once(db_factory: Any) -> str | None:
    db = db_factory()
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_callcenter_active_tenants()")).all()]
        db.commit()
        did = None
        for tid in tenants:
            try:
                if tick(db, tid):
                    did = "callcenter"
            except Exception:
                logger.exception("callcenter_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
        return did
    finally:
        db.close()
