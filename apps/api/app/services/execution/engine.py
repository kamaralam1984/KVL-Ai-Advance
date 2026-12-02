# ruff: noqa: E501
"""Phase 14 dispatch worker (14.2 / 14.4 / 14.5 / 14.6), ADR-1401.

Runs inside `python -m app.cli kb-worker` (the shared worker loop). Each tick, for every
live run (found across tenants through `kvl_dialer_live_runs()`; all work then happens
inside that tenant's RLS context, under a per-tenant advisory lock so two workers never
overshoot a workspace's limits):

1. **Sync** active attempts from the provider-confirmed Phase 6 call row and the Phase 8
   voice session; finalize outcomes, persist the retry decision, enforce runtime safety
   (an answered call whose AI never connected, or whose AI already ended, is hung up).
2. **Recover** expired job leases (a crashed worker) without ever placing a second call.
3. **Reconcile** attempts with no provider confirmation (ask the provider; never re-send).
4. **Advance** the run state (pausing→paused, draining→completed, stopping→cancelled).
5. **Dispatch** at most one job per run per tick when every guardrail allows it, after
   revalidating the contact live (consent, DNC, phone, window, attempts, cooldown).
"""

from __future__ import annotations

import dataclasses
import logging
import os
import socket
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models_campaigns import Campaign, CampaignActivity, CampaignVersion
from app.db.models_crm import Lead
from app.db.models_dialer import CallDisposition
from app.db.models_execution import CallAttempt, ExecutionEvent, ExecutionJob, ExecutionRun
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.db.models_voice import VoiceSession
from app.db.session import set_rls_context
from app.services.agents import service as agent_svc
from app.services.campaigns.schema import Policy, parse
from app.services.execution import limits as lim
from app.services.execution import policy as pol
from app.services.telephony import circuit
from app.services.telephony import service as tel
from app.services.tenant_audit import record_tenant_event
from app.services.voice import runtime as rt
from app.services.voice import sessions as vs

logger = logging.getLogger("kvl.dialer")
WORKER_ID: Final = f"{socket.gethostname()[:40]}:{os.getpid()}"
ACTIVE_CALL: Final = (
    "created",
    "queued",
    "initiating",
    "ringing",
    "answered",
    "in_progress",
    "unknown",
)
RUNTIME_CONNECT_GRACE: Final = timedelta(seconds=30)  # answered, AI not connected → hang up
RUNTIME_ENDED_GRACE: Final = timedelta(seconds=20)  # AI ended, call still up → hang up
SESSION_CLOSE_GRACE: Final = timedelta(seconds=60)  # call ended, session record still closing
UNKNOWN_GIVE_UP: Final = timedelta(minutes=30)  # unknown this long → job failed (review)
DUPLICATE_DEFER: Final = timedelta(minutes=2)


def now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ shared helpers


def log(db: Session, run: ExecutionRun, event_type: str, *, level: str = "info", actor: uuid.UUID | None = None,
        job: ExecutionJob | None = None, attempt: CallAttempt | None = None, **meta: Any) -> None:  # fmt: skip
    db.add(ExecutionEvent(tenant_id=run.tenant_id, run_id=run.id, campaign_id=run.campaign_id, event_type=event_type, level=level,
                          actor_id=actor, job_id=job.id if job else (attempt.job_id if attempt else None),
                          attempt_id=attempt.id if attempt else None, safe_metadata=meta,
                          correlation_id=attempt.correlation_id if attempt else None))  # fmt: skip


def set_run_status(
    db: Session,
    run: ExecutionRun,
    to: str,
    *,
    actor: uuid.UUID | None = None,
    reason: str | None = None,
) -> None:
    frm = run.status
    if frm == to:
        return
    run.status = to
    t = now()
    if to == "running":
        run.started_at = run.started_at or t
        run.paused_at, run.pause_reason = None, None
    if to in ("paused", "needs_attention"):
        run.paused_at = t
        run.pause_reason = (reason or run.pause_reason or "")[:300] or None
    if to in pol.RUN_TERMINAL:
        run.ended_at = t
        run.end_reason = (reason or "")[:300] or None
        run.waiting_reason = run.waiting_detail = None
    log(db, run, "run.status", actor=actor, level="warning" if to in ("needs_attention", "failed") else "info",
        from_status=frm, to_status=to, reason=reason)  # fmt: skip
    _sync_campaign(db, run, actor)
    if to in pol.RUN_TERMINAL:
        record_tenant_event(db, run.tenant_id, "execution.finished", actor_user_id=actor, resource_type="campaign",
                            resource_id=run.campaign_id, details={"run_id": str(run.id), "status": to, "reason": reason})  # fmt: skip


