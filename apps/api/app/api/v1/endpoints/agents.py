# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/agents/* — Phase 10 AI agent builder (ADR-1001)."""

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
from app.db.models_agents import AiAgent, AiAgentVersion
from app.services.agents import compile as comp
from app.services.agents import preview as prev
from app.services.agents import service as svc
from app.services.agents.schema import AgentConfig

router = APIRouter(
    prefix="/tenants/{tenant_id}/agents",
    tags=["agents"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: str
    draft_revision: int
    published_version_id: uuid.UUID | None
    published_version_number: int | None
    draft_differs_from_published: bool
    validation_status: str | None
    validated_current_draft: bool
    created_at: datetime
    updated_at: datetime


class AgentDetail(AgentOut):
    configuration: dict[str, Any]
    validation_report: dict[str, Any] | None
    compiled_instructions: str


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    published_at: datetime
    published_by: uuid.UUID | None
    validation_status: str
    change_count: int
    source_version_id: uuid.UUID | None
    current: bool


class VersionDetail(VersionOut):
    configuration: dict[str, Any]
    validation_report: dict[str, Any]
    change_summary: dict[str, Any]


def _published(ctx: TenantContext, a: AiAgent) -> AiAgentVersion | None:
    return ctx.db.get(AiAgentVersion, a.published_version_id) if a.published_version_id else None


def _out(ctx: TenantContext, a: AiAgent) -> AgentOut:
    pub = _published(ctx, a)
    rep = a.validation_report or {}
    return AgentOut(
        id=a.id,
        name=a.name,
        description=a.description,
        status=a.status,
        draft_revision=a.draft_revision,
        published_version_id=a.published_version_id,
        published_version_number=pub.version_number if pub else None,
        draft_differs_from_published=bool(
            pub is None or comp.diff(pub.configuration, a.draft_config)["count"]
        ),
        validation_status=rep.get("status"),
        validated_current_draft=a.validated_revision == a.draft_revision,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def _detail(ctx: TenantContext, a: AiAgent) -> AgentDetail:
    ctx.db.refresh(a)
    try:
        compiled = comp.compile_instructions(comp.parse(a.draft_config))
    except ValueError:
        compiled = ""
    return AgentDetail(
        **_out(ctx, a).model_dump(),
        configuration=a.draft_config,
        validation_report=a.validation_report,
        compiled_instructions=compiled,
    )


def _version(v: AiAgentVersion, current: uuid.UUID | None) -> VersionOut:
    return VersionOut(
        id=v.id,
        version_number=v.version_number,
        published_at=v.published_at,
        published_by=v.published_by,
        validation_status=str(v.validation_report.get("status", "")),
        change_count=int(v.change_summary.get("count", 0)),
        source_version_id=v.source_version_id,
        current=v.id == current,
    )


# ------------------------------------------------------------------ catalogue


@router.get("/catalog")
def catalog(ctx: TenantContext = Depends(perm("agents.view"))) -> dict[str, Any]:
    """What the builder may offer: only implemented capabilities."""
    return {
        "languages": [
            {"code": code, "name": name, "status": comp.LANGUAGE_STATUS}
            for code, name in comp.LANGUAGE_NAME.items()
        ],
        "tools": [],  # none implemented yet (spec §4.8)
        "tools_note": "No tools are available yet. Agents answer from instructions and knowledge only.",
        "handoff_actions": [
            {
                "key": "end_and_flag",
                "label": "End the call politely and flag it for a team follow-up",
                "note": "Live transfer arrives with the call-center phase; the AI never claims a transfer.",
            }
        ],
        "data_field_types": ["text", "number", "boolean", "date", "choice"],
        "defaults": AgentConfig().model_dump(),
    }


# ------------------------------------------------------------------ agents


class CreateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    description: Annotated[str, Field(max_length=500)] | None = None


@router.get("", response_model=list[AgentOut])
def list_agents(
    ctx: TenantContext = Depends(perm("agents.view")),
    status_: Annotated[
        Literal["draft", "published", "disabled", "archived"] | None, Query(alias="status")
    ] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> list[AgentOut]:
    return [_out(ctx, a) for a in svc.listing(ctx, status_, q)]


@router.post("", response_model=AgentDetail, status_code=status.HTTP_201_CREATED)
def create_agent(
    body: CreateIn, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.create(ctx, body.name, body.description))


@router.get("/{agent_id}", response_model=AgentDetail)
def get_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.view"))
) -> AgentDetail:
    return _detail(ctx, svc.get_agent(ctx, agent_id))


class MetaIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None


@router.patch("/{agent_id}", response_model=AgentDetail)
def update_agent(
    agent_id: uuid.UUID, body: MetaIn, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.update_meta(ctx, agent_id, body.name, body.description))


class DuplicateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)]


@router.post(
    "/{agent_id}/duplicate", response_model=AgentDetail, status_code=status.HTTP_201_CREATED
)
def duplicate_agent(
    agent_id: uuid.UUID,
    body: DuplicateIn,
    ctx: TenantContext = Depends(perm("agents.manage", True)),
) -> AgentDetail:
    return _detail(ctx, svc.duplicate(ctx, agent_id, body.name))


@router.post("/{agent_id}/disable", response_model=AgentDetail)
def disable_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.set_enabled(ctx, agent_id, False))


