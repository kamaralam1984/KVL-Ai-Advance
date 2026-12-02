"""/api/v1/tenants/{tenant_id}/dashboard/* — Control Center (Phase 4).

All routes require an active membership with `dashboard.read` (Phase 3 context);
data is tenant-scoped by both the query filter and row-level security.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool

from app.core.auth import enforce_trusted_origin
from app.core.tenancy import TenantContext, require_tenant_permission
from app.schemas.dashboard import (
    ActivityResponse,
    ChartBucket,
    ChartResponse,
    FeedItemOut,
    HealthItemOut,
    LiveCallOut,
    LiveCallsResponse,
    MetricOut,
    OverviewResponse,
    PeriodOut,
    SystemHealthResponse,
    UnavailableWidget,
)
from app.services import dashboard_service as svc
from app.services.telephony.adapters.twilio import mask_e164

router = APIRouter(
    prefix="/tenants/{tenant_id}/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(enforce_trusted_origin)],
)
RangeParam = Annotated[Literal["today", "7d", "30d"], Query()]
reader = require_tenant_permission("dashboard.read")


def _period_out(p: svc.Period) -> PeriodOut:
    return PeriodOut(
        range=p.range,
        timezone=p.timezone,
        start=p.start,
        end=p.end,
        previous_start=p.previous_start,
        previous_end=p.previous_end,
        granularity=p.granularity,
    )


@router.get("/overview", response_model=OverviewResponse)
def overview(range: RangeParam = "today", ctx: TenantContext = Depends(reader)) -> OverviewResponse:
    period = svc.period_for(svc.tenant_zone(ctx), range)
    return OverviewResponse(
        tenant_id=ctx.tenant_id,
        generated_at=datetime.now(UTC),
        definitions_version=svc.METRIC_DEFINITIONS_VERSION,
        period=_period_out(period),
        kpis=[MetricOut(**m.__dict__) for m in svc.kpis(ctx, period)],
    )


@router.get("/chart", response_model=ChartResponse)
def chart(
    range: RangeParam = "7d",
    series: Annotated[Literal["workspace_activity", "calls"], Query()] = "workspace_activity",
    ctx: TenantContext = Depends(reader),
) -> ChartResponse:
    period = svc.period_for(svc.tenant_zone(ctx), range)
    now = datetime.now(UTC)
    if series == "calls":
        if not ctx.can("telephony.calls.view"):
            return ChartResponse(
                series="calls",
                available=False,
                available_in_phase=None,
                period=_period_out(period),
                buckets=[],
                total=0,
                generated_at=now,
            )
        calls = svc.calls_chart(ctx, period)
        return ChartResponse(
            series="calls",
            available=True,
            period=_period_out(period),
            buckets=[ChartBucket(start=s, count=c) for s, c in calls],
            total=sum(c for _, c in calls),
            generated_at=now,
        )
    buckets = svc.activity_chart(ctx, period)
    return ChartResponse(
        series="workspace_activity",
        available=True,
        period=_period_out(period),
        buckets=[ChartBucket(start=s, count=c) for s, c in buckets],
        total=sum(c for _, c in buckets),
        generated_at=now,
    )


@router.get("/system-health", response_model=SystemHealthResponse)
async def system_health(ctx: TenantContext = Depends(reader)) -> SystemHealthResponse:
    items = await run_in_threadpool(svc.system_health)
    # Platform items are tenant-safe; the telephony item is this workspace's own provider state.
    tel = await run_in_threadpool(svc.telephony_health, ctx)
    idx = next((i for i, it in enumerate(items) if it.key == "email"), len(items) - 1) + 1
    items.insert(idx, tel)
    return SystemHealthResponse(
        overall=svc.overall_status(items),
        generated_at=datetime.now(UTC),
        items=[HealthItemOut(**i.__dict__) for i in items],
    )


@router.get("/activity", response_model=ActivityResponse)
def activity(
    ctx: TenantContext = Depends(reader),
    limit: Annotated[int, Query(ge=1, le=50)] = 15,
    before: datetime | None = None,
) -> ActivityResponse:
    items, next_before = svc.activity_feed(ctx, limit=limit, before=before)
    return ActivityResponse(
        items=[FeedItemOut(**i.__dict__) for i in items],
        next_before=next_before,
        generated_at=datetime.now(UTC),
    )


@router.get("/live-calls", response_model=LiveCallsResponse)
def live_calls(ctx: TenantContext = Depends(reader)) -> LiveCallsResponse:
    now = datetime.now(UTC)
    if not ctx.can("telephony.calls.view"):
        return LiveCallsResponse(
            status="restricted", reason="Requires permission to view calls.", generated_at=now
        )
    return LiveCallsResponse(
        items=[
            LiveCallOut(
                id=c.id,
                status=c.normalized_status,
                direction=c.direction,
                destination_masked=mask_e164(c.destination) or "",
                source_type=c.source_type,
                created_at=c.created_at,
                answered_at=c.answered_at,
            )
            for c in svc.live_calls(ctx)
        ],
        generated_at=now,
    )


@router.get("/campaigns", response_model=UnavailableWidget)
def campaigns(ctx: TenantContext = Depends(reader)) -> UnavailableWidget:
    del ctx
    return UnavailableWidget(
        reason="Campaigns are not available yet. Running campaigns and their progress appear here.",
        available_in_phase=13,
        generated_at=datetime.now(UTC),
    )