CAMPAIGN_FOR_RUN: Final = {"starting": "active", "running": "active", "draining": "active", "pausing": "active",
                           "stopping": "active", "paused": "paused", "needs_attention": "paused",
                           "completed": "completed", "cancelled": "cancelled", "failed": "paused"}  # fmt: skip


def _sync_campaign(db: Session, run: ExecutionRun, actor: uuid.UUID | None) -> None:
    """The Phase 13 campaign status follows its execution run (single owner of active/
    paused/completed/cancelled while a run exists)."""
    c = db.get(Campaign, run.campaign_id)
    want = CAMPAIGN_FOR_RUN.get(run.status)
    if c is None or want is None or c.status == want:
        return
    db.add(CampaignActivity(tenant_id=run.tenant_id, campaign_id=c.id, actor_id=actor, action=f"execution_{run.status}",
                            from_status=c.status, to_status=want, safe_metadata={"run_id": str(run.id)}))  # fmt: skip
    from app.services.campaigns.service import _emit_status

    _emit_status(db, c, c.status, want, actor)
    c.status = want


def set_waiting(
    db: Session, run: ExecutionRun, code: str | None, detail: str | None = None
) -> None:
    if run.waiting_reason == code and run.waiting_detail == detail:
        return
    run.waiting_reason, run.waiting_detail = code, (detail or None)
    if code:
        level = (
            "warning"
            if code.endswith("LIMIT")
            or code
            in ("PROVIDER_UNAVAILABLE", "RUNTIME_UNAVAILABLE", "EMERGENCY_STOP", "GLOBAL_LIMIT")
            else "info"
        )
        log(
            db,
            run,
            "dispatch.waiting",
            level=level,
            code=code,
            detail=detail or pol.REASONS.get(code),
        )


def _occupying(t: datetime) -> Any:
    """Attempts that occupy a call slot: active ones, plus `unknown` ones (the provider
    may have placed the call) until they are given up on."""
    return or_(CallAttempt.status.in_(pol.ATTEMPT_ACTIVE),
               (CallAttempt.status == "unknown") & (CallAttempt.created_at > t - UNKNOWN_GIVE_UP))  # fmt: skip


def active_counts(db: Session, tenant_id: uuid.UUID, run: ExecutionRun) -> dict[str, int]:
    t = now()
    base = (
        select(func.count())
        .select_from(CallAttempt)
        .where(CallAttempt.tenant_id == tenant_id, _occupying(t))
    )
    return {
        "run": int(db.scalar(base.where(CallAttempt.run_id == run.id)) or 0),
        "tenant": int(db.scalar(base) or 0),
        "provider": int(db.scalar(base.where(CallAttempt.provider_id == run.provider_id)) or 0),
        "global": int(db.execute(text("SELECT kvl_dialer_active_attempts()")).scalar() or 0),
        "last_minute": int(db.scalar(select(func.count()).select_from(CallAttempt).where(
            CallAttempt.tenant_id == tenant_id, CallAttempt.created_at > t - timedelta(seconds=60))) or 0),
    }  # fmt: skip


def runtime_for(
    pinned: agent_svc.ResolvedAgent, first_name: str | None
) -> tuple[rt.RuntimeConfig, Any]:
    """Phase 8 runtime + policy from the pinned (approved) agent version and its pinned
    voice profile version. Only the contact's first name is passed as call context."""
    v = pinned.voice
    if v is None:
        raise AppError(
            "The approved agent version has no voice profile bound.", code="agent_unavailable"
        )
    c = v.config
    handoff = pinned.config.handoff
    runtime = rt.RuntimeConfig(
        voice_id=c.voice_id, language=pinned.config.language.primary, instructions=pinned.instructions,
        kb_collection_ids=pinned.kb_collection_ids, handoff_message=handoff.message if handoff.on_request_for_human else "",
        caller_first_name=(first_name or None), tts_model=c.model, voice_stability=c.settings.stability,
        voice_similarity=c.settings.similarity_boost, voice_style=c.settings.style, voice_speed=c.settings.speed,
        output_gain_db=c.gain_db, voice_profile_id=str(v.profile_id), voice_profile_version_id=str(v.version_id),
        tts_provider=c.provider,
    ).validate()  # fmt: skip
    return runtime, dataclasses.replace(pinned.policy).validate()


# ------------------------------------------------------------------ sync (14.5 / 14.6)


