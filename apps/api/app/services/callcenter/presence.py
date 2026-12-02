# ruff: noqa: E501
"""Agent presence (Phase 15.2), server-authoritative.

- Manual statuses: available, busy, break, training, meeting, do_not_disturb, offline.
- System statuses: on_call (an active call), wrap_up (after a call, timed).
  An agent cannot leave on_call by hand while their call is active.
- The workspace renews a lease (heartbeat). An expired lease = offline (stale), and an
  agent is only routed to when available with a live lease and no current call.
- One session at a time: a heartbeat from another session takes over and is recorded.
Every change writes presence history and a realtime event."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models_callcenter import AgentPresence, AgentPresenceHistory, CallCenterSettings
from app.services.callcenter import events

LEASE: Final = timedelta(seconds=45)
MANUAL: Final = ("available", "busy", "break", "training", "meeting", "do_not_disturb", "offline")
ROUTABLE: Final = "available"


class PresenceConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def settings(db: Session, tenant_id: uuid.UUID) -> CallCenterSettings:
    row = db.get(CallCenterSettings, tenant_id)
    if row is None:
        row = CallCenterSettings(tenant_id=tenant_id, wrap_up_s=60, auto_available_after_wrap_up=True, offer_timeout_s=20,
                                 recording_policy="off", version=1)  # fmt: skip
        db.add(row)
        db.flush()
    return row


def get(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> AgentPresence:
    p = db.scalar(
        select(AgentPresence).where(
            AgentPresence.tenant_id == tenant_id, AgentPresence.user_id == user_id
        )
    )
    if p is None:
        p = AgentPresence(
            tenant_id=tenant_id, user_id=user_id, status="offline", version=1, status_since=now()
        )
        db.add(p)
        db.flush()
    return p


def effective(p: AgentPresence, at: datetime | None = None) -> str:
    """Status as the router sees it: a stale lease is offline."""
    t = at or now()
    if p.status not in ("offline", "on_call") and (
        p.lease_expires_at is None or p.lease_expires_at < t
    ):
        return "offline"
    return p.status


def _set(
    db: Session, p: AgentPresence, to: str, *, reason: str | None, actor: uuid.UUID | None
) -> None:
    if p.status == to and (reason or None) == p.status_reason:
        return
    db.add(AgentPresenceHistory(tenant_id=p.tenant_id, user_id=p.user_id, from_status=p.status, to_status=to,
                                reason=(reason or None), actor_user_id=actor))  # fmt: skip
    p.status, p.status_reason, p.status_since = to, (reason or None), now()
    p.version += 1
    events.publish(
        db,
        p.tenant_id,
        "agent.presence.updated",
        "all",
        user_id=str(p.user_id),
        status=to,
        version=p.version,
    )
    from app.services.workflows.events import emit

    emit(
        db,
        p.tenant_id,
        "callcenter.agent_status_changed",
        record_id=p.user_id,
        payload={"user_id": str(p.user_id), "status": to},
        actor=actor,
    )


def heartbeat(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, session_id: str
) -> AgentPresence:
    p = get(db, tenant_id, user_id)
    t = now()
    if (
        p.session_id
        and p.session_id != session_id
        and p.lease_expires_at
        and p.lease_expires_at > t
    ):
        events.publish(
            db, tenant_id, "agent.presence.session_replaced", str(user_id), user_id=str(user_id)
        )
    p.session_id, p.last_seen_at, p.lease_expires_at = session_id, t, t + LEASE
    return p


def set_manual(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, to: str, *, reason: str | None, session_id: str,
               expected_version: int | None = None, actor: uuid.UUID | None = None) -> AgentPresence:  # fmt: skip
    if to not in MANUAL:
        raise AppError("That status cannot be chosen by hand.", code="presence_invalid")
    p = heartbeat(db, tenant_id, user_id, session_id)
    if expected_version is not None and expected_version != p.version:
        raise PresenceConflictError("Your status changed elsewhere. Refresh and try again.", code="presence_conflict",
                                    details={"version": p.version})  # fmt: skip
    if p.status == "on_call" and p.current_call_id is not None:
        raise PresenceConflictError(
            "You are on a call. Your status changes when the call ends.", code="presence_on_call"
        )
    if to == "offline":
        p.lease_expires_at = None
    p.wrap_up_until = None
    _set(db, p, to, reason=reason, actor=actor or user_id)
    return p


def override(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, to: str, *, reason: str, actor: uuid.UUID
) -> AgentPresence:
    if not reason.strip():
        raise AppError(
            "Give a reason for changing someone else's status.", code="presence_reason_required"
        )
    if to not in MANUAL:
        raise AppError("That status cannot be chosen by hand.", code="presence_invalid")
    p = get(db, tenant_id, user_id)
    if p.status == "on_call" and p.current_call_id is not None:
        raise PresenceConflictError("The agent is on a call.", code="presence_on_call")
    p.wrap_up_until = None
    _set(db, p, to, reason=f"Supervisor: {reason.strip()[:180]}", actor=actor)
    events.publish(
        db,
        tenant_id,
        "supervisor.action",
        "supervisors",
        action="presence_override",
        user_id=str(user_id),
        to=to,
    )
    return p


def start_call(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, call_id: uuid.UUID) -> None:
    p = get(db, tenant_id, user_id)
    p.current_call_id = call_id
    _set(db, p, "on_call", reason=None, actor=None)


def end_call(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, call_id: uuid.UUID) -> None:
    """Called when the provider confirms the call ended: wrap-up starts."""
    p = get(db, tenant_id, user_id)
    if p.current_call_id != call_id:
        return
    s = settings(db, tenant_id)
    p.current_call_id, p.last_call_ended_at = None, now()
    p.wrap_up_until = now() + timedelta(seconds=s.wrap_up_s)
    _set(db, p, "wrap_up", reason=None, actor=None)
    events.publish(db, tenant_id, "call.wrapup.required", str(user_id), call_id=str(call_id))


def finish_wrap_up(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
    p = get(db, tenant_id, user_id)
    if p.status == "wrap_up":
        p.wrap_up_until = None
        _set(db, p, "available", reason=None, actor=None)


def reconcile(db: Session, tenant_id: uuid.UUID) -> int:
    """Worker: end timed wrap-ups and mark stale leases offline. Returns changes."""
    t = now()
    s = settings(db, tenant_id)
    n = 0
    for p in db.scalars(
        select(AgentPresence).where(
            AgentPresence.tenant_id == tenant_id, AgentPresence.status != "offline"
        )
    ):
        if (
            p.status == "wrap_up"
            and p.wrap_up_until
            and p.wrap_up_until <= t
            and s.auto_available_after_wrap_up
        ):
            p.wrap_up_until = None
            _set(
                db,
                p,
                "available" if effective(p, t) != "offline" else "offline",
                reason=None,
                actor=None,
            )
            n += 1
        elif p.status not in ("on_call",) and (
            p.lease_expires_at is None or p.lease_expires_at < t
        ):
            _set(db, p, "offline", reason="Connection lost (no heartbeat)", actor=None)
            events.publish(
                db, tenant_id, "agent.presence.stale", "supervisors", user_id=str(p.user_id)
            )
            n += 1
    return n
