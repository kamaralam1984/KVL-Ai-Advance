# ruff: noqa: E501
"""Workflow API services (spec §8, §11, §14, §15, §17). ADR-1701."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models import User
from app.db.models_workflows import (
    ACTIVE_EXECUTION,
    UserNotification,
    Workflow,
    WorkflowApproval,
    WorkflowEndpoint,
    WorkflowExecution,
    WorkflowExecutionStep,
    WorkflowSchedule,
    WorkflowVersion,
    WorkflowWebhook,
)
from app.db.session import set_rls_context
from app.services.telephony import secrets as vault
from app.services.tenant_audit import record_tenant_event
from app.services.workflows import conditions, definition, engine, schedule, ssrf
from app.services.workflows.catalog import ACTIONS, OPERATORS, TRIGGERS

WEBHOOK_MAX_BYTES: Final = 64 * 1024
WEBHOOK_SKEW_S: Final = 300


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
        resource_type="workflow",
        details=details,
    )


def catalog() -> dict[str, Any]:
    return {"triggers": [{"event": k, **v} for k, v in TRIGGERS.items()],
            "actions": [{"key": k, **{x: y for x, y in v.items()}} for k, v in ACTIONS.items()],
            "operators": list(OPERATORS),
            "not_offered": ["Single AI call request (needs an approved Phase 14 single-call interface)",
                            "SMS / WhatsApp to contacts (no consent-enforcing messaging provider configured)",
                            "Custom code or scripts (never allowed)"]}  # fmt: skip


def _wf(ctx: TenantContext, wf_id: uuid.UUID, *, lock: bool = False) -> Workflow:
    stmt = select(Workflow).where(Workflow.tenant_id == ctx.tenant_id, Workflow.id == wf_id)
    wf = ctx.db.scalar(stmt.with_for_update() if lock else stmt)
    if wf is None:
        raise NotFoundError("Workflow not found.", code="workflow_not_found")
    return wf


def _names(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    return (
        {
            r[0]: r[1]
            for r in db.execute(select(User.id, User.full_name).where(User.id.in_(clean))).all()
        }
        if clean
        else {}
    )


def workflow_out(db: Session, wf: Workflow, *, full: bool = False) -> dict[str, Any]:
    v = db.get(WorkflowVersion, wf.current_version_id) if wf.current_version_id else None
    stats = dict(db.execute(select(WorkflowExecution.status, func.count()).where(
        WorkflowExecution.tenant_id == wf.tenant_id, WorkflowExecution.workflow_id == wf.id, WorkflowExecution.is_test.is_(False),
        WorkflowExecution.created_at >= now() - timedelta(days=7)).group_by(WorkflowExecution.status)).all())  # fmt: skip
    last = db.scalar(
        select(func.max(WorkflowExecution.created_at)).where(
            WorkflowExecution.tenant_id == wf.tenant_id, WorkflowExecution.workflow_id == wf.id
        )
    )
    owner = _names(db, {wf.owner_user_id}).get(wf.owner_user_id) if wf.owner_user_id else None
    out = {"id": wf.id, "name": wf.name, "description": wf.description, "status": wf.status, "category": wf.category, "owner": owner,
           "draft_revision": wf.draft_revision, "trigger": (wf.draft_definition.get("trigger") or {}).get("type"),
           "published_version": {"id": v.id, "number": v.version_number, "published_at": v.published_at, "trigger_type": v.trigger_type,
                                 "trigger_event": v.trigger_event} if v else None,
           "last_run_at": last, "runs_7d": stats, "updated_at": wf.updated_at}  # fmt: skip
    if full:
        out["draft"] = wf.draft_definition
        out["validation"] = definition.validate(wf.draft_definition)
        out["versions"] = [{"id": x.id, "number": x.version_number, "published_at": x.published_at, "published_by": n}
                           for x, n in db.execute(select(WorkflowVersion, User.full_name).outerjoin(User, User.id == WorkflowVersion.published_by)
                                                  .where(WorkflowVersion.tenant_id == wf.tenant_id, WorkflowVersion.workflow_id == wf.id)
                                                  .order_by(WorkflowVersion.version_number.desc())).all()]  # fmt: skip
        hook = db.scalar(
            select(WorkflowWebhook).where(
                WorkflowWebhook.tenant_id == wf.tenant_id, WorkflowWebhook.workflow_id == wf.id
            )
        )
        out["webhook"] = (
            {
                "token_hint": hook.token_hint,
                "enabled": hook.enabled,
                "rotated_at": hook.rotated_at,
                "last_received_at": hook.last_received_at,
            }
            if hook
            else None
        )
        sch = db.scalar(
            select(WorkflowSchedule).where(
                WorkflowSchedule.tenant_id == wf.tenant_id, WorkflowSchedule.workflow_id == wf.id
            )
        )
        out["schedule"] = (
            {"next_run_at": sch.next_run_at, "last_run_at": sch.last_run_at, "enabled": sch.enabled}
            if sch
            else None
        )
    return out


def list_workflows(
    ctx: TenantContext, *, status: str | None, q: str | None
) -> list[dict[str, Any]]:
    ctx.require("workflow.read")
    stmt = select(Workflow).where(Workflow.tenant_id == ctx.tenant_id)
    stmt = (
        stmt.where(Workflow.status == status)
        if status
        else stmt.where(Workflow.status != "archived")
    )
    if q:
        stmt = stmt.where(Workflow.name.ilike(f"%{q.strip()[:60]}%"))
    return [
        workflow_out(ctx.db, w)
        for w in ctx.db.scalars(stmt.order_by(Workflow.updated_at.desc()).limit(200))
    ]


TEMPLATE: Final = {
    "trigger": {"type": "manual"},
    "start": "end",
    "nodes": [{"key": "end", "type": "end", "label": "End"}],
}


def create(
    ctx: TenantContext,
    name: str,
    description: str | None,
    category: str,
    draft: dict[str, Any] | None,
) -> dict[str, Any]:
    ctx.require("workflow.create")
    wf = Workflow(tenant_id=ctx.tenant_id, name=name.strip(), description=(description or "").strip() or None, status="draft", category=category,
                  draft_definition=draft or TEMPLATE, owner_user_id=ctx.user_id)  # fmt: skip
    ctx.db.add(wf)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "A workflow with this name already exists.", code="workflow_duplicate"
        ) from None
    _audit(ctx, "workflow.created", workflow_id=str(wf.id))
    ctx.db.commit()
    return workflow_out(ctx.db, wf, full=True)


def get(ctx: TenantContext, wf_id: uuid.UUID) -> dict[str, Any]:
    ctx.require("workflow.read")
    return workflow_out(ctx.db, _wf(ctx, wf_id), full=True)


def save_draft(
    ctx: TenantContext,
    wf_id: uuid.UUID,
    draft: dict[str, Any],
    revision: int,
    name: str | None,
    description: str | None,
) -> dict[str, Any]:
    """Autosave with optimistic concurrency (two editors never overwrite each other)."""
    ctx.require("workflow.edit")
    wf = _wf(ctx, wf_id, lock=True)
    if wf.status == "archived":
        raise ConflictError("Archived workflows cannot be edited.", code="workflow_archived")
    if wf.draft_revision != revision:
        raise ConflictError(
            "Someone else saved this workflow. Reload to see their changes.",
            code="workflow_draft_conflict",
        )
    if len(json.dumps(draft)) > 200_000:
        raise AppError("The workflow is too large.", code="workflow_too_large")
    wf.draft_definition, wf.draft_revision = draft, wf.draft_revision + 1
    if name:
        wf.name = name.strip()
    if description is not None:
        wf.description = description.strip() or None
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "A workflow with this name already exists.", code="workflow_duplicate"
        ) from None
    ctx.db.commit()
    return workflow_out(ctx.db, wf, full=True)


def publish(
    ctx: TenantContext,
    wf_id: uuid.UUID,
    *,
    revision: int,
    confirm_sensitive: bool,
    from_version: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Validate and publish the draft (or roll back to an older version) as a new,
    immutable version. Running executions stay on the version they started with."""
    ctx.require("workflow.publish")
    wf = _wf(ctx, wf_id, lock=True)
    if wf.status == "archived":
        raise ConflictError("Archived workflows cannot be published.", code="workflow_archived")
    if from_version:
        old = ctx.db.scalar(select(WorkflowVersion).where(WorkflowVersion.tenant_id == ctx.tenant_id, WorkflowVersion.workflow_id == wf.id,
                                                          WorkflowVersion.id == from_version))  # fmt: skip
        if old is None:
            raise NotFoundError("Version not found.", code="workflow_version_not_found")
        d = old.definition
    else:
        if wf.draft_revision != revision:
            raise ConflictError(
                "The draft changed since you validated it. Review it again.",
                code="workflow_draft_conflict",
            )
        d = wf.draft_definition
    v = definition.validate(d)
    if v["errors"]:
        raise AppError(
            "Fix the validation errors before publishing.",
            code="workflow_invalid",
            details={"errors": v["errors"][:20]},
        )
    if v["sensitive"] and not confirm_sensitive:
        raise AppError("This workflow has sensitive actions; confirm them to publish.", code="workflow_sensitive_unconfirmed",
                       details={"sensitive": v["sensitive"]})  # fmt: skip
    from app.services.billing import entitlements as billing

    billing.require_feature(ctx.db, ctx.tenant_id, "workflows")
    live = ctx.db.scalar(select(func.count()).select_from(Workflow).where(Workflow.tenant_id == ctx.tenant_id, Workflow.status == "published",
                                                                          Workflow.id != wf.id)) or 0  # fmt: skip
    billing.require_quota(ctx.db, ctx.tenant_id, "workflows_published", int(live))
    trig = d["trigger"]
    n = (
        int(
            ctx.db.scalar(
                select(func.coalesce(func.max(WorkflowVersion.version_number), 0)).where(
                    WorkflowVersion.workflow_id == wf.id
                )
            )
            or 0
        )
        + 1
    )
    ver = WorkflowVersion(tenant_id=ctx.tenant_id, workflow_id=wf.id, version_number=n, definition=d, trigger_type=trig["type"],
                          trigger_event=trig.get("event") if trig["type"] == "event" else None, published_by=ctx.user_id)  # fmt: skip
    ctx.db.add(ver)
    ctx.db.flush()
    wf.current_version_id, wf.status = ver.id, "published"
    sch = ctx.db.scalar(
        select(WorkflowSchedule).where(
            WorkflowSchedule.tenant_id == ctx.tenant_id, WorkflowSchedule.workflow_id == wf.id
        )
    )
    if trig["type"] == "schedule":
        if sch is None:
            sch = WorkflowSchedule(
                tenant_id=ctx.tenant_id, workflow_id=wf.id, schedule=trig["schedule"]
            )
            ctx.db.add(sch)
        sch.schedule, sch.enabled, sch.next_run_at = (
            trig["schedule"],
            True,
            schedule.next_run(trig["schedule"], now()),
        )
    elif sch is not None:
        sch.enabled = False
    _audit(ctx, "workflow.published", workflow_id=str(wf.id), version=n, rollback_of=str(from_version) if from_version else None,
           sensitive=v["sensitive"])  # fmt: skip
    ctx.db.commit()
    return workflow_out(ctx.db, wf, full=True)