def _finalize_job(
    db: Session, run: ExecutionRun, job: ExecutionJob, attempt: CallAttempt, ap: Any
) -> None:
    if job.status in pol.JOB_FINAL:
        return  # late provider events never reopen a cancelled/expired/excluded job
    decision = pol.decide_retry(attempt.outcome, job.attempt_count, ap, attempt.ended_at or now())
    attempt.retry_decision = decision
    job.last_outcome, job.lease_expires_at, job.reserved_worker_id = attempt.outcome, None, None
    emergency = "emergency stop" in (run.pause_reason or "").lower()
    if run.status in ("stopping", "draining") and decision["retry"]:
        job.status = "cancelled" if run.status == "stopping" else "expired"
    elif decision["retry"] and run.status not in pol.RUN_TERMINAL:
        job.status = "retry_pending"
        job.next_eligible_at = datetime.fromisoformat(decision["next_eligible_at"])
    elif attempt.outcome == "terminated":
        # Hung up by a normal pause: the contact may be called again after a deliberate
        # resume (revalidated, within max attempts). Cancel / emergency stop: not again.
        again = (
            run.status in ("pausing", "paused")
            and not emergency
            and job.attempt_count < ap.max_attempts
        )
        job.status = "retry_pending" if again else "cancelled"
        job.next_eligible_at = now() if again else job.next_eligible_at
        decision = {
            **decision,
            "reason": "Ended by a pause (hang up); eligible again after resume."
            if again
            else "Ended by an operator.",
        }
        attempt.retry_decision = decision
    else:
        job.status = "failed" if attempt.status in ("failed", "unknown") else "completed"
    log(
        db,
        run,
        "retry.decision",
        attempt=attempt,
        retry=decision["retry"],
        reason=decision["reason"],
    )


def sync_attempts(db: Session, run: ExecutionRun, ap: Any) -> int:
    changed = 0
    rows = list(db.scalars(select(CallAttempt).where(CallAttempt.tenant_id == run.tenant_id, CallAttempt.run_id == run.id,
                                                     CallAttempt.status.in_((*pol.ATTEMPT_ACTIVE, "unknown")))))  # fmt: skip
    t = now()
    for a in rows:
        job = db.get(ExecutionJob, a.job_id)
        if job is None:
            continue
        if a.telephony_call_id is None:
            changed += _recover_unsent(db, run, job, a, t)
            continue
        call = db.get(TelephonyCall, a.telephony_call_id)
        if call is None:
            continue
        session = db.get(VoiceSession, a.voice_session_id) if a.voice_session_id else None
        # Runtime safety: never leave an answered call without the AI, or after it ended.
        if call.normalized_status in ("answered", "in_progress") and call.answered_at:
            reason = None
            if session is None or session.started_at is None:
                if t - call.answered_at > RUNTIME_CONNECT_GRACE:
                    reason = "runtime_not_connected"
            elif session.ended_at is not None and t - session.ended_at > RUNTIME_ENDED_GRACE:
                reason = "runtime_ended"
            if reason and a.status != "terminating":
                res = tel.system_hangup(db, call, actor_id=None, reason=reason)
                a.status, a.safe_error_code = "terminating", reason
                log(
                    db,
                    run,
                    "runtime.safety_hangup",
                    level="warning",
                    attempt=a,
                    reason=reason,
                    result=res,
                )
                changed += 1
        # Reconcile: no provider confirmation for a while, or an ambiguous initiation.
        stale = t - (call.updated_at or call.created_at) > timedelta(
            seconds=get_settings().dialer_reconcile_after_s
        )
        pending = call.normalized_status in ("created", "queued", "initiating", "ringing")
        if (call.normalized_status == "unknown" or (stale and pending)) and t - (
            a.updated_at or a.created_at
        ) > timedelta(seconds=30):
            res = tel.system_reconcile(db, call)
            log(
                db,
                run,
                "attempt.reconciled",
                attempt=a,
                result=res,
                call_status=call.normalized_status,
            )
            a.updated_at = t
        disp = db.scalar(
            select(CallDisposition.code).where(
                CallDisposition.tenant_id == run.tenant_id, CallDisposition.call_id == call.id
            )
        )
        m = pol.map_call(call.normalized_status, call.provider_error_code, session, disp)
        if a.provider_call_id is None and call.provider_call_id:
            a.provider_call_id = call.provider_call_id
        if call.answered_at and not a.answered_at:
            a.answered_at = call.answered_at
        final = m.status in pol.ATTEMPT_FINAL
        if (
            final
            and call.normalized_status == "completed"
            and session is not None
            and session.started_at
            and session.ended_at is None
            and call.ended_at
            and t - call.ended_at < SESSION_CLOSE_GRACE
        ):
            continue  # the runtime is still writing its session outcome
        if m.status == "unknown":
            if a.status != "unknown":
                a.status, a.outcome, a.safe_error_code = (
                    "unknown",
                    "unknown",
                    call.provider_error_code or "status_unknown",
                )
                a.safe_error_message = "The provider did not confirm this call. It is being reconciled; it will not be re-sent."
                job.status = pol.JOB_FOR_ATTEMPT["unknown"]
                log(db, run, "attempt.unknown", level="warning", attempt=a)
                changed += 1
            elif t - a.created_at > UNKNOWN_GIVE_UP and job.status not in pol.JOB_FINAL:
                a.retry_decision = {
                    "retry": False,
                    "reason": "Provider state stayed unknown; needs review (never re-sent automatically).",
                }
                job.status, job.last_outcome = "failed", "unknown"
                log(db, run, "attempt.unknown_unresolved", level="error", attempt=a)
                changed += 1
            continue
        if final:
            if a.status == "terminating" and a.safe_error_code in ("operator_terminated",):
                m = pol.Mapped(
                    "cancelled" if not call.answered_at else "completed",
                    "terminated",
                    None,
                    "operator_terminated",
                )
            elif (
                a.status == "terminating"
                and a.safe_error_code in ("runtime_not_connected", "runtime_ended")
                and m.outcome in ("answered", None)
            ):
                m = pol.Mapped("failed", "technical_failure", "failed", a.safe_error_code)
            a.status, a.outcome, a.disposition = m.status, m.outcome, m.disposition
            a.safe_error_code = m.error_code or a.safe_error_code
            a.safe_error_message = call.safe_error_message if m.status == "failed" else None
            a.ended_at = call.ended_at or t
            a.duration_ms = (
                call.duration_seconds * 1000 if call.duration_seconds is not None else None
            )  # provider-reported only
            log(db, run, "attempt.finished", attempt=a, status=a.status, outcome=a.outcome, call_status=call.normalized_status,
                runtime_end=session.termination_reason if session else None)  # fmt: skip
            _finalize_job(db, run, job, a, ap)
            changed += 1
        elif a.status != m.status and a.status != "terminating":
            log(db, run, "attempt.status", attempt=a, from_status=a.status, to_status=m.status)
            a.status = m.status
            if job.status not in pol.JOB_FINAL:
                job.status = pol.JOB_FOR_ATTEMPT.get(m.status, job.status)
            changed += 1
    return changed


