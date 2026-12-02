# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/workflows/* — Phase 17 Workflow Automation (ADR-1701), the
public signed inbound webhook /api/v1/hooks/workflows/{token}, and in-app notifications."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_workflows import EXECUTION_STATUSES
from app.db.session import get_db
from app.services.workflows import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}",
    tags=["workflows"],
    dependencies=[Depends(enforce_trusted_origin)],
)
hooks = APIRouter(prefix="/hooks/workflows", tags=["webhooks"])
IdemKey = Annotated[str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")]
Payload = Annotated[dict[str, Any], Field(max_length=50)]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.get("/workflows/catalog")
def catalog(ctx: TenantContext = Depends(perm("workflow.read"))) -> dict[str, Any]:
    return svc.catalog()


@router.get("/workflows")
def list_(status_: Annotated[Literal["draft", "published", "paused", "archived"] | None, Query(alias="status")] = None,
          q: Annotated[str | None, Query(max_length=60)] = None, ctx: TenantContext = Depends(perm("workflow.read"))) -> dict[str, Any]:  # fmt: skip
    return {"items": svc.list_workflows(ctx, status=status_, q=q)}


class CreateIn(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str, Field(max_length=500)] | None = None
    category: Literal[
        "crm",
        "calls",
        "campaigns",
        "callcenter",
        "intelligence",
        "tasks",
        "notifications",
        "scheduling",
        "integrations",
    ] = "crm"
    draft: dict[str, Any] | None = None


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
def create(
    body: CreateIn,
    ctx: TenantContext = Depends(perm("workflow.create", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("workflow_write_user", str(ctx.user_id))
    return svc.create(ctx, body.name, body.description, body.category, body.draft)


@router.get("/workflows/{workflow_id}")
def get(
    workflow_id: uuid.UUID, ctx: TenantContext = Depends(perm("workflow.read"))
) -> dict[str, Any]:
    return svc.get(ctx, workflow_id)


class DraftIn(_Strict):
    draft: dict[str, Any]
    revision: int
    name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None


@router.put("/workflows/{workflow_id}/draft")
def save_draft(workflow_id: uuid.UUID, body: DraftIn, ctx: TenantContext = Depends(perm("workflow.edit", True)),
               limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("workflow_write_user", str(ctx.user_id))
    return svc.save_draft(ctx, workflow_id, body.draft, body.revision, body.name, body.description)


class PublishIn(_Strict):
    revision: int = 0
    confirm_sensitive: bool = False
    from_version: uuid.UUID | None = None


@router.post("/workflows/{workflow_id}/publish")
def publish(
    workflow_id: uuid.UUID,
    body: PublishIn,
    ctx: TenantContext = Depends(perm("workflow.publish", True)),
) -> dict[str, Any]:
    return svc.publish(
        ctx,
        workflow_id,
        revision=body.revision,
        confirm_sensitive=body.confirm_sensitive,
        from_version=body.from_version,
    )


@router.post("/workflows/{workflow_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate(
    workflow_id: uuid.UUID, ctx: TenantContext = Depends(perm("workflow.create", True))
) -> dict[str, Any]:
    return svc.duplicate(ctx, workflow_id)


class TestIn(_Strict):
    payload: Payload = {}
    event_type: Annotated[str, Field(max_length=60)] | None = None


@router.post("/workflows/{workflow_id}/test")
def test(workflow_id: uuid.UUID, body: TestIn, ctx: TenantContext = Depends(perm("workflow.test", True)),
         limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("workflow_run_user", str(ctx.user_id))
    return svc.test_run(ctx, workflow_id, body.payload, body.event_type)


class RunIn(_Strict):
    payload: Payload = {}
    idempotency_key: IdemKey
    reason: Annotated[str, Field(max_length=300)] | None = None


@router.post("/workflows/{workflow_id}/run", status_code=status.HTTP_202_ACCEPTED)
def run(workflow_id: uuid.UUID, body: RunIn, ctx: TenantContext = Depends(perm("workflow.execute_manual", True)),
        limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("workflow_run_user", str(ctx.user_id))
    return svc.run_manual(ctx, workflow_id, body.payload, body.idempotency_key, body.reason)


@router.post("/workflows/{workflow_id}/webhook")
def webhook(
    workflow_id: uuid.UUID, ctx: TenantContext = Depends(perm("workflow.manage_webhooks", True))
) -> dict[str, Any]:
    return svc.create_webhook(ctx, workflow_id)


class SchedulePreviewIn(_Strict):
    schedule: dict[str, Any]


@router.post("/workflows/schedule-preview")
def schedule_preview(
    body: SchedulePreviewIn, ctx: TenantContext = Depends(perm("workflow.read", True))
) -> dict[str, Any]:
    return svc.schedule_preview(body.schedule)


@router.post("/workflows/{workflow_id}/{action}")
def state(
    workflow_id: uuid.UUID,
    action: Literal["pause", "resume", "archive"],
    ctx: TenantContext = Depends(perm("workflow.read", True)),
) -> dict[str, Any]:
    return svc.set_state(ctx, workflow_id, action)


# ------------------------------------------------------------------ executions


@router.get("/workflow-executions")
def executions(workflow_id: uuid.UUID | None = None, status_: Annotated[Literal[EXECUTION_STATUSES] | None, Query(alias="status")] = None,  # type: ignore[valid-type]
               offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 50,
               ctx: TenantContext = Depends(perm("workflow.view_logs"))) -> dict[str, Any]:  # fmt: skip
    return svc.executions(ctx, workflow_id=workflow_id, status=status_, offset=offset, limit=limit)


@router.get("/workflow-executions/metrics")
def metrics(
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    ctx: TenantContext = Depends(perm("workflow.view_logs")),
) -> dict[str, Any]:
    return svc.metrics(ctx, days)


@router.get("/workflow-executions/export.csv")
def export(
    days: Annotated[int, Query(ge=1, le=90)] = 30,
    ctx: TenantContext = Depends(perm("workflow.export_logs")),
) -> Response:
    return Response(content=svc.export_logs(ctx, days), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="workflow-executions.csv"', "Cache-Control": "no-store"})  # fmt: skip


@router.get("/workflow-executions/{execution_id}")
def execution(
    execution_id: uuid.UUID, ctx: TenantContext = Depends(perm("workflow.view_logs"))
) -> dict[str, Any]:
    return svc.execution(ctx, execution_id)


class ReasonIn(_Strict):
    reason: Annotated[str, Field(min_length=3, max_length=300)]


@router.post("/workflow-executions/{execution_id}/cancel")
def cancel(
    execution_id: uuid.UUID,
    body: ReasonIn,
    ctx: TenantContext = Depends(perm("workflow.cancel_execution", True)),
) -> dict[str, Any]:
    return svc.cancel(ctx, execution_id, body.reason)


@router.post("/workflow-executions/{execution_id}/replay")
def replay(
    execution_id: uuid.UUID,
    body: ReasonIn,
    ctx: TenantContext = Depends(perm("workflow.replay_step", True)),
) -> dict[str, Any]:
    return svc.replay(ctx, execution_id, body.reason)


# ------------------------------------------------------------------ approvals, endpoints, notifications


@router.get("/workflow-approvals")
def approvals(status_: Annotated[Literal["pending", "approved", "rejected", "expired", "cancelled"] | None, Query(alias="status")] = "pending",
              ctx: TenantContext = Depends(perm("workflow.read"))) -> dict[str, Any]:  # fmt: skip
    return {"items": svc.approvals(ctx, status_)}


class DecideIn(_Strict):
    approve: bool
    reason: Annotated[str, Field(max_length=500)] | None = None


@router.post("/workflow-approvals/{approval_id}/decide")
def decide(
    approval_id: uuid.UUID,
    body: DecideIn,
    ctx: TenantContext = Depends(perm("workflow.approve", True)),
) -> dict[str, Any]:
    return svc.decide(ctx, approval_id, body.approve, body.reason)


@router.get("/workflow-endpoints")
def endpoints(ctx: TenantContext = Depends(perm("workflow.read"))) -> dict[str, Any]:
    return {"items": svc.endpoints(ctx)}


class EndpointIn(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    url: Annotated[str, Field(min_length=10, max_length=500)]


@router.post("/workflow-endpoints", status_code=status.HTTP_201_CREATED)
def create_endpoint(
    body: EndpointIn, ctx: TenantContext = Depends(perm("workflow.manage_secrets", True))
) -> dict[str, Any]:
    return svc.create_endpoint(ctx, body.name, body.url)


@router.delete("/workflow-endpoints/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_endpoint(
    endpoint_id: uuid.UUID, ctx: TenantContext = Depends(perm("workflow.manage_secrets", True))
) -> None:
    svc.delete_endpoint(ctx, endpoint_id)


@router.get("/notifications")
def notifications(
    unread: bool = False, ctx: TenantContext = Depends(perm("tenant.read"))
) -> dict[str, Any]:
    return svc.notifications(ctx, unread)


class ReadIn(_Strict):
    ids: Annotated[list[uuid.UUID], Field(max_length=100)] | None = None


@router.post("/notifications/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(body: ReadIn, ctx: TenantContext = Depends(perm("tenant.read", True))) -> None:
    svc.mark_read(ctx, body.ids)


# ------------------------------------------------------------------ public inbound webhook


@hooks.post("/{token}")
async def receive(token: Annotated[str, Field(max_length=64)], request: Request, db: Any = Depends(get_db),
                  limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    """No session/CSRF: authenticity is the HMAC signature over timestamp + body."""
    from fastapi.concurrency import run_in_threadpool

    if len(token) > 64:
        from app.core.errors import NotFoundError

        raise NotFoundError("Unknown webhook.", code="not_found")
    limiter.hit("workflow_webhook_token", token[:16])
    body = await request.body()
    return await run_in_threadpool(
        svc.receive_webhook, db, token, body, {k.lower(): v for k, v in request.headers.items()}
    )
