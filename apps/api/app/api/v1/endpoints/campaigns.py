# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/campaigns/* — Phase 13 Campaign Management (ADR-1301).

Configuration, audience, schedule, approval and lifecycle only. No route here places a
call: execution (the Phase 14 auto dialer) lives in endpoints/execution.py.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_campaigns import (
    CAMPAIGN_TYPES,
    Campaign,
    CampaignActivity,
    CampaignApproval,
    CampaignAudienceSnapshot,
    CampaignTemplate,
    CampaignVersion,
)
from app.services.campaigns import audience as aud
from app.services.campaigns import service as svc
from app.services.campaigns.schema import FIXED_SAFETY, CampaignConfig
from app.services.crm.normalize import mask_phone
from app.services.tenant_audit import record_tenant_event

router = APIRouter(
    prefix="/tenants/{tenant_id}",
    tags=["campaigns"],
    dependencies=[Depends(enforce_trusted_origin)],
)
CampaignType = Literal["ai_outbound", "human_assisted", "hybrid", "follow_up", "survey", "reminder"]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _row(ctx: TenantContext, c: Campaign) -> dict[str, Any]:
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    agent = (c.configuration.get("agent") or {}) if c.configuration else {}
    binding = ((c.last_validation or {}).get("binding") or {}) if c.last_validation else {}
    sch = c.configuration.get("schedule") or {}
    return {"id": str(c.id), "name": c.name, "description": c.description, "campaign_type": c.campaign_type, "objective": c.objective,
            "tags": c.tags, "status": c.status, "revision": c.revision, "owner_id": str(c.owner_id) if c.owner_id else None,
            "agent_id": agent.get("agent_id"), "agent_version_id": agent.get("version_id"), "agent_name": binding.get("agent_name"),
            "agent_version": binding.get("version_number"), "audience_total": snap.summary.get("total") if snap else None,
            "audience_eligible": snap.summary.get("eligible") if snap else None, "timezone": sch.get("timezone"),
            "start_date": sch.get("start_date"), "validation_status": (c.last_validation or {}).get("status"),
            "approved": c.approved_version_id is not None, "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat()}  # fmt: skip


def _detail(ctx: TenantContext, c: Campaign) -> dict[str, Any]:
    ctx.db.refresh(c)
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    v = ctx.db.get(CampaignVersion, c.current_version_id) if c.current_version_id else None
    return {**_row(ctx, c), "external_ref": c.external_ref, "configuration": c.configuration, "last_validation": c.last_validation,
            "current_version": {"id": str(v.id), "version_number": v.version_number, "matches_configuration": v.config_hash == svc._config_hash(c)} if v else None,
            "approved_version_id": str(c.approved_version_id) if c.approved_version_id else None,
            "audience": {"snapshot_id": str(snap.id), "version_number": snap.version_number, "created_at": snap.created_at.isoformat(),
                         "summary": snap.summary, "source": snap.source_config, "hash": snap.snapshot_hash} if snap else None,
            "allowed_actions": [a for a, m in svc.TRANSITIONS.items() if c.status in m and ctx.can(svc.ACTION_PERMISSION[a])],
            "editable": c.status in svc.EDITABLE, "safety": list(FIXED_SAFETY), "execution": svc.EXECUTION_STATUS}  # fmt: skip


# ------------------------------------------------------------------ overview & list


@router.get("/campaigns/overview")
def overview(ctx: TenantContext = Depends(perm("campaigns.view"))) -> dict[str, Any]:
    counts = dict(
        ctx.db.execute(
            select(Campaign.status, func.count())
            .where(Campaign.tenant_id == ctx.tenant_id)
            .group_by(Campaign.status)
        ).all()
    )
    validation: dict[str, int] = {}
    eligible = excluded = 0
    for c in ctx.db.scalars(
        select(Campaign).where(Campaign.tenant_id == ctx.tenant_id, Campaign.status != "archived")
    ):
        st = (c.last_validation or {}).get("status") or "not_validated"
        validation[st] = validation.get(st, 0) + 1
        if c.audience_snapshot_id:
            snap = ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
            if snap:
                eligible += int(snap.summary.get("eligible", 0))
                excluded += int(snap.summary.get("excluded", 0))
    recent = ctx.db.execute(select(CampaignActivity, Campaign.name).join(Campaign, Campaign.id == CampaignActivity.campaign_id)
                            .where(CampaignActivity.tenant_id == ctx.tenant_id).order_by(CampaignActivity.created_at.desc()).limit(10)).all()  # fmt: skip
    return {"total": sum(int(v) for v in counts.values()), "by_status": {k: int(v) for k, v in counts.items()}, "validation": validation,
            "audience": {"eligible": eligible, "excluded": excluded},
            "recent": [{"campaign_id": str(a.campaign_id), "campaign": name, "action": a.action, "from": a.from_status, "to": a.to_status,
                        "at": a.created_at.isoformat()} for a, name in recent],
            "execution": svc.EXECUTION_STATUS}  # fmt: skip


@router.get("/campaigns")
def list_campaigns(
    ctx: TenantContext = Depends(perm("campaigns.view")),
    status_: Annotated[str | None, Query(alias="status", max_length=24)] = None,
    campaign_type: Annotated[str | None, Query(alias="type", max_length=24)] = None,
    agent_id: Annotated[str | None, Query(max_length=40)] = None,
    tag: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> list[dict[str, Any]]:
    stmt = select(Campaign).where(Campaign.tenant_id == ctx.tenant_id)
    stmt = (
        stmt.where(Campaign.status == status_)
        if status_
        else stmt.where(Campaign.status != "archived")
    )
    if campaign_type:
        stmt = stmt.where(Campaign.campaign_type == campaign_type)
    if agent_id:
        stmt = stmt.where(Campaign.configuration["agent"]["agent_id"].astext == agent_id)
    if tag:
        stmt = stmt.where(Campaign.tags.contains([tag.lower()]))
    if q:
        stmt = stmt.where(
            Campaign.name.ilike(f"%{q.strip()}%") | Campaign.description.ilike(f"%{q.strip()}%")
        )
    return [
        _row(ctx, c) for c in ctx.db.scalars(stmt.order_by(Campaign.updated_at.desc()).limit(200))
    ]


class CreateIn(_Strict):
    name: Annotated[str, Field(min_length=3, max_length=120)]
    campaign_type: CampaignType = "ai_outbound"
    description: Annotated[str, Field(max_length=1000)] | None = None
    objective: Annotated[str, Field(max_length=500)] = ""
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] = []
    external_ref: Annotated[str, Field(max_length=120)] | None = None
    configuration: dict[str, Any] | None = None


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
def create_campaign(
    body: CreateIn, ctx: TenantContext = Depends(perm("campaigns.manage", True))
) -> dict[str, Any]:
    return _detail(ctx, svc.create(ctx, **body.model_dump()))


@router.get("/campaigns/catalog")
def catalog(ctx: TenantContext = Depends(perm("campaigns.view"))) -> dict[str, Any]:
    from app.db.models_dialer import DISPOSITION_CODES

    return {"types": list(CAMPAIGN_TYPES), "dispositions": list(DISPOSITION_CODES), "defaults": CampaignConfig().model_dump(mode="json"),
            "safety": list(FIXED_SAFETY), "platform_hours": {"earliest": "08:00", "latest": "21:00"}}  # fmt: skip


@router.get("/campaigns/{campaign_id}")
def get_campaign(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    return _detail(ctx, svc.get(ctx, campaign_id))


class UpdateIn(_Strict):
    revision: int
    confirm_invalidate: bool = False
    name: Annotated[str, Field(min_length=3, max_length=120)] | None = None
    campaign_type: CampaignType | None = None
    description: Annotated[str, Field(max_length=1000)] | None = None
    objective: Annotated[str, Field(max_length=500)] | None = None
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] | None = None
    external_ref: Annotated[str, Field(max_length=120)] | None = None
    configuration: dict[str, Any] | None = None


@router.patch("/campaigns/{campaign_id}")
def update_campaign(
    campaign_id: uuid.UUID,
    body: UpdateIn,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    data = body.model_dump()
    return _detail(
        ctx,
        svc.update(
            ctx,
            campaign_id,
            revision=data.pop("revision"),
            confirm_invalidate=data.pop("confirm_invalidate"),
            **data,
        ),
    )


class NameIn(_Strict):
    name: Annotated[str, Field(min_length=3, max_length=120)]


@router.post("/campaigns/{campaign_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate(
    campaign_id: uuid.UUID,
    body: NameIn,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    return _detail(ctx, svc.duplicate(ctx, campaign_id, body.name))


@router.post("/campaigns/{campaign_id}/validate")
def validate(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.manage", True))
) -> dict[str, Any]:
    return _detail(ctx, svc.validate(ctx, campaign_id))


@router.get("/campaigns/{campaign_id}/readiness")
def readiness(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    """Live readiness check (nothing is stored)."""
    report, extra = svc.readiness(ctx, svc.get(ctx, campaign_id))
    return {**report.as_dict(), **extra}


class ActionIn(_Strict):
    comment: Annotated[str, Field(max_length=1000)] | None = None
    acknowledge_warnings: bool = False


def _act(action: str):  # type: ignore[no-untyped-def]
    def handler(
        campaign_id: uuid.UUID,
        body: ActionIn,
        ctx: TenantContext = Depends(perm("campaigns.view", True)),
    ) -> dict[str, Any]:
        return _detail(
            ctx,
            svc.transition(
                ctx,
                campaign_id,
                action,
                comment=body.comment,
                acknowledge_warnings=body.acknowledge_warnings,
            ),
        )

    return handler


for _action, _path in (("submit", "submit-approval"), ("approve", "approve"), ("reject", "reject"), ("schedule", "schedule"),
                       ("pause", "pause"), ("resume", "resume"), ("cancel", "cancel"), ("archive", "archive")):  # fmt: skip
    router.add_api_route(
        f"/campaigns/{{campaign_id}}/{_path}",
        _act(_action),
        methods=["POST"],
        name=f"campaign_{_action}",
    )


@router.get("/campaigns/{campaign_id}/activity")
def activity(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> list[dict[str, Any]]:
    c = svc.get(ctx, campaign_id)
    rows = ctx.db.scalars(select(CampaignActivity).where(CampaignActivity.campaign_id == c.id, CampaignActivity.tenant_id == ctx.tenant_id)
                          .order_by(CampaignActivity.created_at.desc()).limit(200))  # fmt: skip
    return [{"action": a.action, "from": a.from_status, "to": a.to_status, "actor_id": str(a.actor_id) if a.actor_id else None,
             "meta": a.safe_metadata, "at": a.created_at.isoformat()} for a in rows]  # fmt: skip


@router.get("/campaigns/{campaign_id}/approvals")
def approvals(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> list[dict[str, Any]]:
    c = svc.get(ctx, campaign_id)
    rows = ctx.db.scalars(select(CampaignApproval).where(CampaignApproval.campaign_id == c.id, CampaignApproval.tenant_id == ctx.tenant_id)
                          .order_by(CampaignApproval.created_at.desc()))  # fmt: skip
    return [{"decision": a.decision, "version_id": str(a.version_id) if a.version_id else None, "actor_id": str(a.actor_id) if a.actor_id else None,
             "comment": a.comment, "details": a.details, "at": a.created_at.isoformat()} for a in rows]  # fmt: skip


@router.get("/campaigns/{campaign_id}/versions")
def versions(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> list[dict[str, Any]]:
    c = svc.get(ctx, campaign_id)
    rows = ctx.db.scalars(select(CampaignVersion).where(CampaignVersion.campaign_id == c.id, CampaignVersion.tenant_id == ctx.tenant_id)
                          .order_by(CampaignVersion.version_number.desc()))  # fmt: skip
    return [{"id": str(v.id), "version_number": v.version_number, "validation_status": v.validation.get("status"), "config_hash": v.config_hash,
             "approved": v.id == c.approved_version_id, "created_at": v.created_at.isoformat(), "snapshot": v.snapshot} for v in rows]  # fmt: skip


@router.get("/campaigns/{campaign_id}/schedule/preview")
def schedule_preview(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    return svc.schedule_preview(ctx, svc.get(ctx, campaign_id))


@router.get("/campaigns/{campaign_id}/execution-status")
def execution_status(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    svc.get(ctx, campaign_id)
    return svc.EXECUTION_STATUS


@router.get("/campaigns/{campaign_id}/execution-contract")
def execution_contract(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    return svc.execution_contract(ctx, svc.get(ctx, campaign_id))


# ------------------------------------------------------------------ audience


class SnapshotIn(_Strict):
    confirm_invalidate: bool = False


@router.post("/campaigns/{campaign_id}/audience/snapshot")
def audience_snapshot(
    campaign_id: uuid.UUID,
    body: SnapshotIn,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    svc.snapshot_audience(ctx, campaign_id, confirm_invalidate=body.confirm_invalidate)
    return _detail(ctx, svc.get(ctx, campaign_id))


@router.post("/campaigns/{campaign_id}/audience/import")
async def audience_import(campaign_id: uuid.UUID, file: Annotated[UploadFile, File()], confirm_invalidate: bool = False,
                          ctx: TenantContext = Depends(perm("campaigns.manage", True)), limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("crm_import_user", str(ctx.user_id))
    data = await file.read(5 * 1024 * 1024 + 1)
    rows, info = aud.parse_import(ctx, file.filename or "audience.csv", data)
    svc.snapshot_audience(ctx, campaign_id, confirm_invalidate=confirm_invalidate, imported=rows,
                          file_info={"name": (file.filename or "")[:120], **info})  # fmt: skip
    return _detail(ctx, svc.get(ctx, campaign_id))


@router.get("/campaigns/{campaign_id}/audience")
def audience_records(campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view")),
                     eligibility: Annotated[Literal["eligible", "excluded", "review"] | None, Query()] = None,
                     offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict[str, Any]:  # fmt: skip
    c = svc.get(ctx, campaign_id)
    if c.audience_snapshot_id is None:
        return {"items": [], "snapshot": None}
    full = ctx.can("crm.leads.contact_details")
    rows = aud.records(
        ctx.db,
        ctx.tenant_id,
        c.audience_snapshot_id,
        eligibility=eligibility,
        limit=limit,
        offset=offset,
    )
    return {"snapshot": str(c.audience_snapshot_id), "items": [
        {"position": r.position + 1, "lead_id": str(r.lead_id) if r.lead_id else None, "first_name": r.first_name,
         "phone": r.phone_e164 if full else mask_phone(r.phone_e164), "timezone": r.timezone, "consent": r.consent_status,
         "eligibility": r.eligibility, "reasons": [{"code": x, "text": aud.REASON_TEXT.get(x, x)} for x in r.reasons]} for r in rows]}  # fmt: skip


@router.get("/campaigns/{campaign_id}/audience/report")
def audience_report(
    campaign_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.export"))
) -> Response:
    c = svc.get(ctx, campaign_id)
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    if snap is None:
        raise AppError("There is no audience snapshot yet.", code="audience_source_missing")
    full = ctx.can("crm.leads.contact_details")
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.report_exported", actor_user_id=ctx.user_id, resource_type="campaign", resource_id=c.id,
                        details={"snapshot_version": snap.version_number, "full_numbers": full})  # fmt: skip
    ctx.db.commit()
    return Response(content=aud.report_csv(ctx, snap, full), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="campaign-audience-v{snap.version_number}.csv"', "Cache-Control": "no-store"})  # fmt: skip


# ------------------------------------------------------------------ settings & templates


@router.get("/campaign-settings")
def get_policy(ctx: TenantContext = Depends(perm("campaigns.view"))) -> dict[str, Any]:
    p, v = svc.policy(ctx)
    return {"policy": p.model_dump(), "policy_version": v}


@router.put("/campaign-settings")
def put_policy(
    body: dict[str, Any], ctx: TenantContext = Depends(perm("campaigns.settings", True))
) -> dict[str, Any]:
    p, v = svc.save_policy(ctx, body)
    return {"policy": p.model_dump(), "policy_version": v}


def _template(t: CampaignTemplate) -> dict[str, Any]:
    return {"id": str(t.id), "name": t.name, "description": t.description, "campaign_type": t.campaign_type, "configuration": t.configuration,
            "tags": t.tags, "version": t.template_version, "status": t.status, "updated_at": t.updated_at.isoformat()}  # fmt: skip


class TemplateIn(_Strict):
    name: Annotated[str, Field(min_length=3, max_length=120)]
    description: Annotated[str, Field(max_length=1000)] | None = None
    campaign_type: CampaignType = "ai_outbound"
    configuration: dict[str, Any] = {}
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] = []
    from_campaign_id: uuid.UUID | None = None


@router.get("/campaign-templates")
def list_templates(
    ctx: TenantContext = Depends(perm("campaigns.view")), include_archived: bool = False
) -> list[dict[str, Any]]:
    stmt = select(CampaignTemplate).where(CampaignTemplate.tenant_id == ctx.tenant_id)
    if not include_archived:
        stmt = stmt.where(CampaignTemplate.status == "active")
    return [_template(t) for t in ctx.db.scalars(stmt.order_by(CampaignTemplate.name))]


@router.post("/campaign-templates", status_code=status.HTTP_201_CREATED)
def create_template(
    body: TemplateIn, ctx: TenantContext = Depends(perm("campaigns.manage", True))
) -> dict[str, Any]:
    cfg: dict[str, Any] = body.configuration
    ctype: str = body.campaign_type
    if body.from_campaign_id:
        src = svc.get(ctx, body.from_campaign_id)
        cfg, ctype = dict(src.configuration), src.campaign_type
    return _template(
        svc.template_from(
            ctx,
            name=body.name,
            description=body.description,
            campaign_type=ctype,
            configuration=cfg,
            tags=body.tags,
        )
    )


@router.get("/campaign-templates/{template_id}")
def get_template(
    template_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.view"))
) -> dict[str, Any]:
    return _template(svc.get_template(ctx, template_id))


class TemplatePatch(_Strict):
    name: Annotated[str, Field(min_length=3, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=1000)] | None = None
    configuration: dict[str, Any] | None = None
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] | None = None


@router.patch("/campaign-templates/{template_id}")
def update_template(
    template_id: uuid.UUID,
    body: TemplatePatch,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    t = svc.get_template(ctx, template_id)
    if body.name is not None:
        t.name = body.name.strip()
    if body.description is not None:
        t.description = body.description.strip() or None
    if body.configuration is not None:
        t.configuration = svc.template_config(body.configuration)
    if body.tags is not None:
        t.tags = svc._tags(body.tags)
    t.template_version += 1
    ctx.db.commit()
    return _template(t)


@router.post("/campaign-templates/{template_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate_template(
    template_id: uuid.UUID,
    body: NameIn,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    t = svc.get_template(ctx, template_id)
    return _template(svc.template_from(ctx, name=body.name, description=t.description, campaign_type=t.campaign_type,
                                       configuration=dict(t.configuration), tags=list(t.tags)))  # fmt: skip


@router.post("/campaign-templates/{template_id}/archive")
def archive_template(
    template_id: uuid.UUID, ctx: TenantContext = Depends(perm("campaigns.manage", True))
) -> dict[str, Any]:
    t = svc.get_template(ctx, template_id)
    t.status = "archived"
    ctx.db.commit()
    return _template(t)


@router.post("/campaign-templates/{template_id}/apply", status_code=status.HTTP_201_CREATED)
def apply_template(
    template_id: uuid.UUID,
    body: NameIn,
    ctx: TenantContext = Depends(perm("campaigns.manage", True)),
) -> dict[str, Any]:
    return _detail(ctx, svc.apply_template(ctx, template_id, body.name))
