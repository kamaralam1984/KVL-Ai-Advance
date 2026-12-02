# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/... — Phase 14 Auto Dialing Engine (ADR-1401).

Preview (dry run, never dials), idempotent start, live controls, the execution read
model (runs, summary, events, jobs, attempts), dialing limits, the workspace emergency
stop and provider route readiness. Provider callbacks are the existing Phase 6 signed
webhooks (`/api/v1/webhooks/telephony/{provider_key}/{provider_id}`), not duplicated here.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_execution import CallAttempt, ExecutionEvent, ExecutionJob, ExecutionRun
from app.services.campaigns import service as camp
from app.services.execution import limits as lim
from app.services.execution import policy as pol
from app.services.execution import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}",
    tags=["execution"],
    dependencies=[Depends(enforce_trusted_origin)],
)
Mode = Literal["sequential", "parallel", "sandbox"]
IdemKey = Annotated[str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")]
Reason = Annotated[str, Field(max_length=300)]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreviewIn(_Strict):
    provider_id: uuid.UUID | None = None
    from_number_id: uuid.UUID | None = None
    mode: Mode | None = None
    max_concurrency: Annotated[int, Field(ge=1, le=50)] | None = None


class StartIn(_Strict):
    provider_id: uuid.UUID
    from_number_id: uuid.UUID
    mode: Mode
    max_concurrency: Annotated[int, Field(ge=1, le=50)] = 1
    max_duration_hours: Annotated[int, Field(ge=1, le=72)] = 8
    idempotency_key: IdemKey
    confirm: Literal[True]
    acknowledge_warnings: bool = False


class ControlIn(_Strict):
    reason: Reason | None = None
    active_calls: Literal["let_finish", "hang_up"] = "let_finish"


class EmergencyIn(_Strict):
    reason: Reason | None = None
    confirm: Literal[True]


class LimitsIn(_Strict):
    version: Annotated[int, Field(ge=0)]
    max_concurrent_calls: Annotated[int, Field(ge=1, le=50)] | None = None
    provider_max_concurrency: Annotated[int, Field(ge=1, le=50)] | None = None
    dispatch_per_minute: Annotated[int, Field(ge=1, le=60)] | None = None
    sandbox_destinations: (
        Annotated[list[Annotated[str, Field(max_length=20)]], Field(max_length=20)] | None
    ) = None


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


# ------------------------------------------------------------------ execution (14.1 / 14.7)


@router.post("/campaigns/{campaign_id}/execution/preview")
def preview(campaign_id: uuid.UUID, body: PreviewIn, ctx: TenantContext = Depends(perm("campaigns.execution.view", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_preview_user", str(ctx.user_id))
    return svc.preview(ctx, campaign_id, provider_id=body.provider_id, from_number_id=body.from_number_id, mode=body.mode,
                       max_concurrency=body.max_concurrency)  # fmt: skip


@router.post("/campaigns/{campaign_id}/execution/start", status_code=status.HTTP_201_CREATED)
def start(campaign_id: uuid.UUID, body: StartIn, response: Response, ctx: TenantContext = Depends(perm("campaigns.execute", True)),
          limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_start_tenant", str(ctx.tenant_id))
    run, created = svc.start(ctx, campaign_id, provider_id=body.provider_id, from_number_id=body.from_number_id, mode=body.mode,
                             max_concurrency=body.max_concurrency, max_duration_hours=body.max_duration_hours,
                             idempotency_key=body.idempotency_key, acknowledge_warnings=body.acknowledge_warnings)  # fmt: skip
    if not created:
        response.status_code = status.HTTP_200_OK
    return {"run": svc.run_out(ctx, run), "created": created}


@router.get("/campaigns/{campaign_id}/execution")
def console(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.execution.view"))
) -> dict[str, Any]:
    return svc.console(ctx, campaign_id)


@router.get("/campaigns/{campaign_id}/execution/summary")
def summary(
    campaign_id: uuid.UUID,
    run_id: uuid.UUID | None = None,
    ctx: TenantContext = Depends(perm("campaigns.execution.view")),
) -> dict[str, Any]:
    run = svc.get_run(ctx, campaign_id, run_id)
    return {"run_id": str(run.id), "status": run.status, **svc.summary(ctx, run)}


def _control(action: str):  # type: ignore[no-untyped-def]
    def handler(campaign_id: uuid.UUID, body: ControlIn, ctx: TenantContext = Depends(perm("campaigns.execution.view", True)),
                limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
        limiter.hit("execution_control_user", str(ctx.user_id))
        run = svc.control(
            ctx, campaign_id, action, reason=body.reason, active_calls=body.active_calls
        )
        return {"run": svc.run_out(ctx, run)}

    handler.__name__ = f"execution_{action}"
    return handler


for _action in ("pause", "resume", "drain", "cancel"):
    router.add_api_route(
        f"/campaigns/{{campaign_id}}/execution/{_action}",
        _control(_action),
        methods=["POST"],
        name=f"execution_{_action}",
    )


@router.post("/campaigns/{campaign_id}/execution/emergency-stop")
def emergency_stop(campaign_id: uuid.UUID, body: EmergencyIn, ctx: TenantContext = Depends(perm("campaigns.emergency_stop", True)),
                   limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    run = svc.control(
        ctx, campaign_id, "emergency_stop", reason=body.reason, active_calls="hang_up"
    )
    return {"run": svc.run_out(ctx, run)}


@router.get("/campaigns/{campaign_id}/execution/events")
def events(campaign_id: uuid.UUID, run_id: uuid.UUID | None = None, level: Literal["info", "warning", "error"] | None = None,
           limit: Annotated[int, Query(ge=1, le=200)] = 50, before: datetime | None = None,
           ctx: TenantContext = Depends(perm("campaigns.execution.view"))) -> dict[str, Any]:  # fmt: skip
    run = svc.get_run(ctx, campaign_id, run_id)
    stmt = select(ExecutionEvent).where(
        ExecutionEvent.tenant_id == ctx.tenant_id, ExecutionEvent.run_id == run.id
    )
    if level:
        stmt = stmt.where(ExecutionEvent.level == level)
    if before:
        stmt = stmt.where(ExecutionEvent.occurred_at < before)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(ExecutionEvent.occurred_at.desc(), ExecutionEvent.id).limit(limit)
        )
    )
    return {"run_id": str(run.id), "items": [{"id": str(e.id), "type": e.event_type, "level": e.level, "at": e.occurred_at.isoformat(),
                                              "job_id": str(e.job_id) if e.job_id else None, "attempt_id": str(e.attempt_id) if e.attempt_id else None,
                                              "actor": str(e.actor_id) if e.actor_id else None, "data": e.safe_metadata} for e in rows],
            "next_before": rows[-1].occurred_at.isoformat() if len(rows) == limit else None}  # fmt: skip


@router.get("/campaigns/{campaign_id}/execution/limits")
def campaign_limits(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.execution.view"))
) -> dict[str, Any]:
    camp.get(ctx, campaign_id)
    run = svc.latest_run(ctx, campaign_id)
    return {"workspace": lim.effective(ctx.db, ctx.tenant_id), "run": {"max_concurrency": run.max_concurrency, "snapshot": run.limit_snapshot,
                                                                         "deadline_at": _iso(run.deadline_at)} if run else None}  # fmt: skip


# ------------------------------------------------------------------ jobs and attempts


@router.get("/campaigns/{campaign_id}/jobs")
def jobs(campaign_id: uuid.UUID, run_id: uuid.UUID | None = None, status_: Annotated[str | None, Query(alias="status", max_length=20)] = None,
         limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
         ctx: TenantContext = Depends(perm("campaigns.execution.view"))) -> dict[str, Any]:  # fmt: skip
    run = svc.get_run(ctx, campaign_id, run_id)
    stmt = select(ExecutionJob).where(
        ExecutionJob.tenant_id == ctx.tenant_id, ExecutionJob.run_id == run.id
    )
    groups = {"open": pol.JOB_OPEN, "active": pol.JOB_ACTIVE, "final": pol.JOB_FINAL}
    if status_:
        stmt = stmt.where(ExecutionJob.status.in_(groups.get(status_, (status_,))))
    rows = list(
        ctx.db.scalars(
            stmt.order_by(ExecutionJob.priority, ExecutionJob.position)
            .offset(offset)
            .limit(limit + 1)
        )
    )
    return {
        "run_id": str(run.id),
        "items": [svc.job_out(ctx, j) for j in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@router.get("/campaigns/{campaign_id}/jobs/{job_id}")
def job(
    campaign_id: uuid.UUID,
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("campaigns.execution.view")),
) -> dict[str, Any]:
    j = svc.get_job(ctx, campaign_id, job_id)
    attempts = ctx.db.scalars(
        select(CallAttempt)
        .where(CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.job_id == j.id)
        .order_by(CallAttempt.attempt_number)
    )
    return {**svc.job_out(ctx, j), "attempts": [svc.attempt_out(ctx, a, j) for a in attempts]}


@router.post("/campaigns/{campaign_id}/jobs/{job_id}/cancel")
def cancel_job(campaign_id: uuid.UUID, job_id: uuid.UUID, body: ControlIn, ctx: TenantContext = Depends(perm("campaigns.execute", True)),
               limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    return svc.job_out(ctx, svc.cancel_job(ctx, campaign_id, job_id, body.reason))


@router.get("/campaigns/{campaign_id}/attempts")
def attempts(campaign_id: uuid.UUID, run_id: uuid.UUID | None = None, status_: Annotated[str | None, Query(alias="status", max_length=20)] = None,
             limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
             ctx: TenantContext = Depends(perm("campaigns.execution.view"))) -> dict[str, Any]:  # fmt: skip
    run = svc.get_run(ctx, campaign_id, run_id)
    stmt = select(CallAttempt).where(
        CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.run_id == run.id
    )
    if status_ == "active":
        stmt = stmt.where(CallAttempt.status.in_(pol.ATTEMPT_ACTIVE))
    elif status_:
        stmt = stmt.where(CallAttempt.status == status_)
    rows = list(
        ctx.db.scalars(stmt.order_by(CallAttempt.created_at.desc()).offset(offset).limit(limit + 1))
    )
    jobs_ = {
        j.id: j
        for j in ctx.db.scalars(
            select(ExecutionJob).where(
                ExecutionJob.tenant_id == ctx.tenant_id,
                ExecutionJob.id.in_([a.job_id for a in rows]),
            )
        )
    }
    return {
        "run_id": str(run.id),
        "items": [svc.attempt_out(ctx, a, jobs_.get(a.job_id)) for a in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@router.get("/attempts/{attempt_id}")
def attempt(
    attempt_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.execution.view"))
) -> dict[str, Any]:
    a = svc.get_attempt(ctx, attempt_id)
    return svc.attempt_out(ctx, a, ctx.db.get(ExecutionJob, a.job_id))


@router.post("/attempts/{attempt_id}/terminate")
def terminate(attempt_id: uuid.UUID, body: ControlIn, ctx: TenantContext = Depends(perm("campaigns.execute", True)),
              limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    a = svc.terminate_attempt(ctx, attempt_id, body.reason)
    return svc.attempt_out(ctx, a, ctx.db.get(ExecutionJob, a.job_id))


# ------------------------------------------------------------------ workspace (limits, stop, providers)


@router.get("/execution/limits")
def get_limits(ctx: TenantContext = Depends(perm("campaigns.execution.view"))) -> dict[str, Any]:
    data = lim.effective(ctx.db, ctx.tenant_id)
    if not ctx.can("crm.leads.contact_details"):
        from app.services.crm.normalize import mask_phone

        data["sandbox_destinations"] = [mask_phone(x) for x in data["sandbox_destinations"]]
    live = ctx.db.scalars(
        select(ExecutionRun).where(
            ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.status.in_(pol.RUN_LIVE)
        )
    )
    data["live_runs"] = [
        {"id": str(r.id), "campaign_id": str(r.campaign_id), "status": r.status} for r in live
    ]
    data["bounds"] = lim.BOUNDS
    return data


@router.put("/execution/limits")
def put_limits(body: LimitsIn, ctx: TenantContext = Depends(perm("campaigns.execution.limits", True)),
               limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    return lim.save(ctx, body.model_dump(exclude={"version"}, exclude_none=True), body.version)


@router.post("/execution/emergency-stop")
def workspace_stop(body: EmergencyIn, ctx: TenantContext = Depends(perm("campaigns.emergency_stop", True)),
                   limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    return svc.workspace_emergency(ctx, active=True, reason=body.reason)


@router.post("/execution/emergency-stop/clear")
def workspace_clear(body: EmergencyIn, ctx: TenantContext = Depends(perm("campaigns.execution.limits", True)),
                    limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("execution_control_user", str(ctx.user_id))
    return svc.workspace_emergency(ctx, active=False, reason=body.reason)


@router.get("/execution/providers")
def providers(ctx: TenantContext = Depends(perm("campaigns.execution.view"))) -> dict[str, Any]:
    """Provider capability/health registry as the dialer sees it (spec §8). Telephony
    configuration itself stays on the Phase 6 telephony endpoints."""
    return {
        "items": svc.providers(ctx),
        "required_capabilities": list(svc.REQUIRED_CAPS),
        "modes": svc.MODES,
    }
