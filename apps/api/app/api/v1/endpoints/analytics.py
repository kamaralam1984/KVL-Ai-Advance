# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/analytics/* — Phase 18 Analytics & Reports (ADR-1801)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.services.analytics import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}/analytics",
    tags=["analytics"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RangeIn(_Strict):
    days: Annotated[int, Field(ge=1, le=366)] | None = 30
    from_: Annotated[str, Field(alias="from", max_length=10)] | None = None
    to: Annotated[str, Field(max_length=10)] | None = None
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class DefinitionIn(_Strict):
    domain: Annotated[str, Field(max_length=20)]
    metrics: Annotated[
        list[Annotated[str, Field(max_length=40)]], Field(min_length=1, max_length=8)
    ]
    dimension: Annotated[str, Field(max_length=20)] | None = None
    filters: Annotated[dict[str, Annotated[str, Field(max_length=80)]], Field(max_length=6)] = {}
    range: RangeIn = RangeIn()
    timezone: Annotated[str, Field(max_length=64)] | None = None
    sort: Literal["dim", "value"] = "dim"
    chart: Literal["table", "bar", "line"] = "table"

    def as_def(self) -> dict[str, Any]:
        d = self.model_dump()
        d["range"] = self.range.model_dump(by_alias=True)
        return d


@router.get("/catalog")
def catalog(ctx: TenantContext = Depends(perm("analytics.view"))) -> dict[str, Any]:
    return svc.catalog(ctx)


@router.get("/dashboard")
def dashboard(days: Annotated[int, Query(ge=1, le=366)] = 30, timezone: Annotated[str | None, Query(max_length=64)] = None,
              direction: Literal["inbound", "outbound"] | None = None, channel: Annotated[str | None, Query(max_length=20)] = None,
              ctx: TenantContext = Depends(perm("analytics.view")), limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("analytics_query_user", str(ctx.user_id))
    f = {k: v for k, v in {"direction": direction, "channel": channel}.items() if v}
    return svc.dashboard(ctx, days, timezone, f)


class RunIn(_Strict):
    definition: DefinitionIn
    compare: bool = False


@router.post("/query")
def query(
    body: RunIn,
    ctx: TenantContext = Depends(perm("analytics.view", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("analytics_query_user", str(ctx.user_id))
    return svc.run_report(ctx, body.definition.as_def(), compare=body.compare)


class ReportIn(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str, Field(max_length=500)] | None = None
    folder: Annotated[str, Field(max_length=60)] | None = None
    visibility: Literal["private", "workspace"] = "private"
    definition: DefinitionIn


@router.get("/reports")
def reports(ctx: TenantContext = Depends(perm("analytics.view"))) -> dict[str, Any]:
    return {"items": svc.list_reports(ctx)}


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def create_report(
    body: ReportIn, ctx: TenantContext = Depends(perm("analytics.reports.manage", True))
) -> dict[str, Any]:
    return svc.save_report(ctx, None, {**body.model_dump(), "definition": body.definition.as_def()})


@router.put("/reports/{report_id}")
def update_report(
    report_id: uuid.UUID,
    body: ReportIn,
    ctx: TenantContext = Depends(perm("analytics.reports.manage", True)),
) -> dict[str, Any]:
    return svc.save_report(
        ctx, report_id, {**body.model_dump(), "definition": body.definition.as_def()}
    )


@router.get("/reports/{report_id}/run")
def run_report(
    report_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("analytics.view")),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("analytics_query_user", str(ctx.user_id))
    return svc.run_saved(ctx, report_id)


@router.delete("/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_report(
    report_id: uuid.UUID, ctx: TenantContext = Depends(perm("analytics.reports.manage", True))
) -> None:
    svc.archive_report(ctx, report_id)


class ExportIn(_Strict):
    definition: DefinitionIn
    format: Literal["csv", "json"] = "csv"
    report_id: uuid.UUID | None = None


@router.post("/exports", status_code=status.HTTP_201_CREATED)
def export(
    body: ExportIn,
    ctx: TenantContext = Depends(perm("analytics.export", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("analytics_export_user", str(ctx.user_id))
    return svc.create_export(ctx, body.definition.as_def(), body.format, body.report_id)


@router.get("/exports/{export_id}/download")
def download(
    export_id: uuid.UUID,
    token: Annotated[str, Query(max_length=64)],
    ctx: TenantContext = Depends(perm("analytics.view")),
) -> Response:
    content, media = svc.download(ctx, export_id, token)
    ext = "csv" if media == "text/csv" else "json"
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="kvl-report.{ext}"',
            "Cache-Control": "no-store",
        },
    )


class ScheduleIn(_Strict):
    schedule: dict[str, Any]
    recipients: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]
    channel: Literal["in_app", "email"] = "in_app"
    expires_at: datetime | None = None


@router.get("/schedules")
def schedules(ctx: TenantContext = Depends(perm("analytics.view"))) -> dict[str, Any]:
    return {"items": svc.schedules(ctx)}


@router.post("/reports/{report_id}/schedules", status_code=status.HTTP_201_CREATED)
def create_schedule(
    report_id: uuid.UUID,
    body: ScheduleIn,
    ctx: TenantContext = Depends(perm("analytics.schedule", True)),
) -> dict[str, Any]:
    return svc.save_schedule(ctx, report_id, body.model_dump())


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def disable_schedule(
    schedule_id: uuid.UUID, ctx: TenantContext = Depends(perm("analytics.schedule", True))
) -> None:
    svc.disable_schedule(ctx, schedule_id)


@router.get("/data-quality")
def data_quality(ctx: TenantContext = Depends(perm("analytics.data_quality"))) -> dict[str, Any]:
    return svc.data_quality(ctx, refresh=False)


@router.post("/data-quality/run")
def data_quality_run(
    ctx: TenantContext = Depends(perm("analytics.data_quality", True)),
) -> dict[str, Any]:
    return svc.data_quality(ctx, refresh=True)