def set_state(ctx: TenantContext, wf_id: uuid.UUID, action: str) -> dict[str, Any]:
    wf = _wf(ctx, wf_id, lock=True)
    if action in ("pause", "resume"):
        ctx.require("workflow.pause")
        if wf.current_version_id is None:
            raise ConflictError("Publish the workflow first.", code="workflow_not_published")
        wf.status = "paused" if action == "pause" else "published"
    elif action == "archive":
        ctx.require("workflow.publish")
        wf.status, wf.archived_at = "archived", now()
        for ex in ctx.db.scalars(select(WorkflowExecution).where(WorkflowExecution.tenant_id == ctx.tenant_id, WorkflowExecution.workflow_id == wf.id,
                                                                 WorkflowExecution.status.in_(ACTIVE_EXECUTION))):  # fmt: skip
            engine._finish(ex, "cancelled", "workflow_archived", "The workflow was archived.")
    else:
        raise AppError("Unknown action.", code="invalid_action")
    sch = ctx.db.scalar(
        select(WorkflowSchedule).where(
            WorkflowSchedule.tenant_id == ctx.tenant_id, WorkflowSchedule.workflow_id == wf.id
        )
    )
    if sch is not None:
        sch.enabled = wf.status == "published"
        if sch.enabled:
            sch.next_run_at = schedule.next_run(sch.schedule, now())
    _audit(
        ctx,
        f"workflow.{'paused' if action == 'pause' else 'resumed' if action == 'resume' else 'archived'}",
        workflow_id=str(wf.id),
    )
    ctx.db.commit()
    return workflow_out(ctx.db, wf, full=True)


