# ruff: noqa: E501
"""Workflow execution engine (spec §10-13).

Worker tick per tenant: (1) turn recorded events into executions of the published
version that listens for them (trigger filter evaluated, idempotent per version+event)
and resume executions waiting for that event; (2) start due schedules; (3) expire
approvals; (4) claim due executions (FOR UPDATE SKIP LOCKED, 5-minute lease) and run
their steps. Every step is persisted before the next one starts, so a crash resumes
where it stopped; a completed action step is never run twice (idempotency key).

Loop protection: an event caused by a workflow action carries its depth; at depth 3 it
no longer starts workflows (recorded as ignored). Executions older than 31 days time out.
"""

from __future__ import annotations

import logging
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.tenancy import tenant_role_permissions
from app.db.models import TenantMembership
from app.db.models_workflows import (
    UserNotification,
    Workflow,
    WorkflowApproval,
    WorkflowEvent,
    WorkflowExecution,
    WorkflowExecutionStep,
    WorkflowSchedule,
    WorkflowVersion,
)
from app.db.session import set_rls_context
from app.services.tenant_audit import record_tenant_event
from app.services.workflows import actions, conditions, schedule
from app.services.workflows.events import emit

logger = logging.getLogger("kvl.workflows")
LEASE: Final = timedelta(minutes=5)
MAX_DEPTH: Final = 3
MAX_ATTEMPTS: Final = 3
MAX_STEPS_PER_TICK: Final = 25
EXECUTION_TTL: Final = timedelta(days=31)


def now() -> datetime:
    return datetime.now(UTC)


def _ctx(
    ev_type: str | None,
    ev_id: Any,
    occurred: datetime | None,
    record: dict[str, Any],
    depth: int = 0,
    source: str = "event",
) -> dict[str, Any]:
    return {"event": {"type": ev_type, "id": str(ev_id) if ev_id else None, "occurred_at": occurred.isoformat() if occurred else None, "source": source},
            "record": {k: v for k, v in record.items() if not k.startswith("_")}, "depth": depth, "steps": {}}  # fmt: skip


def start(db: Session, wf: Workflow, version: WorkflowVersion, *, source: str, key: str, context: dict[str, Any],
          initiated_by: uuid.UUID | None = None, trigger_event_id: uuid.UUID | None = None) -> tuple[WorkflowExecution, bool]:  # fmt: skip
    found = db.scalar(
        select(WorkflowExecution).where(
            WorkflowExecution.tenant_id == wf.tenant_id, WorkflowExecution.idempotency_key == key
        )
    )
    if found is not None:
        return found, False
    ex = WorkflowExecution(tenant_id=wf.tenant_id, workflow_id=wf.id, version_id=version.id, trigger_event_id=trigger_event_id, status="queued",
                           source=source, initiated_by=initiated_by, correlation_id=uuid.uuid4(), idempotency_key=key[:160], context=context,
                           current_node=version.definition.get("start"), next_run_at=now())  # fmt: skip
    from app.core.errors import PaymentRequiredError
    from app.services.billing import entitlements as billing

    try:  # Phase 19: a plan limit parks the run visibly instead of dropping the event
        billing.require_meter(db, wf.tenant_id, "workflow_executions")
    except PaymentRequiredError as exc:
        ex.status, ex.failure_code, ex.failure_summary = (
            "needs_attention",
            "plan_limit",
            exc.message[:300],
        )
    db.add(ex)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        again = db.scalar(
            select(WorkflowExecution).where(
                WorkflowExecution.tenant_id == wf.tenant_id,
                WorkflowExecution.idempotency_key == key,
            )
        )
        if again is None:
            raise
        return again, False
    return ex, True


def _published(db: Session, tenant_id: uuid.UUID) -> list[tuple[Workflow, WorkflowVersion]]:
    rows = db.execute(select(Workflow, WorkflowVersion).join(WorkflowVersion, WorkflowVersion.id == Workflow.current_version_id)
                      .where(Workflow.tenant_id == tenant_id, Workflow.status == "published")).all()  # fmt: skip
    return [(w, v) for w, v in rows]


