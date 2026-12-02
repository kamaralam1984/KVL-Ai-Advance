# ruff: noqa: E501
"""Conference topology for human calls (ADR-1501 amendment).

Every connected call-center call is a provider conference room: the customer and the
agent are participants. That makes these controls real (provider-confirmed):

* hold / resume the customer (hold music), mute the agent (phone or browser);
* consult transfer: customer on hold, a colleague or number joins, then complete
  (you leave, they stay), make it a 3-way call, or cancel;
* supervisor listen / whisper (coach) / barge — only when the workspace enables
  monitoring with a caller disclosure, and the agent always sees who is on the line;
* recording from the start of the conference when the policy says so (disclosure
  spoken first), audio kept at the provider, streamed through short-lived signed links.

State shown to users comes from provider callbacks (participant join/leave/hold);
a request the provider rejects is reported and rolled back, never assumed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_callcenter import (
    CallCenterConference,
    CallCenterParticipant,
    CallCenterQueue,
    CallCenterQueueEntry,
    CallCenterRecording,
    CallCenterSettings,
    CallCenterTransfer,
)
from app.db.models_telephony import TelephonyCall, TelephonyProvider
from app.db.session import set_rls_context
from app.services.callcenter import events
from app.services.callcenter import presence as pres
from app.services.telephony import registry
from app.services.telephony import service as tel
from app.services.telephony.adapters.base import ParticipantRequest, ProviderAdapter, ProviderError
from app.services.telephony.adapters.twilio import mask_e164
from app.services.telephony.lifecycle import is_terminal
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.callcenter")
LINK_TTL_S: Final = 300
FAILED_CALL: Final = frozenset({"busy", "no-answer", "failed", "canceled"})


class ConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def conference_url(p: TelephonyProvider) -> str:
    return f"{registry.webhook_url(p.provider_key, p.id)}/conference"


def recording_url(p: TelephonyProvider) -> str:
    return f"{registry.webhook_url(p.provider_key, p.id)}/recording"


@contextmanager
def _adapter(db: Session, p: TelephonyProvider) -> Iterator[ProviderAdapter]:
    a = tel.adapter_for(db, p)
    try:
        yield a
    finally:
        tel._close(a)


def supported(p: TelephonyProvider | None) -> bool:
    return bool(p and p.enabled and p.capabilities.get("conference"))


def recording_on(db: Session, tenant_id: uuid.UUID, queue: CallCenterQueue | None) -> bool:
    s = pres.settings(db, tenant_id)
    mode = (
        queue.recording
        if queue is not None and queue.recording != "inherit"
        else s.recording_policy
    )
    return mode == "all"


def disclosure(s: CallCenterSettings, record: bool) -> str | None:
    if (record or s.monitoring_enabled) and s.recording_disclosure:
        return s.recording_disclosure
    return None


def agent_target(channel: dict[str, str]) -> tuple[str, str]:
    if channel["kind"] == "softphone":
        return f"client:{channel['identity']}", "browser"
    return channel["phone"], mask_e164(channel["phone"]) or "phone"


def active_for(
    db: Session, tenant_id: uuid.UUID, call_id: uuid.UUID
) -> CallCenterConference | None:
    return db.scalar(select(CallCenterConference).where(CallCenterConference.tenant_id == tenant_id, CallCenterConference.call_id == call_id,
                                                        CallCenterConference.status != "ended")
                     .order_by(CallCenterConference.created_at.desc()).limit(1))  # fmt: skip


def participants(
    db: Session, conf: CallCenterConference, *, live: bool = True
) -> list[CallCenterParticipant]:
    stmt = select(CallCenterParticipant).where(
        CallCenterParticipant.tenant_id == conf.tenant_id,
        CallCenterParticipant.conference_id == conf.id,
    )
    if live:
        stmt = stmt.where(CallCenterParticipant.status.in_(("connecting", "joined")))
    return list(db.scalars(stmt.order_by(CallCenterParticipant.created_at)))


def _one(
    db: Session, conf: CallCenterConference, role: str, user_id: uuid.UUID | None = None
) -> CallCenterParticipant | None:
    for x in participants(db, conf):
        if x.role == role and (user_id is None or x.user_id == user_id):
            return x
    return None


def _sid(db: Session, conf: CallCenterConference, a: ProviderAdapter) -> str:
    if conf.conference_sid is None:
        conf.conference_sid = a.find_conference(conf.name)
        if conf.conference_sid is None:
            raise ConflictError(
                "The call room is not live yet. Try again in a moment.",
                code="callcenter_conference_not_ready",
            )
    return conf.conference_sid


def _new(db: Session, call: TelephonyCall, record: bool) -> CallCenterConference:
    conf = CallCenterConference(tenant_id=call.tenant_id, call_id=call.id, provider_id=call.provider_id,
                                name=f"kvl-{uuid.uuid4().hex[:24]}", status="pending", recording=record)  # fmt: skip
    db.add(conf)
    db.flush()
    db.add(CallCenterParticipant(tenant_id=call.tenant_id, conference_id=conf.id, role="customer", provider_call_sid=call.provider_call_id,
                                 target=mask_e164(call.from_e164 if call.direction == "inbound" else call.destination), status="connecting"))  # fmt: skip
    return conf


def room_twiml(
    db: Session, call: TelephonyCall, p: TelephonyProvider, conf: CallCenterConference
) -> str:
    from app.services.telephony.adapters.twilio import conference_twiml

    s = pres.settings(db, call.tenant_id)
    return conference_twiml(conf.name, status_callback_url=conference_url(p), say=disclosure(s, conf.recording),
                            record=conf.recording, recording_callback_url=recording_url(p))  # fmt: skip


def _add(db: Session, a: ProviderAdapter, p: TelephonyProvider, conf: CallCenterConference, call: TelephonyCall, *, role: str,
         user_id: uuid.UUID | None, to: str, target: str, end_on_exit: bool, muted: bool = False,
         coach_sid: str | None = None, mode: str | None = None) -> CallCenterParticipant:  # fmt: skip
    caller_id = call.destination if call.direction == "inbound" else (call.from_e164 or "")
    sid = a.add_participant(conf.name, ParticipantRequest(from_e164=caller_id, to=to, label=f"{role}-{uuid.uuid4().hex[:6]}",
                                                          status_callback_url=conference_url(p), start_conference_on_enter=True,
                                                          end_conference_on_exit=end_on_exit, muted=muted,
                                                          coaching=coach_sid is not None, call_sid_to_coach=coach_sid))  # fmt: skip
    part = CallCenterParticipant(tenant_id=conf.tenant_id, conference_id=conf.id, role=role, user_id=user_id, target=target,
                                 provider_call_sid=sid, status="connecting", muted=muted, monitor_mode=mode)  # fmt: skip
    db.add(part)
    db.flush()
    return part


# ------------------------------------------------------------------ connect (accept / outbound)


def connect_inbound(
    db: Session,
    call: TelephonyCall,
    queue: CallCenterQueue | None,
    agent_id: uuid.UUID,
    channel: dict[str, str],
) -> str | None:
    """Move the waiting caller into a new room and dial the agent in. Returns an error
    message (and leaves the caller in the queue) or None."""
    from app.services.telephony.adapters.twilio import queue_hold_twiml

    p = db.get(TelephonyProvider, call.provider_id)
    if p is None or not call.provider_call_id:
        return "The call is not live at the provider."
    old = active_for(db, call.tenant_id, call.id)
    conf = _new(db, call, recording_on(db, call.tenant_id, queue))
    to, target = agent_target(channel)
    with _adapter(db, p) as a:
        try:
            a.update_call_twiml(call.provider_call_id, room_twiml(db, call, p, conf))
        except ProviderError as exc:
            conf.status, conf.ended_at = "ended", now()
            return exc.message
        if (
            old is not None
        ):  # blind transfer to an agent: the previous room ends with the caller leaving it
            _end_local(db, old, "transferred")
        try:
            _add(
                db,
                a,
                p,
                conf,
                call,
                role="agent",
                user_id=agent_id,
                to=to,
                target=target,
                end_on_exit=True,
            )
        except ProviderError as exc:
            try:
                a.update_call_twiml(
                    call.provider_call_id, queue_hold_twiml(queue.greeting if queue else "")
                )
            except ProviderError:
                logger.warning("callcenter_requeue_failed", extra={"call_id": str(call.id)})
            conf.status, conf.ended_at = "ended", now()
            return exc.message
    return None


def start_outbound(ctx: TenantContext, limiter: Any, *, provider_id: uuid.UUID, from_number_id: uuid.UUID, to: str | None,
                   lead_id: uuid.UUID | None, idempotency_key: str, channel: dict[str, str]) -> TelephonyCall:  # fmt: skip
    """Outbound human call: every Phase 6/7 policy check runs in initiate_call; the customer
    is dialled into a room, then the agent is dialled in."""
    name = f"kvl-{uuid.uuid4().hex[:24]}"
    record = recording_on(ctx.db, ctx.tenant_id, None)

    def factory(call: TelephonyCall) -> str:
        from app.services.telephony.adapters.twilio import conference_twiml

        p = ctx.db.get(TelephonyProvider, call.provider_id)
        if p is None:
            raise NotFoundError("Provider not found.", code="provider_not_found")
        s = pres.settings(ctx.db, ctx.tenant_id)
        return conference_twiml(name, status_callback_url=conference_url(p), say=disclosure(s, record), record=record,
                                recording_callback_url=recording_url(p))  # fmt: skip

    call, created = tel.initiate_call(ctx, limiter, provider_id=provider_id, from_number_id=from_number_id, to=to, lead_id=lead_id,
                                      idempotency_key=idempotency_key, source_type="manual", channel="conference",
                                      twiml_factory=factory)  # fmt: skip
    if not created or is_terminal(call.normalized_status) or not call.provider_call_id:
        return call
    p = ctx.db.get(TelephonyProvider, call.provider_id)
    if p is None:
        return call
    conf = CallCenterConference(
        tenant_id=ctx.tenant_id,
        call_id=call.id,
        provider_id=p.id,
        name=name,
        status="pending",
        recording=record,
    )
    ctx.db.add(conf)
    ctx.db.flush()
    ctx.db.add(CallCenterParticipant(tenant_id=ctx.tenant_id, conference_id=conf.id, role="customer", provider_call_sid=call.provider_call_id,
                                     target=mask_e164(call.destination), status="connecting"))  # fmt: skip
    to_agent, target = agent_target(channel)
    with _adapter(ctx.db, p) as a:
        try:
            _add(
                ctx.db,
                a,
                p,
                conf,
                call,
                role="agent",
                user_id=ctx.user_id,
                to=to_agent,
                target=target,
                end_on_exit=True,
            )
        except ProviderError as exc:
            conf.status, conf.ended_at = "ended", now()
            tel.system_hangup(ctx.db, call, actor_id=ctx.user_id, reason="agent_unreachable")
            ctx.db.commit()
            raise AppError(
                f"Your phone could not be connected: {exc.message}",
                code="callcenter_connect_failed",
            ) from None
    ctx.db.commit()
    return call


# ------------------------------------------------------------------ controls


def _ctx_conf(
    ctx: TenantContext, call: TelephonyCall
) -> tuple[CallCenterConference, TelephonyProvider]:
    if is_terminal(call.normalized_status):
        raise AppError("This call has ended.", code="call_not_active")
    conf = active_for(ctx.db, ctx.tenant_id, call.id)
    p = ctx.db.get(TelephonyProvider, call.provider_id)
    if conf is None or p is None or not supported(p):
        raise AppError(
            "This call is not in a call room, so this control is not available.",
            code="callcenter_control_unsupported",
        )
    return conf, p


def _me(ctx: TenantContext, conf: CallCenterConference) -> CallCenterParticipant:
    me = _one(ctx.db, conf, "agent", ctx.user_id)
    if me is None:
        raise ForbiddenError("You are not the agent on this call.", code="forbidden")
    return me


def hold(ctx: TenantContext, call: TelephonyCall, on: bool) -> CallCenterConference:
    ctx.require("callcenter.call.hold")
    conf, p = _ctx_conf(ctx, call)
    _me(ctx, conf)
    cust = _one(ctx.db, conf, "customer")
    if cust is None or cust.status != "joined" or not cust.provider_call_sid:
        raise ConflictError(
            "The customer is not connected yet.", code="callcenter_customer_not_joined"
        )
    if conf.customer_held == on:
        return conf  # idempotent
    with _adapter(ctx.db, p) as a:
        try:
            a.update_participant(_sid(ctx.db, conf, a), cust.provider_call_sid, hold=on)
        except ProviderError as exc:
            raise AppError(
                f"The provider refused: {exc.message}", code="callcenter_provider_refused"
            ) from None
    conf.customer_held = cust.held = on
    events.publish(
        ctx.db, ctx.tenant_id, "call.held" if on else "call.resumed", "all", call_id=str(call.id)
    )
    _audit(ctx, "callcenter.call.hold" if on else "callcenter.call.resume", call_id=str(call.id))
    ctx.db.commit()
    return conf


def mute(ctx: TenantContext, call: TelephonyCall, on: bool) -> CallCenterParticipant:
    conf, p = _ctx_conf(ctx, call)
    me = _me(ctx, conf)
    if me.status != "joined" or not me.provider_call_sid:
        raise ConflictError("Your line is not connected yet.", code="callcenter_agent_not_joined")
    if me.muted != on:
        with _adapter(ctx.db, p) as a:
            try:
                a.update_participant(_sid(ctx.db, conf, a), me.provider_call_sid, muted=on)
            except ProviderError as exc:
                raise AppError(
                    f"The provider refused: {exc.message}", code="callcenter_provider_refused"
                ) from None
        me.muted = on
        ctx.db.commit()
    return me


def consult_start(ctx: TenantContext, call: TelephonyCall, *, target_type: str, user_id: uuid.UUID | None, number: str | None,
                  channel: dict[str, str] | None) -> CallCenterTransfer:  # fmt: skip
    ctx.require("callcenter.call.transfer")
    conf, p = _ctx_conf(ctx, call)
    _me(ctx, conf)
    if _one(ctx.db, conf, "consult") is not None:
        raise ConflictError(
            "A consultation is already in progress.", code="callcenter_consult_active"
        )
    if target_type == "agent" and user_id is not None and channel is not None:
        to, target = agent_target(channel)
    elif target_type == "number" and number:
        to, target = number, mask_e164(number) or "number"
    else:
        raise AppError("Choose who to consult.", code="invalid_transfer")
    if not conf.customer_held:
        hold(ctx, call, True)
    row = CallCenterTransfer(tenant_id=ctx.tenant_id, call_id=call.id, transfer_type="consult", source_user_id=ctx.user_id,
                             target_type=target_type, target_ref=str(user_id) if user_id else target, status="consulting")  # fmt: skip
    ctx.db.add(row)
    with _adapter(ctx.db, p) as a:
        try:
            _add(
                ctx.db,
                a,
                p,
                conf,
                call,
                role="consult",
                user_id=user_id,
                to=to,
                target=target,
                end_on_exit=False,
            )
        except ProviderError as exc:
            row.status, row.error = "failed", exc.message[:300]
            ctx.db.commit()
            hold(ctx, call, False)
            raise AppError(
                f"Could not reach them: {exc.message}", code="callcenter_transfer_failed"
            ) from None
    if user_id is not None:
        pres.start_call(ctx.db, ctx.tenant_id, user_id, call.id)
        events.publish(
            ctx.db,
            ctx.tenant_id,
            "call.consult.incoming",
            str(user_id),
            call_id=str(call.id),
            from_user=str(ctx.user_id),
        )
    events.publish(ctx.db, ctx.tenant_id, "call.consult.started", "all", call_id=str(call.id))
    _audit(ctx, "callcenter.call.consult_started", call_id=str(call.id), target_type=target_type)
    ctx.db.commit()
    return row


def _consult(
    ctx: TenantContext, call: TelephonyCall
) -> tuple[CallCenterConference, TelephonyProvider, CallCenterParticipant, CallCenterTransfer]:
    conf, p = _ctx_conf(ctx, call)
    _me(ctx, conf)
    part = _one(ctx.db, conf, "consult")
    row = ctx.db.scalar(select(CallCenterTransfer).where(CallCenterTransfer.tenant_id == ctx.tenant_id, CallCenterTransfer.call_id == call.id,
                                                         CallCenterTransfer.status == "consulting").order_by(CallCenterTransfer.created_at.desc()).limit(1))  # fmt: skip
    if part is None or row is None:
        raise ConflictError("There is no consultation on this call.", code="callcenter_no_consult")
    return conf, p, part, row


def consult_three_way(ctx: TenantContext, call: TelephonyCall) -> None:
    _conf, _p, part, _row = _consult(ctx, call)
    if part.status != "joined":
        raise ConflictError("They have not answered yet.", code="callcenter_consult_not_joined")
    hold(ctx, call, False)
    events.publish(ctx.db, ctx.tenant_id, "call.conference.started", "all", call_id=str(call.id))
    _audit(ctx, "callcenter.call.three_way", call_id=str(call.id))
    ctx.db.commit()


def consult_complete(
    ctx: TenantContext, call: TelephonyCall, entry: CallCenterQueueEntry | None
) -> CallCenterTransfer:
    """You leave; the consulted person stays with the customer."""
    conf, p, part, row = _consult(ctx, call)
    if part.status != "joined" or not part.provider_call_sid:
        raise ConflictError("They have not answered yet.", code="callcenter_consult_not_joined")
    me = _me(ctx, conf)
    with _adapter(ctx.db, p) as a:
        try:
            sid = _sid(ctx.db, conf, a)
            a.update_participant(sid, part.provider_call_sid, end_conference_on_exit=True)
            if me.provider_call_sid:
                a.update_participant(sid, me.provider_call_sid, end_conference_on_exit=False)
                a.remove_participant(sid, me.provider_call_sid)
        except ProviderError as exc:
            raise AppError(
                f"The provider refused: {exc.message}", code="callcenter_provider_refused"
            ) from None
    me.status, me.left_at, me.end_reason = "left", now(), "transferred"
    part.role = "agent"
    row.status, row.completed_at = "completed", now()
    if entry is not None:
        entry.transfers += 1
    pres.end_call(ctx.db, ctx.tenant_id, ctx.user_id, call.id)
    if part.user_id is not None:
        call.initiated_by_user_id = part.user_id
        if entry is not None:
            entry.assigned_to, entry.assigned_at = part.user_id, now()
    _unhold_raw(ctx.db, conf, p)
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "call.transferred",
        "all",
        call_id=str(call.id),
        target_type=row.target_type,
    )
    _audit(
        ctx,
        "callcenter.call.transferred",
        call_id=str(call.id),
        target_type=row.target_type,
        kind="consult",
    )
    ctx.db.commit()
    return row


def _unhold_raw(db: Session, conf: CallCenterConference, p: TelephonyProvider) -> None:
    if not conf.customer_held:
        return
    cust = next((x for x in participants(db, conf) if x.role == "customer"), None)
    if cust is None or not cust.provider_call_sid:
        return
    with _adapter(db, p) as a:
        try:
            a.update_participant(_sid(db, conf, a), cust.provider_call_sid, hold=False)
            conf.customer_held = cust.held = False
        except ProviderError:
            logger.warning("callcenter_unhold_failed", extra={"conference": conf.name})


def consult_cancel(ctx: TenantContext, call: TelephonyCall) -> None:
    conf, p, part, row = _consult(ctx, call)
    with _adapter(ctx.db, p) as a:
        if part.provider_call_sid:
            try:
                if part.status == "joined":
                    a.remove_participant(_sid(ctx.db, conf, a), part.provider_call_sid)
                else:
                    a.hangup_call(part.provider_call_sid, "ringing")
            except ProviderError as exc:
                raise AppError(
                    f"The provider refused: {exc.message}", code="callcenter_provider_refused"
                ) from None
    part.status, part.left_at, part.end_reason = "left", now(), "cancelled"
    row.status = "cancelled"
    if part.user_id is not None:
        _release(ctx.db, ctx.tenant_id, part.user_id, call.id)
    _unhold_raw(ctx.db, conf, p)
    events.publish(ctx.db, ctx.tenant_id, "call.consult.cancelled", "all", call_id=str(call.id))
    _audit(ctx, "callcenter.call.consult_cancelled", call_id=str(call.id))
    ctx.db.commit()


def _release(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, call_id: uuid.UUID) -> None:
    """A colleague who was only consulted (never took the call) goes straight back to available."""
    p = pres.get(db, tenant_id, user_id)
    if p.current_call_id == call_id:
        p.current_call_id = None
        pres._set(db, p, "available", reason=None, actor=None)


# ------------------------------------------------------------------ supervisor monitoring


MODE_PERMISSION: Final = {
    "listen": "callcenter.call.monitor",
    "whisper": "callcenter.call.whisper",
    "barge": "callcenter.call.barge",
}


def monitor(
    ctx: TenantContext, call: TelephonyCall, mode: str, channel: dict[str, str] | None
) -> CallCenterParticipant:
    ctx.require(MODE_PERMISSION[mode])
    s = pres.settings(ctx.db, ctx.tenant_id)
    if not s.monitoring_enabled:
        raise ForbiddenError(
            "Monitoring is turned off for this workspace (Setup → Call handling).",
            code="callcenter_monitoring_disabled",
        )
    conf, p = _ctx_conf(ctx, call)
    agent = _one(ctx.db, conf, "agent")
    if agent is None or agent.status != "joined" or not agent.provider_call_sid:
        raise ConflictError("The agent is not connected.", code="callcenter_agent_not_joined")
    if agent.user_id == ctx.user_id:
        raise AppError("You cannot monitor your own call.", code="invalid_monitor")
    mine = _one(ctx.db, conf, "supervisor", ctx.user_id)
    with _adapter(ctx.db, p) as a:
        try:
            if mine is None:
                if channel is None:
                    raise AppError(
                        "Set your bridge phone or softphone in the dialer to listen in.",
                        code="callcenter_no_channel",
                    )
                to, target = agent_target(channel)
                mine = _add(ctx.db, a, p, conf, call, role="supervisor", user_id=ctx.user_id, to=to, target=target, end_on_exit=False,
                            muted=mode == "listen", coach_sid=agent.provider_call_sid if mode == "whisper" else None, mode=mode)  # fmt: skip
            elif mine.monitor_mode != mode:
                if mine.status != "joined" or not mine.provider_call_sid:
                    raise ConflictError(
                        "Your line is not connected yet.", code="callcenter_supervisor_not_joined"
                    )
                a.update_participant(_sid(ctx.db, conf, a), mine.provider_call_sid, muted=mode == "listen", coaching=mode == "whisper",
                                     call_sid_to_coach=agent.provider_call_sid if mode == "whisper" else None)  # fmt: skip
                mine.monitor_mode, mine.muted = mode, mode == "listen"
        except ProviderError as exc:
            raise AppError(
                f"The provider refused: {exc.message}", code="callcenter_provider_refused"
            ) from None
    # Never covert: the agent is told who is on the line and how.
    if agent.user_id:
        events.publish(
            ctx.db,
            ctx.tenant_id,
            "call.monitoring",
            str(agent.user_id),
            call_id=str(call.id),
            mode=mode,
            supervisor=str(ctx.user_id),
        )
    events.publish(
        ctx.db,
        ctx.tenant_id,
        "supervisor.action",
        "supervisors",
        action=f"monitor_{mode}",
        call_id=str(call.id),
    )
    _audit(ctx, "callcenter.call.monitor", call_id=str(call.id), mode=mode)
    ctx.db.commit()
    return mine


def monitor_stop(ctx: TenantContext, call: TelephonyCall) -> None:
    conf, p = _ctx_conf(ctx, call)
    mine = _one(ctx.db, conf, "supervisor", ctx.user_id)
    if mine is None:
        return
    with _adapter(ctx.db, p) as a:
        try:
            if mine.provider_call_sid and mine.status == "joined":
                a.remove_participant(_sid(ctx.db, conf, a), mine.provider_call_sid)
            elif mine.provider_call_sid:
                a.hangup_call(mine.provider_call_sid, "ringing")
        except ProviderError as exc:
            raise AppError(
                f"The provider refused: {exc.message}", code="callcenter_provider_refused"
            ) from None
    mine.status, mine.left_at, mine.end_reason = "left", now(), "stopped"
    agent = _one(ctx.db, conf, "agent")
    if agent and agent.user_id:
        events.publish(
            ctx.db,
            ctx.tenant_id,
            "call.monitoring",
            str(agent.user_id),
            call_id=str(call.id),
            mode=None,
        )
    _audit(ctx, "callcenter.call.monitor_stopped", call_id=str(call.id))
    ctx.db.commit()


# ------------------------------------------------------------------ provider callbacks


def _end_local(db: Session, conf: CallCenterConference, reason: str) -> None:
    conf.status, conf.ended_at = "ended", conf.ended_at or now()
    for x in participants(db, conf):
        x.status, x.left_at, x.end_reason = "left", now(), x.end_reason or reason


def _verified_tenant(db: Session, provider_key: str, provider_id: uuid.UUID, url: str, params: dict[str, str],
                     headers: dict[str, str]) -> TelephonyProvider:  # fmt: skip
    tenant_id = db.scalar(text("SELECT kvl_telephony_provider_tenant(:p)"), {"p": provider_id})
    if tenant_id is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    set_rls_context(db, tenant_id=str(tenant_id))
    p = db.get(TelephonyProvider, provider_id)
    if p is None or p.provider_key != provider_key or p.secret_reference is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    with _adapter(db, p) as a:
        if not a.verify_webhook(url, params, headers):
            raise ForbiddenError("Invalid webhook signature.", code="invalid_signature")
    return p


def conference_event(
    db: Session,
    *,
    provider_key: str,
    provider_id: uuid.UUID,
    params: dict[str, str],
    headers: dict[str, str],
) -> None:
    """Conference callbacks (start/end/join/leave/hold) and participant call status."""
    url = f"{registry.webhook_url(provider_key, provider_id)}/conference"
    p = _verified_tenant(db, provider_key, provider_id, url, params, headers)
    tid = p.tenant_id
    ev, sid = params.get("StatusCallbackEvent", ""), params.get("CallSid", "")
    conf = None
    if params.get("FriendlyName"):
        conf = db.scalar(
            select(CallCenterConference).where(
                CallCenterConference.tenant_id == tid,
                CallCenterConference.name == params["FriendlyName"],
            )
        )
    part = db.scalar(select(CallCenterParticipant).where(CallCenterParticipant.tenant_id == tid, CallCenterParticipant.provider_call_sid == sid)
                     .order_by(CallCenterParticipant.created_at.desc()).limit(1)) if sid else None  # fmt: skip
    if conf is None and part is not None:
        conf = db.get(CallCenterConference, part.conference_id)
    if conf is None:
        db.commit()
        return
    if params.get("ConferenceSid") and not conf.conference_sid:
        conf.conference_sid = params["ConferenceSid"]
    t = now()
    if ev == "conference-start":
        conf.status = "active"
    elif ev == "conference-end":
        _end_local(db, conf, "conference_ended")
    elif ev == "participant-join" and part is not None:
        part.status, part.joined_at = "joined", t
        if conf.status == "pending":
            conf.status = "active"
        if part.role in ("agent", "consult") and part.user_id:
            events.publish(
                db, tid, "call.participant.joined", "all", call_id=str(conf.call_id), role=part.role
            )
    elif ev == "participant-leave" and part is not None:
        part.status, part.left_at = "left", t
        if part.role == "consult" and part.user_id:
            _release(db, tid, part.user_id, conf.call_id)
            _consult_ended(db, conf, "They left the consultation.")
    elif ev in ("participant-hold", "participant-unhold") and part is not None:
        part.held = ev == "participant-hold"
        if part.role == "customer":
            conf.customer_held = part.held
    elif ev in ("participant-mute", "participant-unmute") and part is not None:
        part.muted = ev == "participant-mute"
    elif (
        not ev
        and part is not None
        and params.get("CallStatus") in FAILED_CALL
        and part.status == "connecting"
    ):
        _participant_failed(db, conf, part, params.get("CallStatus", "failed"))
    events.publish(db, tid, "call.room.updated", "all", call_id=str(conf.call_id))
    db.commit()


def _consult_ended(db: Session, conf: CallCenterConference, why: str) -> None:
    row = db.scalar(select(CallCenterTransfer).where(CallCenterTransfer.tenant_id == conf.tenant_id, CallCenterTransfer.call_id == conf.call_id,
                                                     CallCenterTransfer.status == "consulting"))  # fmt: skip
    if row is not None:
        row.status, row.error = "failed", why


def _participant_failed(
    db: Session, conf: CallCenterConference, part: CallCenterParticipant, status: str
) -> None:
    """A dialled participant never answered (busy / no answer / failed)."""
    from app.services.telephony.adapters.twilio import queue_hold_twiml

    part.status, part.left_at, part.end_reason = "failed", now(), status
    call = db.get(TelephonyCall, conf.call_id)
    p = db.get(TelephonyProvider, conf.provider_id)
    if call is None or p is None:
        return
    if part.role == "agent" and not any(
        x.role == "agent" and x.status == "joined" for x in participants(db, conf, live=False)
    ):
        entry = db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == conf.tenant_id, CallCenterQueueEntry.call_id == call.id,
                                                             CallCenterQueueEntry.status == "assigned").order_by(CallCenterQueueEntry.created_at.desc()).limit(1))  # fmt: skip
        if part.user_id:
            ap = pres.get(db, conf.tenant_id, part.user_id)
            if ap.current_call_id == call.id:
                ap.current_call_id = None
                pres._set(db, ap, "busy", reason="Did not answer an accepted call", actor=None)
            events.publish(
                db,
                conf.tenant_id,
                "call.agent_unreachable",
                str(part.user_id),
                call_id=str(call.id),
            )
        if (
            entry is not None
            and call.direction == "inbound"
            and not is_terminal(call.normalized_status)
        ):
            # Back to the queue: the caller hears hold music again; this agent is skipped.
            q = db.get(CallCenterQueue, entry.queue_id)
            with _adapter(db, p) as a:
                try:
                    a.update_call_twiml(
                        call.provider_call_id or "", queue_hold_twiml(q.greeting if q else "")
                    )
                except ProviderError:
                    logger.warning("callcenter_requeue_failed", extra={"call_id": str(call.id)})
            _end_local(db, conf, "agent_unreachable")
            entry.status, entry.assigned_to, entry.assigned_at, entry.offered_to = (
                "waiting",
                None,
                None,
                None,
            )
            entry.declined_by = [*(entry.declined_by or []), str(part.user_id)]
        elif call.direction == "outbound" and not is_terminal(call.normalized_status):
            tel.system_hangup(db, call, actor_id=None, reason="agent_unreachable")
            _end_local(db, conf, "agent_unreachable")
    elif part.role == "consult":
        if part.user_id:
            _release(db, conf.tenant_id, part.user_id, conf.call_id)
        _consult_ended(db, conf, f"They did not answer ({status}).")
        _unhold_raw(db, conf, p)
        events.publish(db, conf.tenant_id, "call.consult.failed", "all", call_id=str(call.id))


def recording_event(
    db: Session,
    *,
    provider_key: str,
    provider_id: uuid.UUID,
    params: dict[str, str],
    headers: dict[str, str],
) -> None:
    url = f"{registry.webhook_url(provider_key, provider_id)}/recording"
    p = _verified_tenant(db, provider_key, provider_id, url, params, headers)
    tid = p.tenant_id
    rsid = params.get("RecordingSid", "")
    conf = db.scalar(select(CallCenterConference).where(CallCenterConference.tenant_id == tid,
                                                        CallCenterConference.conference_sid == params.get("ConferenceSid", "")))  # fmt: skip
    if not rsid or conf is None:
        db.commit()
        return
    rec = db.scalar(
        select(CallCenterRecording).where(
            CallCenterRecording.provider_id == p.id, CallCenterRecording.recording_sid == rsid
        )
    )
    if rec is None:
        rec = CallCenterRecording(
            tenant_id=tid,
            call_id=conf.call_id,
            provider_id=p.id,
            recording_sid=rsid,
            status="in_progress",
        )
        db.add(rec)
    status = params.get("RecordingStatus", "")
    if status == "completed":
        s = pres.settings(db, tid)
        rec.status = "completed"
        rec.duration_s = int(params.get("RecordingDuration") or 0) or None
        rec.media_path = f"Recordings/{rsid}"
        rec.expires_at = now() + timedelta(days=s.recording_retention_days)
    elif status in ("failed", "absent"):
        rec.status = "failed"
    db.commit()


# ------------------------------------------------------------------ recordings: access, retention


def _link_key() -> bytes:
    keys = get_settings().telephony_encryption_keys
    if not keys:
        raise AppError(
            "Recording playback needs TELEPHONY_ENCRYPTION_KEYS.",
            code="callcenter_recording_unavailable",
        )
    return hashlib.sha256(b"kvl-recording-link:" + keys[0].get_secret_value().encode()).digest()


def _sign(rec_id: uuid.UUID, user_id: uuid.UUID, exp: int, download: bool) -> str:
    msg = f"{rec_id}|{user_id}|{exp}|{int(download)}".encode()
    return (
        base64.urlsafe_b64encode(hmac.new(_link_key(), msg, hashlib.sha256).digest())
        .decode()
        .rstrip("=")
    )


def _recording(ctx: TenantContext, rec_id: uuid.UUID) -> CallCenterRecording:
    rec = ctx.db.scalar(
        select(CallCenterRecording).where(
            CallCenterRecording.tenant_id == ctx.tenant_id, CallCenterRecording.id == rec_id
        )
    )
    if rec is None or rec.status != "completed":
        raise NotFoundError("Recording not found.", code="callcenter_recording_not_found")
    return rec


def recording_link(ctx: TenantContext, rec_id: uuid.UUID, download: bool) -> dict[str, Any]:
    ctx.require(
        "callcenter.call.recording.download" if download else "callcenter.call.recording.view"
    )
    rec = _recording(ctx, rec_id)
    exp = int(time.time()) + LINK_TTL_S
    sig = _sign(rec.id, ctx.user_id, exp, download)
    path = f"/api/v1/tenants/{ctx.tenant_id}/call-center/recordings/{rec.id}/audio?exp={exp}&dl={int(download)}&sig={sig}"
    return {"url": path, "expires_at": datetime.fromtimestamp(exp, UTC)}


def recording_audio(
    ctx: TenantContext, rec_id: uuid.UUID, *, exp: int, dl: bool, sig: str
) -> bytes:
    ctx.require("callcenter.call.recording.download" if dl else "callcenter.call.recording.view")
    if exp < time.time() or not hmac.compare_digest(sig, _sign(rec_id, ctx.user_id, exp, dl)):
        raise ForbiddenError(
            "This playback link expired. Open it again from the call.",
            code="callcenter_link_expired",
        )
    rec = _recording(ctx, rec_id)
    p = ctx.db.get(TelephonyProvider, rec.provider_id)
    if p is None:
        raise NotFoundError("Recording not found.", code="callcenter_recording_not_found")
    with _adapter(ctx.db, p) as a:
        try:
            audio = a.fetch_recording(rec.recording_sid)
        except ProviderError as exc:
            raise AppError(
                f"The provider could not return the recording: {exc.message}",
                code="callcenter_recording_unavailable",
            ) from None
    _audit(
        ctx,
        "callcenter.recording.downloaded" if dl else "callcenter.recording.played",
        recording_id=str(rec.id),
        call_id=str(rec.call_id),
    )
    ctx.db.commit()
    return audio


def delete_recording(db: Session, rec: CallCenterRecording, reason: str) -> bool:
    p = db.get(TelephonyProvider, rec.provider_id)
    if p is not None:
        with _adapter(db, p) as a:
            try:
                a.delete_recording(rec.recording_sid)
            except ProviderError as exc:
                if exc.code != "not_found":
                    logger.warning(
                        "recording_delete_failed",
                        extra={"recording_id": str(rec.id), "code": exc.code},
                    )
                    return False
    rec.status, rec.deleted_at, rec.media_path = "deleted", now(), None
    record_tenant_event(db, rec.tenant_id, "callcenter.recording.deleted", actor_user_id=None, resource_type="callcenter",
                        details={"recording_id": str(rec.id), "reason": reason})  # fmt: skip
    return True


def purge_expired(db: Session, tenant_id: uuid.UUID) -> int:
    n = 0
    for rec in db.scalars(select(CallCenterRecording).where(CallCenterRecording.tenant_id == tenant_id, CallCenterRecording.status == "completed",
                                                            CallCenterRecording.expires_at < now()).limit(20)):  # fmt: skip
        n += int(delete_recording(db, rec, "retention"))
    return n


def _audit(ctx: TenantContext, event: str, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="callcenter",
        details=details,
    )