def duplicate(ctx: TenantContext, wf_id: uuid.UUID) -> dict[str, Any]:
    ctx.require("workflow.create")
    wf = _wf(ctx, wf_id)
    base, n = f"{wf.name} (copy)", 1
    name = base
    while ctx.db.scalar(
        select(Workflow.id).where(
            Workflow.tenant_id == ctx.tenant_id,
            func.lower(Workflow.name) == name.lower(),
            Workflow.archived_at.is_(None),
        )
    ):
        n += 1
        name = f"{base} {n}"
    return create(ctx, name[:100], wf.description, wf.category, wf.draft_definition)


def test_run(
    ctx: TenantContext, wf_id: uuid.UUID, payload: dict[str, Any], event_type: str | None
) -> dict[str, Any]:
    ctx.require("workflow.test")
    wf = _wf(ctx, wf_id)
    v = definition.validate(wf.draft_definition)
    res = engine.simulate(
        wf.draft_definition,
        payload,
        event_type=event_type or (wf.draft_definition.get("trigger") or {}).get("event"),
    )
    return {**res, "validation": v, "note": "Test mode: no action was performed."}


def run_manual(
    ctx: TenantContext, wf_id: uuid.UUID, payload: dict[str, Any], key: str, reason: str | None
) -> dict[str, Any]:
    ctx.require("workflow.execute_manual")
    wf = _wf(ctx, wf_id)
    if wf.status != "published" or wf.current_version_id is None:
        raise ConflictError(
            "Only a published (not paused) workflow can be run.", code="workflow_not_published"
        )
    v = ctx.db.get(WorkflowVersion, wf.current_version_id)
    if v is None:
        raise ConflictError("The published version is missing.", code="workflow_not_published")
    c = engine._ctx("manual", None, now(), payload, source="manual")
    c["manual"] = {"by": str(ctx.user_id), "reason": (reason or "")[:300]}
    ex, created = engine.start(
        ctx.db,
        wf,
        v,
        source="manual",
        key=f"manual:{ctx.user_id}:{key}",
        context=c,
        initiated_by=ctx.user_id,
    )
    if created:
        _audit(
            ctx,
            "workflow.run_manual",
            workflow_id=str(wf.id),
            execution_id=str(ex.id),
            reason=(reason or "")[:300],
        )
    ctx.db.commit()
    return {"execution": execution_out(ctx.db, ex), "created": created}