def process_events(db: Session, tenant_id: uuid.UUID, limit: int = 50) -> int:
    evs = list(db.scalars(select(WorkflowEvent).where(WorkflowEvent.tenant_id == tenant_id, WorkflowEvent.status == "received")
                          .order_by(WorkflowEvent.received_at).limit(limit).with_for_update(skip_locked=True)))  # fmt: skip
    if not evs:
        return 0
    flows = _published(db, tenant_id)
    for ev in evs:
        depth = int(ev.payload.get("_depth") or 0)
        ev.processed_at = now()
        if depth >= MAX_DEPTH:
            ev.status = "ignored"
            logger.warning(
                "workflow_loop_suppressed", extra={"event_type": ev.event_type, "depth": depth}
            )
            continue
        matched = 0
        for wf, v in flows:
            if v.trigger_type != "event" or v.trigger_event != ev.event_type:
                continue
            ctx = _ctx(ev.event_type, ev.event_id, ev.occurred_at, ev.payload, depth)
            outcome, _why = conditions.evaluate(
                ctx, (v.definition.get("trigger") or {}).get("filter")
            )
            if outcome != "true":
                continue
            _ex, created = start(
                db,
                wf,
                v,
                source="event",
                key=f"{v.id}:{ev.event_id}",
                context=ctx,
                trigger_event_id=ev.event_id,
            )
            matched += int(created)
        # Resume executions waiting for this event about the same record.
        rec = str(
            ev.payload.get("lead_id") or ev.payload.get("call_id") or ev.source_record_id or ""
        )
        for ex in db.scalars(select(WorkflowExecution).where(WorkflowExecution.tenant_id == tenant_id, WorkflowExecution.status == "waiting",
                                                             WorkflowExecution.wait_event == ev.event_type, WorkflowExecution.wait_record_id == rec)):  # fmt: skip
            ex.context = {
                **ex.context,
                "steps": {
                    **ex.context.get("steps", {}),
                    f"{ex.current_node}": {"received": True, "event_id": str(ev.event_id)},
                },
            }
            ex.next_run_at = now()
            matched += 1
        ev.status, ev.matched = "processed", matched
    db.commit()
    return len(evs)


def run_schedules(db: Session, tenant_id: uuid.UUID) -> int:
    n = 0
    for sch in list(db.scalars(select(WorkflowSchedule).where(WorkflowSchedule.tenant_id == tenant_id, WorkflowSchedule.enabled.is_(True),
                                                              WorkflowSchedule.next_run_at <= now()).with_for_update(skip_locked=True))):  # fmt: skip
        wf = db.get(Workflow, sch.workflow_id)
        v = db.get(WorkflowVersion, wf.current_version_id) if wf and wf.current_version_id else None
        due = sch.next_run_at
        if (
            wf is not None
            and v is not None
            and wf.status == "published"
            and v.trigger_type == "schedule"
            and due is not None
        ):
            start(
                db,
                wf,
                v,
                source="schedule",
                key=f"sched:{sch.id}:{due.isoformat()}",
                context=_ctx(
                    "schedule", None, due, {"scheduled_for": due.isoformat()}, source="schedule"
                ),
            )
            n += 1
        sch.last_run_at = due
        # A one-off schedule runs once, even if its date is still ahead (e.g. run early by an operator).
        sch.next_run_at = (
            None if sch.schedule.get("kind") == "once" else schedule.next_run(sch.schedule, now())
        )
        if sch.next_run_at is None:
            sch.enabled = False  # one-off finished or no future occurrence
    db.commit()
    return n