@router.post("/{agent_id}/enable", response_model=AgentDetail)
def enable_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.set_enabled(ctx, agent_id, True))


@router.post("/{agent_id}/archive", response_model=AgentDetail)
def archive_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.archive(ctx, agent_id))


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> Response:
    svc.delete(ctx, agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ configuration


class ConfigIn(_Strict):
    revision: int
    configuration: dict[str, Any]


@router.get("/{agent_id}/configuration")
def get_configuration(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.view"))
) -> dict[str, Any]:
    a = svc.get_agent(ctx, agent_id)
    return {"revision": a.draft_revision, "configuration": a.draft_config}


@router.put("/{agent_id}/configuration", response_model=AgentDetail)
def save_configuration(
    agent_id: uuid.UUID,
    body: ConfigIn,
    ctx: TenantContext = Depends(perm("agents.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> AgentDetail:
    limiter.hit("agent_save_user", str(ctx.user_id))
    return _detail(ctx, svc.save_draft(ctx, agent_id, body.configuration, body.revision))


@router.post("/{agent_id}/validate", response_model=AgentDetail)
def validate_agent(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.manage", True))
) -> AgentDetail:
    return _detail(ctx, svc.run_validation(ctx, agent_id))


class PreviewIn(_Strict):
    message: Annotated[str, Field(min_length=1, max_length=500)]
    history: Annotated[list[prev.Turn], Field(max_length=prev.MAX_HISTORY)] = []


@router.post("/{agent_id}/preview")
async def preview_agent(
    agent_id: uuid.UUID,
    body: PreviewIn,
    ctx: TenantContext = Depends(perm("agents.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("agent_preview_user", str(ctx.user_id))
    return await prev.preview(ctx, svc.get_agent(ctx, agent_id), body.message, body.history)


# ------------------------------------------------------------------ versions


@router.get("/{agent_id}/versions", response_model=list[VersionOut])
def list_versions(
    agent_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.view"))
) -> list[VersionOut]:
    a = svc.get_agent(ctx, agent_id)
    return [_version(v, a.published_version_id) for v in svc.versions(ctx, agent_id)]


@router.get("/{agent_id}/versions/{version_id}", response_model=VersionDetail)
def get_version(
    agent_id: uuid.UUID, version_id: uuid.UUID, ctx: TenantContext = Depends(perm("agents.view"))
) -> VersionDetail:
    a = svc.get_agent(ctx, agent_id)
    v = svc.get_version(ctx, agent_id, version_id)
    return VersionDetail(
        **_version(v, a.published_version_id).model_dump(),
        configuration=v.configuration,
        validation_report=v.validation_report,
        change_summary=v.change_summary,
    )


@router.get("/{agent_id}/diff")
def diff_versions(
    agent_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("agents.view")),
    from_: Annotated[uuid.UUID | None, Query(alias="from")] = None,
    to: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Diff two versions; `to` omitted = the current draft."""
    a = svc.get_agent(ctx, agent_id)
    left = svc.get_version(ctx, agent_id, from_).configuration if from_ else None
    right = svc.get_version(ctx, agent_id, to).configuration if to else a.draft_config
    return comp.diff(left, right)


class PublishIn(_Strict):
    revision: int
    acknowledge_warnings: bool = False


@router.post("/{agent_id}/publish", response_model=VersionDetail)
def publish_agent(
    agent_id: uuid.UUID, body: PublishIn, ctx: TenantContext = Depends(perm("agents.publish", True))
) -> VersionDetail:
    v = svc.publish(
        ctx, agent_id, revision=body.revision, acknowledge_warnings=body.acknowledge_warnings
    )
    return get_version(agent_id, v.id, ctx)


class RollbackIn(_Strict):
    version_id: uuid.UUID


@router.post("/{agent_id}/rollback", response_model=VersionDetail)
def rollback_agent(
    agent_id: uuid.UUID,
    body: RollbackIn,
    ctx: TenantContext = Depends(perm("agents.publish", True)),
) -> VersionDetail:
    v = svc.rollback(ctx, agent_id, body.version_id)
    return get_version(agent_id, v.id, ctx)