# ------------------------------------------------------------------ executions


def execution_out(db: Session, ex: WorkflowExecution, *, steps: bool = False) -> dict[str, Any]:
    wf = db.get(Workflow, ex.workflow_id)
    v = db.get(WorkflowVersion, ex.version_id)
    out: dict[str, Any] = {"id": ex.id, "workflow": {"id": ex.workflow_id, "name": wf.name if wf else "—"}, "version": v.version_number if v else None,
                           "status": ex.status, "source": ex.source, "current_node": ex.current_node, "wait_reason": ex.wait_reason,
                           "next_run_at": ex.next_run_at if ex.status in ("waiting", "retrying") else None, "started_at": ex.started_at,
                           "finished_at": ex.finished_at, "created_at": ex.created_at, "failure_code": ex.failure_code,
                           "failure_summary": ex.failure_summary, "correlation_id": ex.correlation_id, "event": ex.context.get("event")}  # fmt: skip
    if steps:
        rows = db.scalars(select(WorkflowExecutionStep).where(WorkflowExecutionStep.tenant_id == ex.tenant_id, WorkflowExecutionStep.execution_id == ex.id)
                          .order_by(WorkflowExecutionStep.started_at))  # fmt: skip
        out["steps"] = [{"node_key": s.node_key, "node_type": s.node_type, "status": s.status, "attempts": s.attempt_count, "decision": s.decision,
                         "input": s.input_snapshot, "output": s.output_snapshot, "error_code": s.error_code, "error": s.error,
                         "started_at": s.started_at, "finished_at": s.finished_at} for s in rows]  # fmt: skip
        out["graph"] = v.definition if v else None
        out["trigger_data"] = ex.context.get("record")
    return out