def expire_approvals(db: Session, tenant_id: uuid.UUID) -> int:
    n = 0
    for ap in db.scalars(select(WorkflowApproval).where(WorkflowApproval.tenant_id == tenant_id, WorkflowApproval.status == "pending",
                                                        WorkflowApproval.expires_at <= now())):  # fmt: skip
        ap.status, ap.decided_at = "expired", now()
        ex = db.get(WorkflowExecution, ap.execution_id)
        if ex is not None and ex.status == "needs_approval":
            ex.status, ex.next_run_at = "queued", now()
        n += 1
    db.commit()
    return n


def run_once(db_factory: Any) -> str | None:
    db = db_factory()
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_workflow_due_tenants()")).all()]
        db.commit()
        did = None
        for tid in tenants:
            try:
                set_rls_context(db, tenant_id=str(tid))
                work = process_events(db, tid) + run_schedules(db, tid) + expire_approvals(db, tid)
                for _ in range(5):
                    ex = _claim(db, tid)
                    if ex is None:
                        break
                    run_execution(db, ex)
                    work += 1
                if work:
                    did = "workflows"
            except Exception:
                logger.exception("workflow_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
        return did
    finally:
        db.close()


def _claim(db: Session, tenant_id: uuid.UUID) -> WorkflowExecution | None:
    t = now()
    ex = db.scalar(select(WorkflowExecution).where(
        WorkflowExecution.tenant_id == tenant_id,
        ((WorkflowExecution.status.in_(("queued", "retrying", "waiting"))) & (WorkflowExecution.next_run_at <= t))
        | ((WorkflowExecution.status == "running") & (WorkflowExecution.lease_expires_at < t)),
    ).order_by(WorkflowExecution.next_run_at).limit(1).with_for_update(skip_locked=True))  # fmt: skip
    if ex is None:
        return None
    ex.status, ex.lease_expires_at = "running", t + LEASE
    ex.started_at = ex.started_at or t
    db.commit()
    return ex


def _step(db: Session, ex: WorkflowExecution, node: dict[str, Any]) -> WorkflowExecutionStep:
    key = f"{ex.id}:{node['key']}"
    st = db.scalar(
        select(WorkflowExecutionStep).where(
            WorkflowExecutionStep.tenant_id == ex.tenant_id,
            WorkflowExecutionStep.idempotency_key == key,
        )
    )
    if st is None:
        st = WorkflowExecutionStep(tenant_id=ex.tenant_id, execution_id=ex.id, node_key=node["key"], node_type=node["type"], status="running",
                                   idempotency_key=key, input_snapshot=_redact(node.get("config") or {}), attempt_count=0)  # fmt: skip
        db.add(st)
        db.flush()
    return st


def _redact(v: Any) -> Any:
    if isinstance(v, dict):
        return {
            k: (
                "[redacted]"
                if any(s in k.lower() for s in ("secret", "token", "password", "authorization"))
                else _redact(x)
            )
            for k, x in v.items()
        }
    if isinstance(v, list):
        return [_redact(x) for x in v[:50]]
    return v if not isinstance(v, str) else v[:500]


def _finish(
    ex: WorkflowExecution, status: str, code: str | None = None, summary: str | None = None
) -> None:
    ex.status, ex.finished_at, ex.lease_expires_at = status, now(), None
    ex.failure_code, ex.failure_summary = (
        (code[:40] if code else None),
        (summary[:300] if summary else None),
    )


def _set_steps(ex: WorkflowExecution, key: str, out: dict[str, Any]) -> None:
    ex.context = {**ex.context, "steps": {**ex.context.get("steps", {}), key: out}}


def run_execution(db: Session, ex: WorkflowExecution) -> None:
    v = db.get(WorkflowVersion, ex.version_id)
    wf = db.get(Workflow, ex.workflow_id)
    if v is None or wf is None:
        _finish(ex, "failed", "version_missing", "The workflow version no longer exists.")
        db.commit()
        return
    if ex.created_at and now() - ex.created_at > EXECUTION_TTL:
        _finish(ex, "timed_out", "timed_out", "The execution ran longer than 31 days.")
        db.commit()
        return
    by = {n["key"]: n for n in v.definition.get("nodes", [])}
    for _ in range(MAX_STEPS_PER_TICK):
        node = by.get(ex.current_node or "")
        if node is None:
            _finish(
                ex,
                "failed",
                "invalid_graph",
                f"Step {ex.current_node!r} does not exist in version {v.version_number}.",
            )
            break
        nxt = node.get("next") or {}
        t = node["type"]
        st = _step(db, ex, node)
        st.attempt_count += 0 if st.status in ("waiting",) else 1
        if t == "end":
            st.status, st.finished_at = "completed", now()
            _finish(ex, "completed")
            break
        if t == "condition":
            outcome, why = conditions.evaluate(ex.context, node.get("condition"))
            path = outcome if outcome != "missing" or nxt.get("missing") else "false"
            st.status, st.decision, st.finished_at, st.output_snapshot = (
                "completed",
                outcome,
                now(),
                {"why": why, "path": path},
            )
            ex.current_node = nxt.get(path)
        elif t == "branch":
            chosen, why_all = None, []
            for i, b in enumerate(node.get("branches") or []):
                o, why = conditions.evaluate(ex.context, b.get("condition"))
                why_all.append({"branch": b.get("label") or i + 1, "outcome": o, "why": why})
                if o == "true":
                    chosen = b
                    break
            st.status, st.finished_at = "completed", now()
            st.decision = (chosen.get("label") if chosen else "default") or "branch"
            st.output_snapshot = {"evaluated": why_all}
            ex.current_node = chosen["to"] if chosen else nxt.get("default")
        elif t == "action":
            if st.status == "completed":  # recovered after a crash: never run twice
                ex.current_node = nxt.get("default")
                db.commit()
                continue
            db.commit()  # the attempt is recorded before the action runs (survives rollback / crash)
            try:
                out = actions.run(
                    db,
                    ex.tenant_id,
                    v.published_by,
                    node,
                    ex.context,
                    step_key=st.idempotency_key,
                    dry_run=ex.is_test,
                )
            except actions.ActionError as exc:
                db.rollback()
                set_rls_context(db, tenant_id=str(ex.tenant_id))
                st = _step(db, ex, node)
                st.error_code, st.error = exc.code[:40], exc.message[:300]
                if exc.ambiguous:
                    st.status = "failed"
                    _finish(ex, "needs_attention", exc.code, exc.message)
                    ex.finished_at = None
                elif exc.retryable and st.attempt_count < MAX_ATTEMPTS:
                    st.status = "retrying"
                    ex.status, ex.lease_expires_at = "retrying", None
                    backoff = 60 * 2 ** (st.attempt_count - 1)
                    ex.next_run_at = now() + timedelta(seconds=backoff * random.uniform(0.8, 1.2))  # noqa: S311 - jitter, not security
                else:
                    st.status, st.finished_at = "failed", now()
                    _finish(
                        ex,
                        "dead_letter" if exc.retryable else "failed",
                        exc.code,
                        f"{node.get('label') or node['key']}: {exc.message}",
                    )
                db.commit()
                return
            set_rls_context(db, tenant_id=str(ex.tenant_id))
            st = _step(db, ex, node)
            st.status, st.finished_at, st.output_snapshot = (
                ("dry_run" if ex.is_test else "completed"),
                now(),
                _redact(out),
            )
            st.error_code = st.error = None
            _set_steps(ex, node["key"], out)
            ex.current_node = nxt.get("default")
        elif t == "delay":
            resume = st.output_snapshot.get("resume_at")
            if resume is None:
                at = now() + timedelta(minutes=int(node["minutes"]))
                st.status, st.output_snapshot = "waiting", {"resume_at": at.isoformat()}
                ex.status, ex.next_run_at, ex.wait_reason, ex.lease_expires_at = (
                    "waiting",
                    at,
                    f"Delay until {at.isoformat(timespec='minutes')}",
                    None,
                )
                db.commit()
                return
            if datetime.fromisoformat(resume) > now():
                ex.status, ex.next_run_at, ex.lease_expires_at = (
                    "waiting",
                    datetime.fromisoformat(resume),
                    None,
                )
                db.commit()
                return
            st.status, st.finished_at = "completed", now()
            ex.wait_reason = None
            ex.current_node = nxt.get("default")
        elif t == "approval":
            ap = db.scalar(select(WorkflowApproval).where(WorkflowApproval.tenant_id == ex.tenant_id, WorkflowApproval.execution_id == ex.id,
                                                          WorkflowApproval.node_key == node["key"]))  # fmt: skip
            if ap is None:
                ap = WorkflowApproval(tenant_id=ex.tenant_id, execution_id=ex.id, node_key=node["key"], title=actions.render(node["title"], ex.context, 200),
                                      details=actions.render(node.get("details", ""), ex.context, 1000) or None,
                                      approver_user_id=uuid.UUID(node["approver_user_id"]) if node.get("approver_user_id") else None,
                                      expires_at=now() + timedelta(hours=int(node.get("expires_hours", 24))))  # fmt: skip
                db.add(ap)
                db.flush()
                _notify_approvers(db, ex, ap, wf.name)
            if ap.status == "pending":
                st.status = "waiting"
                ex.status, ex.lease_expires_at, ex.wait_reason = (
                    "needs_approval",
                    None,
                    f"Waiting for approval: {ap.title}",
                )
                db.commit()
                return
            ap_path = "approved" if ap.status == "approved" else "rejected"
            st.status, st.decision, st.finished_at = "completed", ap.status, now()
            st.output_snapshot = {"decision": ap.status, "reason": ap.reason}
            ex.wait_reason = None
            ex.current_node = nxt.get(ap_path)
        elif t == "wait_event":
            got = (ex.context.get("steps") or {}).get(node["key"]) or {}
            deadline = st.output_snapshot.get("deadline")
            if got.get("received"):
                st.status, st.decision, st.finished_at = "completed", "received", now()
                ex.wait_event = ex.wait_record_id = ex.wait_reason = None
                ex.current_node = nxt.get("received")
            elif deadline is None:
                at = now() + timedelta(minutes=int(node["timeout_minutes"]))
                rec = ex.context.get("record") or {}
                st.status, st.output_snapshot = "waiting", {"deadline": at.isoformat()}
                ex.status, ex.next_run_at, ex.lease_expires_at = "waiting", at, None
                ex.wait_event, ex.wait_record_id = (
                    node["event"],
                    str(rec.get("lead_id") or rec.get("call_id") or ""),
                )
                ex.wait_reason = (
                    f"Waiting for {node['event']} until {at.isoformat(timespec='minutes')}"
                )
                db.commit()
                return
            elif datetime.fromisoformat(deadline) <= now():
                st.status, st.decision, st.finished_at = "completed", "timeout", now()
                ex.wait_event = ex.wait_record_id = ex.wait_reason = None
                ex.current_node = nxt.get("timeout")
            else:
                ex.status, ex.next_run_at, ex.lease_expires_at = (
                    "waiting",
                    datetime.fromisoformat(deadline),
                    None,
                )
                db.commit()
                return
        ex.steps_run += 1
        if ex.current_node is None:
            _finish(
                ex,
                "failed",
                "invalid_graph",
                f"{node.get('label') or node['key']}: no next step for this path.",
            )
            break
        ex.lease_expires_at = now() + LEASE
        db.commit()
    else:  # many steps this tick: continue next tick
        ex.status, ex.next_run_at, ex.lease_expires_at = "queued", now(), None
    db.commit()


def _notify_approvers(
    db: Session, ex: WorkflowExecution, ap: WorkflowApproval, wf_name: str
) -> None:
    if ap.approver_user_id:
        users = [ap.approver_user_id]
    else:
        users = [uid for uid, rid in db.execute(select(TenantMembership.user_id, TenantMembership.role_id).where(
            TenantMembership.tenant_id == ex.tenant_id, TenantMembership.status == "active")).all()
            if "workflow.approve" in tenant_role_permissions(db, rid)][:50]  # fmt: skip
    for uid in users:
        db.add(UserNotification(tenant_id=ex.tenant_id, user_id=uid, title=f"Approval needed: {ap.title}", body=f"Workflow “{wf_name}”.",
                                link="/workflows?tab=approvals", source="workflow"))  # fmt: skip


def decide(
    db: Session,
    tenant_id: uuid.UUID,
    ap: WorkflowApproval,
    *,
    approve: bool,
    actor: uuid.UUID,
    reason: str | None,
) -> None:
    ap.status, ap.decided_by, ap.decided_at, ap.reason = (
        ("approved" if approve else "rejected"),
        actor,
        now(),
        reason,
    )
    ex = db.get(WorkflowExecution, ap.execution_id)
    if ex is not None and ex.status == "needs_approval":
        ex.status, ex.next_run_at = "queued", now()
    record_tenant_event(db, tenant_id, "workflow.approval_decided", actor_user_id=actor, resource_type="workflow",
                        details={"approval_id": str(ap.id), "status": ap.status})  # fmt: skip
    emit(
        db,
        tenant_id,
        "workflow.approval_decided",
        record_id=ap.id,
        payload={
            "approval_id": str(ap.id),
            "execution_id": str(ap.execution_id),
            "status": ap.status,
        },
        actor=actor,
    )


# ------------------------------------------------------------------ test mode (no side effects)


def simulate(
    definition: dict[str, Any], record: dict[str, Any], *, event_type: str | None
) -> dict[str, Any]:
    """Walk the draft graph with a fixture payload. Actions are described, not run;
    delays, approvals and waits are shown and passed through (approved / received)."""
    ctx = _ctx(event_type, "test", now(), record, source="test")
    trace: list[dict[str, Any]] = []
    fo, fwhy = conditions.evaluate(ctx, (definition.get("trigger") or {}).get("filter"))
    if fo != "true":
        return {"matched": False, "filter": {"outcome": fo, "why": fwhy}, "trace": []}
    by = {n.get("key"): n for n in definition.get("nodes") or []}
    key = definition.get("start")
    for _ in range(60):
        n = by.get(key)
        if n is None:
            trace.append({"key": key, "type": "?", "result": "missing step"})
            break
        nxt, t = n.get("next") or {}, n.get("type")
        item: dict[str, Any] = {"key": key, "type": t, "label": n.get("label") or key}
        if t == "end":
            trace.append({**item, "result": "end"})
            break
        if t == "condition":
            o, why = conditions.evaluate(ctx, n.get("condition"))
            path = o if o != "missing" or nxt.get("missing") else "false"
            trace.append({**item, "result": o, "why": why})
            key = nxt.get(path)
        elif t == "branch":
            chosen = next(
                (
                    b
                    for b in n.get("branches") or []
                    if conditions.evaluate(ctx, b.get("condition"))[0] == "true"
                ),
                None,
            )
            trace.append({**item, "result": (chosen or {}).get("label") or "default"})
            key = chosen["to"] if chosen else nxt.get("default")
        elif t == "action":
            try:
                out = actions.run(None, uuid.uuid4(), None, n, ctx, step_key="test", dry_run=True)  # type: ignore[arg-type]
                trace.append({**item, "result": "would run", "detail": out})
            except actions.ActionError as exc:
                trace.append({**item, "result": "would fail", "detail": exc.message})
            key = nxt.get("default")
        elif t == "delay":
            trace.append({**item, "result": f"would wait {n.get('minutes')} min"})
            key = nxt.get("default")
        elif t == "approval":
            trace.append({**item, "result": "would ask for approval (assumed approved in test)"})
            key = nxt.get("approved")
        elif t == "wait_event":
            trace.append(
                {**item, "result": f"would wait for {n.get('event')} (assumed received in test)"}
            )
            key = nxt.get("received")
        else:
            break
    return {"matched": True, "filter": {"outcome": fo, "why": fwhy}, "trace": trace}