def _recover_unsent(
    db: Session, run: ExecutionRun, job: ExecutionJob, a: CallAttempt, t: datetime
) -> int:
    """An attempt without a call row: still dispatching (lease valid) or the worker died.
    The call row is looked up by its idempotency key — never placed a second time."""
    if job.lease_expires_at and job.lease_expires_at > t:
        return 0
    call = db.scalar(select(TelephonyCall).where(TelephonyCall.tenant_id == run.tenant_id,
                                                 TelephonyCall.idempotency_key == f"dialer:{a.id}"))  # fmt: skip
    if call is not None:
        a.telephony_call_id, a.provider_call_id, a.status = (
            call.id,
            call.provider_call_id,
            "provider_pending",
        )
        a.voice_session_id = db.scalar(
            select(VoiceSession.id).where(
                VoiceSession.tenant_id == run.tenant_id, VoiceSession.call_id == call.id
            )
        )
        job.attempt_count = max(job.attempt_count, a.attempt_number)
        job.last_attempt_at = job.last_attempt_at or a.created_at
        job.status, job.lease_expires_at, job.reserved_worker_id = "provider_pending", None, None
        log(db, run, "lease.recovered", level="warning", attempt=a, result="linked_existing_call")
    else:
        a.status, a.outcome, a.safe_error_code = "cancelled", "cancelled", "dispatch_interrupted"
        a.safe_error_message = "The worker stopped before the call was sent; nothing was placed."
        a.ended_at = t
        a.retry_decision = {
            "retry": False,
            "reason": "Not placed; the contact returns to the queue (not counted as an attempt).",
        }
        if job.status not in pol.JOB_FINAL:
            job.status, job.lease_expires_at, job.reserved_worker_id = "queued", None, None
        log(db, run, "lease.recovered", level="warning", attempt=a, result="not_placed_requeued")
    return 1


def recover_leases(db: Session, run: ExecutionRun) -> int:
    """Jobs reserved by a worker that died before creating an attempt go back to the queue."""
    t = now()
    stale = list(db.scalars(select(ExecutionJob).where(
        ExecutionJob.tenant_id == run.tenant_id, ExecutionJob.run_id == run.id, ExecutionJob.status == "reserved",
        ExecutionJob.lease_expires_at < t)))  # fmt: skip
    for j in stale:
        j.status, j.lease_expires_at, j.reserved_worker_id = "queued", None, None
        log(db, run, "lease.recovered", level="warning", job=j, result="requeued")
    return len(stale)


# ------------------------------------------------------------------ run state (14.7)