def executions(
    ctx: TenantContext,
    *,
    workflow_id: uuid.UUID | None,
    status: str | None,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    ctx.require("workflow.view_logs")
    stmt = select(WorkflowExecution).where(WorkflowExecution.tenant_id == ctx.tenant_id)
    if workflow_id:
        stmt = stmt.where(WorkflowExecution.workflow_id == workflow_id)
    if status:
        stmt = stmt.where(WorkflowExecution.status == status)
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = ctx.db.scalars(
        stmt.order_by(WorkflowExecution.created_at.desc()).offset(offset).limit(min(limit, 100))
    )
    return {"items": [execution_out(ctx.db, e) for e in rows], "total": total}


def _ex(ctx: TenantContext, ex_id: uuid.UUID) -> WorkflowExecution:
    ex = ctx.db.scalar(
        select(WorkflowExecution)
        .where(WorkflowExecution.tenant_id == ctx.tenant_id, WorkflowExecution.id == ex_id)
        .with_for_update()
    )
    if ex is None:
        raise NotFoundError("Execution not found.", code="execution_not_found")
    return ex


def execution(ctx: TenantContext, ex_id: uuid.UUID) -> dict[str, Any]:
    ctx.require("workflow.view_logs")
    return execution_out(ctx.db, _ex(ctx, ex_id), steps=True)


def cancel(ctx: TenantContext, ex_id: uuid.UUID, reason: str) -> dict[str, Any]:
    ctx.require("workflow.cancel_execution")
    ex = _ex(ctx, ex_id)
    if ex.status not in (*ACTIVE_EXECUTION, "needs_attention"):
        raise ConflictError("This execution has already finished.", code="execution_finished")
    engine._finish(ex, "cancelled", "cancelled", f"Cancelled: {reason[:200]}")
    for ap in ctx.db.scalars(select(WorkflowApproval).where(WorkflowApproval.tenant_id == ctx.tenant_id, WorkflowApproval.execution_id == ex.id,
                                                            WorkflowApproval.status == "pending")):  # fmt: skip
        ap.status = "cancelled"
    _audit(ctx, "workflow.execution_cancelled", execution_id=str(ex.id), reason=reason[:300])
    ctx.db.commit()
    return execution_out(ctx.db, ex)


def replay(ctx: TenantContext, ex_id: uuid.UUID, reason: str) -> dict[str, Any]:
    """Retry a failed / dead-lettered / needs-attention execution from the step that failed,
    with the original context and version. Action-time checks run again."""
    ctx.require("workflow.replay_step")
    ex = _ex(ctx, ex_id)
    if ex.status not in ("failed", "dead_letter", "needs_attention"):
        raise ConflictError("Only failed executions can be replayed.", code="execution_not_failed")
    st = ctx.db.scalar(select(WorkflowExecutionStep).where(WorkflowExecutionStep.tenant_id == ctx.tenant_id, WorkflowExecutionStep.execution_id == ex.id,
                                                           WorkflowExecutionStep.node_key == ex.current_node))  # fmt: skip
    if st is not None:
        # Attempt history is kept (metrics, audit); a replay is one more attempt.
        st.status, st.error, st.error_code = "running", None, None
    ex.status, ex.next_run_at, ex.finished_at, ex.failure_code, ex.failure_summary = (
        "queued",
        now(),
        None,
        None,
        None,
    )
    _audit(
        ctx,
        "workflow.execution_replayed",
        execution_id=str(ex.id),
        node=ex.current_node,
        reason=reason[:300],
    )
    ctx.db.commit()
    return execution_out(ctx.db, ex)


def metrics(ctx: TenantContext, days: int = 7) -> dict[str, Any]:
    ctx.require("workflow.view_logs")
    since = now() - timedelta(days=days)
    rows = dict(ctx.db.execute(select(WorkflowExecution.status, func.count()).where(WorkflowExecution.tenant_id == ctx.tenant_id,
                                                                                     WorkflowExecution.is_test.is_(False), WorkflowExecution.created_at >= since)
                               .group_by(WorkflowExecution.status)).all())  # fmt: skip
    done = rows.get("completed", 0)
    finished = done + sum(
        rows.get(k, 0) for k in ("failed", "dead_letter", "timed_out", "cancelled")
    )
    dur = ctx.db.scalar(text("SELECT avg(extract(epoch FROM finished_at - started_at)) FROM workflow_executions WHERE tenant_id = :t AND status = 'completed'"
                             " AND created_at >= :s"), {"t": ctx.tenant_id, "s": since})  # fmt: skip
    retries = int(ctx.db.scalar(select(func.coalesce(func.sum(WorkflowExecutionStep.attempt_count - 1), 0)).join(
        WorkflowExecution, WorkflowExecution.id == WorkflowExecutionStep.execution_id).where(
        WorkflowExecutionStep.tenant_id == ctx.tenant_id, WorkflowExecution.created_at >= since, WorkflowExecutionStep.attempt_count > 1)) or 0)  # fmt: skip
    failures = [{"code": c, "count": n} for c, n in ctx.db.execute(select(WorkflowExecutionStep.error_code, func.count()).where(
        WorkflowExecutionStep.tenant_id == ctx.tenant_id, WorkflowExecutionStep.status == "failed", WorkflowExecutionStep.started_at >= since)
        .group_by(WorkflowExecutionStep.error_code).order_by(func.count().desc()).limit(8)).all()]  # fmt: skip
    pending = int(ctx.db.scalar(select(func.count()).select_from(WorkflowApproval).where(WorkflowApproval.tenant_id == ctx.tenant_id,
                                                                                         WorkflowApproval.status == "pending")) or 0)  # fmt: skip
    return {"window_days": days, "by_status": rows, "success_rate": round(100 * done / finished, 1) if finished else None,
            "avg_duration_s": round(float(dur), 1) if dur is not None else None, "retries": retries, "failures": failures, "pending_approvals": pending,
            "definitions": {"success_rate": "Completed ÷ finished (completed, failed, dead-lettered, timed out, cancelled) real runs in the window."}}  # fmt: skip


def export_logs(ctx: TenantContext, days: int) -> str:
    ctx.require("workflow.export_logs")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "execution_id",
            "workflow",
            "version",
            "status",
            "source",
            "created_at",
            "finished_at",
            "failure_code",
            "failure_summary",
        ]
    )
    for ex in ctx.db.scalars(select(WorkflowExecution).where(WorkflowExecution.tenant_id == ctx.tenant_id, WorkflowExecution.created_at >= now() - timedelta(days=days))
                             .order_by(WorkflowExecution.created_at.desc()).limit(5000)):  # fmt: skip
        o = execution_out(ctx.db, ex)
        w.writerow([ex.id, o["workflow"]["name"], o["version"], ex.status, ex.source, ex.created_at.isoformat(), ex.finished_at.isoformat() if ex.finished_at else "",
                    ex.failure_code or "", (ex.failure_summary or "").lstrip("=+-@")])  # fmt: skip
    _audit(ctx, "workflow.logs_exported", days=days)
    ctx.db.commit()
    return out.getvalue()


# ------------------------------------------------------------------ approvals


def approvals(ctx: TenantContext, status: str | None) -> list[dict[str, Any]]:
    ctx.require("workflow.read")
    stmt = select(WorkflowApproval).where(WorkflowApproval.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(WorkflowApproval.status == status)
    rows = list(ctx.db.scalars(stmt.order_by(WorkflowApproval.created_at.desc()).limit(100)))
    names = _names(ctx.db, {a.decided_by for a in rows} | {a.approver_user_id for a in rows})
    out = []
    for a in rows:
        ex = ctx.db.get(WorkflowExecution, a.execution_id)
        wf = ctx.db.get(Workflow, ex.workflow_id) if ex else None
        out.append({"id": a.id, "title": a.title, "details": a.details, "status": a.status, "expires_at": a.expires_at, "created_at": a.created_at,
                    "workflow": wf.name if wf else "—", "execution_id": a.execution_id,
                    "approver": names.get(a.approver_user_id) if a.approver_user_id else "Anyone who can approve",
                    "decided_by": names.get(a.decided_by) if a.decided_by else None, "reason": a.reason,
                    "can_decide": a.status == "pending" and ctx.can("workflow.approve") and a.approver_user_id in (None, ctx.user_id)})  # fmt: skip
    return out


def decide(
    ctx: TenantContext, approval_id: uuid.UUID, approve: bool, reason: str | None
) -> dict[str, Any]:
    ctx.require("workflow.approve")
    ap = ctx.db.scalar(
        select(WorkflowApproval)
        .where(WorkflowApproval.tenant_id == ctx.tenant_id, WorkflowApproval.id == approval_id)
        .with_for_update()
    )
    if ap is None:
        raise NotFoundError("Approval not found.", code="approval_not_found")
    if ap.status != "pending":
        raise ConflictError("This approval was already decided or expired.", code="approval_closed")
    if ap.expires_at <= now():
        raise ConflictError("This approval has expired.", code="approval_closed")
    if ap.approver_user_id and ap.approver_user_id != ctx.user_id:
        raise ForbiddenError("This approval is assigned to someone else.", code="forbidden")
    ex = ctx.db.get(WorkflowExecution, ap.execution_id)
    if ex is not None and ex.initiated_by == ctx.user_id and ex.source == "manual":
        raise ForbiddenError("You cannot approve a run you started yourself.", code="approval_self")
    if not approve and not (reason or "").strip():
        raise AppError("Give a reason for rejecting.", code="approval_reason_required")
    engine.decide(
        ctx.db,
        ctx.tenant_id,
        ap,
        approve=approve,
        actor=ctx.user_id,
        reason=(reason or "").strip()[:500] or None,
    )
    ctx.db.commit()
    return {"id": ap.id, "status": ap.status}


# ------------------------------------------------------------------ inbound webhooks


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_webhook(ctx: TenantContext, wf_id: uuid.UUID) -> dict[str, Any]:
    """New (or rotated) URL token + signing secret. Both are shown once."""
    ctx.require("workflow.manage_webhooks")
    wf = _wf(ctx, wf_id)
    token, secret = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    hook = ctx.db.scalar(
        select(WorkflowWebhook).where(
            WorkflowWebhook.tenant_id == ctx.tenant_id, WorkflowWebhook.workflow_id == wf.id
        )
    )
    ref = vault.store_secret(ctx.db, ctx.tenant_id, {"secret": secret})
    if hook is None:
        hook = WorkflowWebhook(
            tenant_id=ctx.tenant_id,
            workflow_id=wf.id,
            token_hash=_hash(token),
            token_hint=token[:6],
            secret_reference=ref,
            created_by=ctx.user_id,
        )
        ctx.db.add(hook)
    else:
        vault.delete_secret(ctx.db, ctx.tenant_id, hook.secret_reference)
        hook.token_hash, hook.token_hint, hook.secret_reference, hook.rotated_at, hook.enabled = (
            _hash(token),
            token[:6],
            ref,
            now(),
            True,
        )
    _audit(ctx, "workflow.webhook_rotated", workflow_id=str(wf.id))
    ctx.db.commit()
    return {"url_path": f"/api/v1/hooks/workflows/{token}", "secret": secret,
            "signing": "X-KVL-Timestamp: unix seconds; X-KVL-Signature: sha256=HMAC_SHA256(secret, timestamp + '.' + raw body); X-KVL-Event-Id: unique id",
            "note": "Copy the URL and secret now; they are not shown again."}  # fmt: skip


def receive_webhook(
    db: Session, token: str, body: bytes, headers: dict[str, str]
) -> dict[str, Any]:
    if len(body) > WEBHOOK_MAX_BYTES:
        raise AppError("Payload too large.", code="payload_too_large")
    tid = db.scalar(text("SELECT kvl_workflow_webhook_tenant(:h)"), {"h": _hash(token)})
    if tid is None:
        raise NotFoundError("Unknown webhook.", code="not_found")
    set_rls_context(db, tenant_id=str(tid))
    hook = db.scalar(
        select(WorkflowWebhook).where(
            WorkflowWebhook.tenant_id == tid, WorkflowWebhook.token_hash == _hash(token)
        )
    )
    if hook is None or not hook.enabled:
        raise NotFoundError("Unknown webhook.", code="not_found")
    secret = vault.load_secret(db, tid, hook.secret_reference)["secret"]
    ts, sig, eid = (
        headers.get("x-kvl-timestamp", ""),
        headers.get("x-kvl-signature", ""),
        headers.get("x-kvl-event-id", ""),
    )
    if not ts.isdigit() or abs(time.time() - int(ts)) > WEBHOOK_SKEW_S:
        raise ForbiddenError("Missing or stale timestamp.", code="invalid_signature")
    want = (
        "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    )
    if not hmac.compare_digest(want, sig):
        raise ForbiddenError("Invalid signature.", code="invalid_signature")
    if not eid or len(eid) > 100:
        raise AppError("X-KVL-Event-Id is required.", code="invalid_webhook")
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise AppError("Body must be JSON.", code="invalid_webhook") from None
    if not isinstance(data, dict):
        raise AppError("Body must be a JSON object.", code="invalid_webhook")
    record = {
        str(k)[:40]: v
        for k, v in list(data.items())[:50]
        if isinstance(v, (str, int, float, bool, list)) or v is None
    }
    hook.last_received_at = now()
    wf = db.get(Workflow, hook.workflow_id)
    v = db.get(WorkflowVersion, wf.current_version_id) if wf and wf.current_version_id else None
    if wf is None or v is None or wf.status != "published" or v.trigger_type != "webhook":
        db.commit()
        return {
            "accepted": False,
            "reason": "The workflow is not published with a webhook trigger.",
        }
    ctx = engine._ctx("webhook", eid, now(), record, source="webhook")
    outcome, _ = conditions.evaluate(ctx, (v.definition.get("trigger") or {}).get("filter"))
    if outcome != "true":
        db.commit()
        return {"accepted": True, "started": False, "reason": "Trigger filter did not match."}
    ex, created = engine.start(
        db, wf, v, source="webhook", key=f"hook:{hook.id}:{eid}", context=ctx
    )
    db.commit()
    return {
        "accepted": True,
        "started": created,
        "duplicate": not created,
        "execution_id": str(ex.id),
    }


# ------------------------------------------------------------------ outbound endpoints


def endpoints(ctx: TenantContext) -> list[dict[str, Any]]:
    ctx.require("workflow.read")
    return [{"id": e.id, "name": e.name, "url": e.url, "enabled": e.enabled, "signed": e.secret_reference is not None}
            for e in ctx.db.scalars(select(WorkflowEndpoint).where(WorkflowEndpoint.tenant_id == ctx.tenant_id).order_by(WorkflowEndpoint.name))]  # fmt: skip


def create_endpoint(ctx: TenantContext, name: str, url: str) -> dict[str, Any]:
    ctx.require("workflow.manage_secrets")
    err = ssrf.check(url)
    if err:
        raise AppError(err, code="endpoint_blocked")
    secret = secrets.token_urlsafe(32)
    ep = WorkflowEndpoint(tenant_id=ctx.tenant_id, name=name.strip(), url=url, secret_reference=vault.store_secret(ctx.db, ctx.tenant_id, {"secret": secret}),
                          created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(ep)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "An endpoint with this name exists.", code="endpoint_duplicate"
        ) from None
    _audit(ctx, "workflow.endpoint_created", endpoint_id=str(ep.id), host=url.split("/")[2])
    ctx.db.commit()
    return {
        "id": ep.id,
        "name": ep.name,
        "url": ep.url,
        "signing_secret": secret,
        "note": "Copy the signing secret now; it is not shown again.",
    }


def delete_endpoint(ctx: TenantContext, ep_id: uuid.UUID) -> None:
    ctx.require("workflow.manage_secrets")
    ep = ctx.db.scalar(
        select(WorkflowEndpoint).where(
            WorkflowEndpoint.tenant_id == ctx.tenant_id, WorkflowEndpoint.id == ep_id
        )
    )
    if ep is None:
        raise NotFoundError("Endpoint not found.", code="endpoint_not_found")
    vault.delete_secret(ctx.db, ctx.tenant_id, ep.secret_reference)
    ctx.db.delete(ep)
    _audit(ctx, "workflow.endpoint_deleted", endpoint_id=str(ep_id))
    ctx.db.commit()


# ------------------------------------------------------------------ notifications


def notifications(ctx: TenantContext, unread_only: bool) -> dict[str, Any]:
    stmt = select(UserNotification).where(
        UserNotification.tenant_id == ctx.tenant_id, UserNotification.user_id == ctx.user_id
    )
    if unread_only:
        stmt = stmt.where(UserNotification.read_at.is_(None))
    rows = list(ctx.db.scalars(stmt.order_by(UserNotification.created_at.desc()).limit(50)))
    unread = int(ctx.db.scalar(select(func.count()).select_from(UserNotification).where(UserNotification.tenant_id == ctx.tenant_id,
                                                                                        UserNotification.user_id == ctx.user_id, UserNotification.read_at.is_(None))) or 0)  # fmt: skip
    return {"unread": unread, "items": [{"id": n.id, "title": n.title, "body": n.body, "link": n.link, "source": n.source, "read_at": n.read_at,
                                          "created_at": n.created_at} for n in rows]}  # fmt: skip


def mark_read(ctx: TenantContext, ids: list[uuid.UUID] | None) -> None:
    stmt = select(UserNotification).where(
        UserNotification.tenant_id == ctx.tenant_id,
        UserNotification.user_id == ctx.user_id,
        UserNotification.read_at.is_(None),
    )
    if ids:
        stmt = stmt.where(UserNotification.id.in_(ids))
    for n in ctx.db.scalars(stmt):
        n.read_at = now()
    ctx.db.commit()


def schedule_preview(s: dict[str, Any]) -> dict[str, Any]:
    errs = schedule.validate(s)
    return {"errors": errs, "next": [] if errs else schedule.preview(s, now(), 5)}