def _close_open_jobs(db: Session, run: ExecutionRun, to: str, reason: str) -> int:
    res = db.execute(update(ExecutionJob).where(
        ExecutionJob.tenant_id == run.tenant_id, ExecutionJob.run_id == run.id,
        ExecutionJob.status.in_((*pol.JOB_OPEN, "reserved")),
    ).values(status=to, waiting_reason=None, exclusion_reason=reason, lease_expires_at=None, reserved_worker_id=None,
             updated_at=now()))  # fmt: skip
    n = int(getattr(res, "rowcount", 0) or 0)
    if n:
        log(db, run, f"jobs.{to}", count=n, reason=reason)
    return n


def _open_or_active(db: Session, run: ExecutionRun) -> tuple[int, int]:
    q = (
        select(func.count())
        .select_from(ExecutionJob)
        .where(ExecutionJob.tenant_id == run.tenant_id, ExecutionJob.run_id == run.id)
    )
    open_n = int(db.scalar(q.where(ExecutionJob.status.in_(pol.JOB_OPEN))) or 0)
    active_n = int(
        db.scalar(
            select(func.count())
            .select_from(CallAttempt)
            .where(
                CallAttempt.tenant_id == run.tenant_id,
                CallAttempt.run_id == run.id,
                CallAttempt.status.in_(pol.ATTEMPT_ACTIVE),
            )
        )
        or 0
    )
    active_n += int(db.scalar(q.where(ExecutionJob.status.in_(("reserved", "dispatching")))) or 0)
    return open_n, active_n  # fmt: skip


def _campaign_problem(db: Session, run: ExecutionRun) -> str | None:
    c = db.get(Campaign, run.campaign_id)
    if c is None or c.archived_at is not None:
        return "The campaign no longer exists."
    if c.approved_version_id != run.campaign_version_id:
        return "The campaign's approval changed or was withdrawn after this run started."
    v = db.get(CampaignVersion, run.campaign_version_id)
    if v is None or v.config_hash != run.config_hash:
        return "The approved campaign version no longer matches this run."
    return None


# ------------------------------------------------------------------ dispatch (14.3 / 14.4)


def _defer(
    db: Session, run: ExecutionRun, job: ExecutionJob, code: str, until: datetime | None
) -> None:
    job.status, job.waiting_reason = "queued" if job.attempt_count == 0 else "retry_pending", code
    job.next_eligible_at = until
    job.lease_expires_at = job.reserved_worker_id = None


def _exclude(
    db: Session, run: ExecutionRun, job: ExecutionJob, code: str, status: str = "excluded"
) -> None:
    job.status, job.exclusion_reason, job.waiting_reason = status, code, None
    job.lease_expires_at = job.reserved_worker_id = None
    log(db, run, "job.excluded", job=job, code=code, detail=pol.REASONS.get(code))


def _claim(db: Session, run: ExecutionRun) -> ExecutionJob | None:
    t = now()
    job = db.scalar(select(ExecutionJob).where(
        ExecutionJob.tenant_id == run.tenant_id, ExecutionJob.run_id == run.id, ExecutionJob.status.in_(pol.JOB_OPEN),
        or_(ExecutionJob.next_eligible_at.is_(None), ExecutionJob.next_eligible_at <= t),
    ).order_by(ExecutionJob.priority, ExecutionJob.next_eligible_at.nulls_first(), ExecutionJob.position)
     .limit(1).with_for_update(skip_locked=True))  # fmt: skip
    if job is None:
        return None
    job.status, job.reserved_worker_id = "reserved", WORKER_ID
    job.lease_expires_at = t + timedelta(seconds=get_settings().dialer_lease_s)
    db.commit()  # the lease is durable before anything else happens
    return job


def revalidate(
    db: Session,
    run: ExecutionRun,
    job: ExecutionJob,
    cfg: Any,
    wpol: Policy,
    sandbox: list[str],
    t: datetime,
) -> tuple[str | None, datetime | None, dict[str, Any]]:
    """Last-moment checks (spec §7). Returns (code, defer_until, snapshot)."""
    sch, ap = cfg.schedule, cfg.attempt_policy
    lead = db.get(Lead, job.lead_id) if job.lead_id else None
    snap: dict[str, Any] = {
        "checked_at": t.isoformat(),
        "timezone": job.timezone,
        "mode": run.execution_mode,
    }
    problem = pol.lead_problem(lead, job.phone_e164)
    if problem:
        return problem, None, snap
    snap.update(consent="granted", dnc=False, eligibility="eligible")
    if run.execution_mode == "sandbox" and job.phone_e164 not in sandbox:
        return "POLICY_BLOCK", None, snap
    if job.attempt_count >= ap.max_attempts:
        return "MAX_ATTEMPTS_REACHED", None, snap
    if job.last_attempt_at and job.last_attempt_at + timedelta(hours=ap.min_interval_hours) > t:
        return "COOLDOWN_ACTIVE", job.last_attempt_at + timedelta(hours=ap.min_interval_hours), snap
    w = pol.window_state(t, sch, wpol, job.timezone)
    if not w.open:
        if w.reason in ("UNKNOWN_TIMEZONE", "SCHEDULE_ENDED") or w.next_open is None:
            return w.reason or "SCHEDULE_ENDED", None, snap
        return "OUTSIDE_CONTACT_WINDOW", w.next_open, snap
    snap["window_local_date"] = w.local_date.isoformat() if w.local_date else None
    day0 = pol.local_day_start(t, sch, job.timezone)
    today = int(db.scalar(select(func.count()).select_from(CallAttempt).where(
        CallAttempt.tenant_id == run.tenant_id, CallAttempt.job_id == job.id, CallAttempt.telephony_call_id.is_not(None),
        CallAttempt.created_at >= day0)) or 0)  # fmt: skip
    if today >= ap.attempts_per_day and day0 is not None:
        return "DAILY_LIMIT", day0 + timedelta(days=1), snap
    busy = db.scalar(select(func.count()).select_from(TelephonyCall).where(
        TelephonyCall.tenant_id == run.tenant_id, TelephonyCall.destination == job.phone_e164,
        TelephonyCall.normalized_status.in_(ACTIVE_CALL), TelephonyCall.created_at > t - timedelta(hours=2)))  # fmt: skip
    if busy:
        return "DUPLICATE_ACTIVE_ATTEMPT", t + DUPLICATE_DEFER, snap
    snap["checks"] = [
        "consent",
        "dnc",
        "phone",
        "attempts",
        "cooldown",
        "window",
        "daily_limit",
        "duplicate",
    ]
    return None, None, snap


def dispatch_one(
    db: Session,
    run: ExecutionRun,
    cfg: Any,
    wpol: Policy,
    limits: dict[str, Any],
    pinned: agent_svc.ResolvedAgent,
) -> str | None:
    job = _claim(db, run)
    if job is None:
        return None
    set_rls_context(db, tenant_id=str(run.tenant_id))
    t = now()
    code, until, snap = revalidate(db, run, job, cfg, wpol, limits["sandbox_destinations"], t)
    if code:
        if code in pol.DEFERRING and until is not None:
            _defer(db, run, job, code, until)
        elif code == "MAX_ATTEMPTS_REACHED":
            _exclude(db, run, job, code, status="completed")
        elif code == "SCHEDULE_ENDED":
            _exclude(db, run, job, code, status="expired")
        else:
            _exclude(db, run, job, code)
        db.commit()
        return "checked"
    provider = db.get(TelephonyProvider, run.provider_id)
    number = db.get(TelephonyNumber, run.from_number_id)
    if provider is None or number is None:
        _defer(db, run, job, "PROVIDER_UNAVAILABLE", t + timedelta(minutes=1))
        set_run_status(
            db, run, "needs_attention", reason="The provider or caller number was removed."
        )
        db.commit()
        return "checked"
    try:
        runtime, session_policy = runtime_for(pinned, job.first_name)
    except (AppError, ValueError) as exc:
        _defer(db, run, job, "AGENT_UNAVAILABLE", t + timedelta(minutes=1))
        set_run_status(db, run, "needs_attention", reason=f"Agent: {exc}")
        db.commit()
        return "checked"
    n = job.attempt_count + 1
    a = CallAttempt(tenant_id=run.tenant_id, run_id=run.id, campaign_id=run.campaign_id, job_id=job.id, lead_id=job.lead_id,
                    attempt_number=n, provider_id=run.provider_id, agent_version_id=run.agent_version_id, status="dispatching",
                    eligibility_snapshot=snap, correlation_id=uuid.uuid4().hex, idempotency_key=f"{job.id}:{n}", started_at=t)  # fmt: skip
    db.add(a)
    job.status, job.waiting_reason = "dispatching", None
    db.flush()
    log(db, run, "attempt.created", attempt=a, attempt_number=n)
    db.commit()  # persisted BEFORE the provider is contacted

    issued: dict[str, uuid.UUID] = {}

    def twiml(call: TelephonyCall) -> str:
        session, raw = vs.issue_session(
            db, tenant_id=run.tenant_id, call=call, created_by=run.started_by,
            environment="sandbox" if run.execution_mode == "sandbox" else "campaign",
            policy=session_policy, runtime=runtime.as_dict(), agent_id=run.agent_id, agent_version_id=run.agent_version_id,
            voice_profile_version_id=uuid.UUID(runtime.voice_profile_version_id) if runtime.voice_profile_version_id else None,
        )  # fmt: skip
        issued["session"] = session.id
        db.commit()  # the session must exist before the provider can connect
        return vs.stream_twiml(session, raw)

    try:
        call, _ = tel.place_system_call(
            db, tenant_id=run.tenant_id, provider=provider, number=number, destination=job.phone_e164 or "",
            lead_id=job.lead_id, actor_id=run.started_by, idempotency_key=f"dialer:{a.id}",
            source_reference=f"campaign:{run.campaign_id}", twiml_factory=twiml,
        )  # fmt: skip
    except tel.CallBlockedError as exc:
        set_rls_context(db, tenant_id=str(run.tenant_id))
        a.status, a.outcome, a.safe_error_code, a.safe_error_message = (
            "cancelled",
            "cancelled",
            exc.code,
            exc.message[:300],
        )
        a.ended_at = now()
        a.retry_decision = {
            "retry": False,
            "reason": "Not placed (provider/number check); the contact stays queued.",
        }
        _defer(db, run, job, "PROVIDER_UNAVAILABLE", now() + timedelta(minutes=1))
        log(db, run, "attempt.blocked", level="warning", attempt=a, code=exc.code)
        if exc.code in ("provider_not_active", "capability_unsupported", "caller_not_authorized"):
            set_run_status(db, run, "needs_attention", reason=exc.message)
        db.commit()
        return "checked"
    set_rls_context(db, tenant_id=str(run.tenant_id))
    a.telephony_call_id, a.provider_call_id = call.id, call.provider_call_id
    a.voice_session_id = issued.get("session") or db.scalar(
        select(VoiceSession.id).where(
            VoiceSession.tenant_id == run.tenant_id, VoiceSession.call_id == call.id
        )
    )
    m = pol.map_call(call.normalized_status, call.provider_error_code, None, None)
    a.status = (
        m.status if m.status not in pol.ATTEMPT_FINAL else "provider_pending"
    )  # finals are applied by sync
    if a.status == "unknown":
        a.outcome, a.safe_error_code = "unknown", call.provider_error_code or "status_unknown"
        a.safe_error_message = "The provider did not confirm this call. It is being reconciled; it will not be re-sent."
    job.attempt_count, job.last_attempt_at = n, t
    job.status = pol.JOB_FOR_ATTEMPT.get(a.status, "provider_pending")
    job.lease_expires_at = job.reserved_worker_id = None
    log(
        db,
        run,
        "attempt.dispatched",
        attempt=a,
        call_status=call.normalized_status,
        provider_call=bool(call.provider_call_id),
    )
    set_waiting(db, run, None)
    db.commit()
    return "dispatched"


# ------------------------------------------------------------------ tick


_LOCK_SQL: Final = "SELECT pg_try_advisory_lock(hashtextextended(:k, 0))"
_UNLOCK_SQL: Final = "SELECT pg_advisory_unlock(hashtextextended(:k, 0))"


def tick(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> str | None:
    """One run, under a per-tenant advisory lock held on a DEDICATED connection: the
    Session returns its connection to the pool at every commit, so a session-level lock
    taken through it could be released on a different connection (and leak)."""
    bind = db.get_bind()
    if not isinstance(bind, Engine):  # pragma: no cover - sessions are engine-bound
        raise TypeError("the dialer needs an engine-bound session")
    key = {"k": f"kvl_dialer:{tenant_id}"}
    with bind.connect() as lock_conn:
        if not lock_conn.execute(text(_LOCK_SQL), key).scalar():
            lock_conn.rollback()
            return None
        lock_conn.commit()
        try:
            set_rls_context(db, tenant_id=str(tenant_id))
            return _tick(db, tenant_id, run_id)
        finally:
            db.rollback()
            lock_conn.execute(text(_UNLOCK_SQL), key)
            lock_conn.commit()


def _tick(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> str | None:
    run = db.get(ExecutionRun, run_id)
    if run is None or run.status in pol.RUN_TERMINAL:
        return None
    t = now()
    run.last_tick_at = t
    v = db.get(CampaignVersion, run.campaign_version_id)
    if v is None:
        set_run_status(db, run, "failed", reason="The approved campaign version is missing.")
        db.commit()
        return "state"
    cfg = parse(v.snapshot["configuration"])
    wpol = Policy.model_validate(v.snapshot.get("policy") or {})
    sync_attempts(db, run, cfg.attempt_policy)
    recover_leases(db, run)
    db.commit()

    open_n, active_n = _open_or_active(db, run)
    if run.status == "pausing":
        if active_n == 0:
            set_run_status(db, run, "paused", reason=run.pause_reason)
        db.commit()
        return None
    if run.status == "stopping":
        _close_open_jobs(db, run, "cancelled", "CAMPAIGN_CANCELLED")
        if active_n == 0:
            set_run_status(
                db, run, "cancelled", reason=run.end_reason or "Cancelled by an operator."
            )
        db.commit()
        return None
    if run.status == "draining":
        _close_open_jobs(db, run, "expired", "DRAINED")
        if active_n == 0:
            set_run_status(db, run, "completed", reason="Drained: queued contacts were not called.")
        db.commit()
        return None
    if run.status in ("paused", "needs_attention"):
        db.commit()
        return None
    if run.status == "starting":
        set_run_status(db, run, "running")
    if t >= run.deadline_at:
        log(db, run, "run.deadline", level="warning", deadline=run.deadline_at.isoformat())
        _close_open_jobs(db, run, "expired", "SCHEDULE_ENDED")
        set_run_status(db, run, "draining", reason="The maximum execution duration was reached.")
        db.commit()
        return "state"
    if open_n == 0 and active_n == 0:
        set_run_status(db, run, "completed", reason="Every contact was handled.")
        db.commit()
        return "state"
    problem = _campaign_problem(db, run)
    if problem:
        set_run_status(db, run, "needs_attention", reason=problem)
        db.commit()
        return "state"
    limits = lim.effective(db, tenant_id)
    block = lim.platform_block()
    if block or limits["emergency_stop"]:
        set_waiting(db, run, "EMERGENCY_STOP", block or limits.get("emergency_reason"))
        db.commit()
        return None
    try:
        rt.require_ready(run.execution_config.get("tts_provider") or "elevenlabs")
    except rt.EngineUnavailableError as exc:
        set_waiting(db, run, "RUNTIME_UNAVAILABLE", str(exc)[:300])
        db.commit()
        return None
    provider = db.get(TelephonyProvider, run.provider_id)
    if (
        provider is None
        or not provider.enabled
        or provider.status not in ("connected", "degraded")
        or circuit.is_open(provider.id)
    ):
        set_waiting(
            db, run, "PROVIDER_UNAVAILABLE", "The telephony provider is not active or is failing."
        )
        db.commit()
        return None
    try:
        pinned = agent_svc.resolve(db, tenant_id, run.agent_id, run.agent_version_id)
    except AppError as exc:
        set_run_status(db, run, "needs_attention", reason=f"Agent: {exc.message}")
        db.commit()
        return "state"
    c = active_counts(db, tenant_id, run)
    s = get_settings()
    for code, used, cap in (("CAMPAIGN_LIMIT", c["run"], run.max_concurrency), ("TENANT_LIMIT", c["tenant"], limits["max_concurrent_calls"]),
                            ("PROVIDER_LIMIT", c["provider"], limits["provider_max_concurrency"]),
                            ("GLOBAL_LIMIT", c["global"], s.dialer_platform_max_concurrency),
                            ("RATE_LIMIT", c["last_minute"], limits["dispatch_per_minute"])):  # fmt: skip
        if used >= cap:
            set_waiting(db, run, code, f"{used}/{cap} in use")
            db.commit()
            return None
    if cfg.attempt_policy.daily_cap:
        zone = pol.zone_for(cfg.schedule.model_copy(update={"tz_strategy": "campaign"}), None)
        day0 = (
            t.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
            if zone
            else t - timedelta(hours=24)
        )
        today = int(db.scalar(select(func.count()).select_from(CallAttempt).where(
            CallAttempt.tenant_id == tenant_id, CallAttempt.run_id == run.id, CallAttempt.telephony_call_id.is_not(None),
            CallAttempt.created_at >= day0)) or 0)  # fmt: skip
        if today >= cfg.attempt_policy.daily_cap:
            set_waiting(
                db,
                run,
                "CAMPAIGN_DAILY_CAP",
                f"{today}/{cfg.attempt_policy.daily_cap} attempts today",
            )
            db.commit()
            return None
    db.commit()
    result = dispatch_one(db, run, cfg, wpol, limits, pinned)
    if result is None:
        nxt = db.scalar(select(func.min(ExecutionJob.next_eligible_at)).where(
            ExecutionJob.tenant_id == tenant_id, ExecutionJob.run_id == run.id, ExecutionJob.status.in_(pol.JOB_OPEN)))  # fmt: skip
        if open_n:
            set_waiting(db, run, "OUTSIDE_CONTACT_WINDOW" if nxt else None,
                        f"Next contact due {nxt.isoformat(timespec='minutes')}" if nxt else None)  # fmt: skip
        db.commit()
    return result


def run_once(db_factory: Any) -> str | None:
    """One pass over every live run. Returns 'dispatched'/'state'/'checked' when work was
    done (the loop then continues without sleeping), else None."""
    db = db_factory()
    try:
        rows = db.execute(text("SELECT tenant_id, run_id FROM kvl_dialer_live_runs()")).all()
        db.commit()
        did: str | None = None
        for tenant_id, run_id in rows:
            try:
                r = tick(db, tenant_id, run_id)
                did = did or r
            except Exception:
                logger.exception("dialer_tick_failed", extra={"run_id": str(run_id)})
                db.rollback()
        return did
    finally:
        db.close()
