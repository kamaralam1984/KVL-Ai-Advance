"""AI agent lifecycle (Phase 10.1/10.8), ADR-1001.

draft → (validate) → publish → published; disable stops new sessions; archive hides;
delete only before first publish. Drafts change only with the matching revision
(optimistic concurrency); published versions are immutable (DB trigger). Rollback
publishes an older snapshot as a new version.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_agents import AiAgent, AiAgentVersion
from app.db.models_kb import KbCollection
from app.services.agents import compile as comp
from app.services.agents.schema import AgentConfig
from app.services.kb.access import visible_collection_ids
from app.services.tenant_audit import record_tenant_event
from app.services.voice.policy import SessionPolicy
from app.services.voice_studio import runtime as voice_rt

MAX_AGENTS: Final = 200


class RevisionConflictError(AppError):
    status_code = 409
    code = "agent_revision_conflict"


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, a: AiAgent, **details: Any) -> None:
    record_tenant_event(
        ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id,
        resource_type="ai_agent", resource_id=a.id, details=details,
    )  # fmt: skip


def _flush_unique(ctx: TenantContext) -> None:
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError("An agent with this name already exists.", code="agent_exists") from None


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 80:
        raise AppError("Name must be 2 to 80 characters.", code="invalid_agent")
    return name


def get_agent(ctx: TenantContext, agent_id: uuid.UUID) -> AiAgent:
    a: AiAgent | None = ctx.db.scalar(
        select(AiAgent).where(AiAgent.id == agent_id, AiAgent.tenant_id == ctx.tenant_id)
    )
    if a is None:
        raise NotFoundError("Agent not found.", code="agent_not_found")
    return a


def listing(ctx: TenantContext, status: str | None, q: str | None) -> list[AiAgent]:
    stmt = select(AiAgent).where(AiAgent.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(AiAgent.status == status)
    else:
        stmt = stmt.where(AiAgent.status != "archived")
    if q:
        stmt = stmt.where(AiAgent.name.ilike(f"%{q.strip()[:80]}%"))
    return list(ctx.db.scalars(stmt.order_by(AiAgent.updated_at.desc()).limit(MAX_AGENTS)))


def create(
    ctx: TenantContext, name: str, description: str | None, config: dict[str, Any] | None = None
) -> AiAgent:
    ctx.require("agents.manage")
    count = ctx.db.scalar(
        select(func.count()).select_from(AiAgent).where(AiAgent.tenant_id == ctx.tenant_id)
    )
    if (count or 0) >= MAX_AGENTS:
        raise AppError(f"A workspace can have at most {MAX_AGENTS} agents.", code="agent_limit")
    from app.services.billing import entitlements as billing
    from app.services.billing.service import quota_usage

    billing.require_quota(
        ctx.db, ctx.tenant_id, "ai_agents", quota_usage(ctx.db, ctx.tenant_id)["ai_agents"]
    )
    cfg = config if config is not None else AgentConfig().model_dump()
    a = AiAgent(
        tenant_id=ctx.tenant_id,
        name=_clean_name(name),
        description=(description or "").strip()[:500] or None,
        status="draft",
        draft_config=cfg,
        draft_revision=1,
        created_by=ctx.user_id,
        updated_by=ctx.user_id,
    )
    ctx.db.add(a)
    _flush_unique(ctx)
    _audit(ctx, "agent.created", a)
    ctx.db.commit()
    return a


def duplicate(ctx: TenantContext, agent_id: uuid.UUID, name: str) -> AiAgent:
    src = get_agent(ctx, agent_id)
    copy = create(ctx, name, src.description, dict(src.draft_config))
    _audit(ctx, "agent.duplicated", copy, source_agent=str(src.id))
    ctx.db.commit()
    return copy


def update_meta(
    ctx: TenantContext, agent_id: uuid.UUID, name: str | None, description: str | None
) -> AiAgent:
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    if a.status == "archived":
        raise AppError(
            "Restore is not available: archived agents are read-only.", code="agent_archived"
        )
    if name is not None:
        a.name = _clean_name(name)
    if description is not None:
        a.description = description.strip()[:500] or None
    a.updated_by = ctx.user_id
    _flush_unique(ctx)
    _audit(
        ctx,
        "agent.updated",
        a,
        fields=[k for k, v in (("name", name), ("description", description)) if v is not None],
    )
    ctx.db.commit()
    return a


def save_draft(
    ctx: TenantContext, agent_id: uuid.UUID, config: dict[str, Any], revision: int
) -> AiAgent:
    """Optimistic concurrency: the caller must send the revision it edited."""
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    if a.status == "archived":
        raise AppError("Archived agents are read-only.", code="agent_archived")
    if revision != a.draft_revision:
        raise RevisionConflictError(
            "Someone else saved this agent. Reload to see their changes.",
            details={"current_revision": a.draft_revision},
        )
    try:
        cfg = comp.parse(config).model_dump()
    except ValidationError as exc:
        err = exc.errors()[0]
        raise AppError(
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}", code="invalid_agent_config"
        ) from None
    except ValueError as exc:
        raise AppError(str(exc), code="invalid_agent_config") from None
    changes = comp.diff(a.draft_config, cfg)["count"]
    a.draft_config, a.draft_revision, a.updated_by = cfg, a.draft_revision + 1, ctx.user_id
    _audit(ctx, "agent.updated", a, revision=a.draft_revision, changed_fields=changes)
    ctx.db.commit()
    return a


def _scope_sets(ctx: TenantContext) -> tuple[set[str], set[str]]:
    visible = (
        {str(x) for x in visible_collection_ids(ctx, active_only=False)}
        if ctx.can("kb.view")
        else set()
    )
    active = (
        {str(x) for x in visible_collection_ids(ctx, active_only=True)}
        if ctx.can("kb.view")
        else set()
    )
    return visible, active


def _validate(ctx: TenantContext, config: dict[str, Any]) -> comp.Report:
    visible, active = _scope_sets(ctx)
    report = comp.validate(config, visible_collection_ids=visible, active_collection_ids=active)
    try:
        cfg = comp.parse(config)
    except (ValueError, ValidationError):
        return report
    voice_rt.binding_checks(
        ctx.db, ctx.tenant_id, cfg.voice.profile_id, cfg.voice.version_id,
        cfg.language.primary, report,
    )  # fmt: skip
    return report


def run_validation(ctx: TenantContext, agent_id: uuid.UUID) -> AiAgent:
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    report = _validate(ctx, a.draft_config)
    a.validation_report = {
        **report.as_dict(),
        "revision": a.draft_revision,
        "at": now().isoformat(),
    }
    a.validated_revision = a.draft_revision
    _audit(ctx, "agent.validated", a, status=report.status, revision=a.draft_revision)
    ctx.db.commit()
    return a


def _versions(ctx: TenantContext, a: AiAgent) -> list[AiAgentVersion]:
    return list(
        ctx.db.scalars(
            select(AiAgentVersion)
            .where(AiAgentVersion.tenant_id == ctx.tenant_id, AiAgentVersion.agent_id == a.id)
            .order_by(AiAgentVersion.version_number.desc())
        )
    )


def versions(ctx: TenantContext, agent_id: uuid.UUID) -> list[AiAgentVersion]:
    return _versions(ctx, get_agent(ctx, agent_id))


def get_version(ctx: TenantContext, agent_id: uuid.UUID, version_id: uuid.UUID) -> AiAgentVersion:
    v: AiAgentVersion | None = ctx.db.scalar(
        select(AiAgentVersion).where(
            AiAgentVersion.id == version_id,
            AiAgentVersion.agent_id == agent_id,
            AiAgentVersion.tenant_id == ctx.tenant_id,
        )
    )
    if v is None:
        raise NotFoundError("Version not found.", code="agent_version_not_found")
    return v


def _new_version(
    ctx: TenantContext,
    a: AiAgent,
    config: dict[str, Any],
    report: dict[str, Any],
    source: uuid.UUID | None,
) -> AiAgentVersion:
    current = _versions(ctx, a)
    previous = current[0] if current else None
    number = (previous.version_number if previous else 0) + 1
    v = AiAgentVersion(
        tenant_id=ctx.tenant_id,
        agent_id=a.id,
        version_number=number,
        configuration=config,
        validation_report=report,
        change_summary=comp.diff(previous.configuration if previous else None, config),
        source_version_id=source,
        published_by=ctx.user_id,
    )
    ctx.db.add(v)
    ctx.db.flush()
    a.published_version_id = v.id
    a.status = "published"
    a.disabled_at = None
    return v


def publish(
    ctx: TenantContext, agent_id: uuid.UUID, *, revision: int, acknowledge_warnings: bool
) -> AiAgentVersion:
    ctx.require("agents.publish")
    a = get_agent(ctx, agent_id)
    if a.status == "archived":
        raise AppError("Archived agents cannot be published.", code="agent_archived")
    if revision != a.draft_revision:
        raise RevisionConflictError(
            "The draft changed. Validate the latest draft before publishing."
        )
    if a.validated_revision != a.draft_revision or not a.validation_report:
        raise AppError("Validate the current draft before publishing.", code="agent_not_validated")
    # Re-run the checks now (collections or voices may have changed since validation).
    report = _validate(ctx, a.draft_config)
    if report.status == "blocked":
        a.validation_report = {
            **report.as_dict(),
            "revision": a.draft_revision,
            "at": now().isoformat(),
        }
        ctx.db.commit()
        raise AppError(
            "Validation is blocked. Fix the listed problems first.", code="agent_validation_blocked"
        )
    if report.status == "warnings" and not acknowledge_warnings:
        raise AppError(
            "Review and acknowledge the validation warnings to publish.",
            code="agent_warnings_unacknowledged",
        )
    v = _new_version(
        ctx, a, dict(a.draft_config), {**report.as_dict(), "revision": a.draft_revision}, None
    )
    _audit(ctx, "agent.published", a, version=v.version_number, status=report.status)
    ctx.db.commit()
    return v


def rollback(ctx: TenantContext, agent_id: uuid.UUID, version_id: uuid.UUID) -> AiAgentVersion:
    """Publish an earlier snapshot as a NEW version and reset the draft to it."""
    ctx.require("agents.publish")
    a = get_agent(ctx, agent_id)
    if a.status == "archived":
        raise AppError("Archived agents cannot be published.", code="agent_archived")
    old = get_version(ctx, agent_id, version_id)
    report = _validate(ctx, old.configuration)
    if report.status == "blocked":
        raise AppError(
            "That version no longer passes validation (e.g. a collection was archived).",
            code="agent_validation_blocked",
        )
    v = _new_version(
        ctx,
        a,
        dict(old.configuration),
        {**report.as_dict(), "rollback_of": old.version_number},
        old.id,
    )
    a.draft_config, a.draft_revision = dict(old.configuration), a.draft_revision + 1
    a.validated_revision, a.validation_report = None, None
    _audit(ctx, "agent.rolled_back", a, to_version=old.version_number, new_version=v.version_number)
    ctx.db.commit()
    return v


def set_enabled(ctx: TenantContext, agent_id: uuid.UUID, enabled: bool) -> AiAgent:
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    if a.status == "archived":
        raise AppError("Archived agents cannot be changed.", code="agent_archived")
    if enabled:
        if a.published_version_id is None:
            raise AppError("Publish the agent first.", code="agent_unpublished")
        if a.status == "disabled":
            a.status, a.disabled_at = "published", None
            _audit(ctx, "agent.enabled", a)
    elif a.status != "disabled":
        a.status, a.disabled_at = "disabled", now()
        _audit(ctx, "agent.disabled", a)
    ctx.db.commit()
    return a


def archive(ctx: TenantContext, agent_id: uuid.UUID) -> AiAgent:
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    if a.status != "archived":
        a.status, a.archived_at = "archived", now()
        _audit(ctx, "agent.archived", a)
    ctx.db.commit()
    return a


def delete(ctx: TenantContext, agent_id: uuid.UUID) -> None:
    ctx.require("agents.manage")
    a = get_agent(ctx, agent_id)
    if a.published_version_id is not None:
        raise AppError(
            "Published agents are kept for call history: archive it instead.",
            code="agent_has_versions",
        )
    _audit(ctx, "agent.deleted", a)
    ctx.db.delete(a)
    ctx.db.commit()


# ------------------------------------------------------------------ runtime resolution


@dataclass(frozen=True)
class ResolvedAgent:
    agent_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    config: AgentConfig
    instructions: str
    policy: SessionPolicy
    kb_collection_ids: tuple[str, ...]
    dropped_collections: int
    voice: voice_rt.ResolvedVoice | None = None


def resolve(
    db: Session,
    tenant_id: uuid.UUID,
    agent_id: uuid.UUID,
    version_id: uuid.UUID | None = None,
) -> ResolvedAgent:
    """Phase 8 contract: published + enabled agent → its immutable version, compiled.
    `version_id` pins an exact version (Phase 14 campaigns run the approved version even
    after a newer publish); the agent must still be published (not disabled/archived).
    Knowledge scope is re-checked; anything no longer active is dropped, never widened."""
    a = db.scalar(select(AiAgent).where(AiAgent.id == agent_id, AiAgent.tenant_id == tenant_id))
    if a is None or a.status != "published" or a.published_version_id is None:
        raise AppError("This agent is not published or is disabled.", code="agent_unavailable")
    v = db.scalar(
        select(AiAgentVersion).where(
            AiAgentVersion.id == (version_id or a.published_version_id),
            AiAgentVersion.agent_id == a.id,
            AiAgentVersion.tenant_id == tenant_id,
        )
    )
    if v is None:
        raise AppError("This agent has no published version.", code="agent_unavailable")
    cfg = comp.parse(v.configuration)
    wanted = cfg.knowledge.collection_ids
    active = {
        str(x)
        for x in db.scalars(
            select(KbCollection.id).where(
                KbCollection.tenant_id == tenant_id,
                KbCollection.status == "active",
                KbCollection.id.in_([uuid.UUID(c) for c in wanted])
                if wanted
                else KbCollection.id.is_(None),
            )
        )
    }
    keep = tuple(c for c in wanted if c in active)
    # Phase 11: the pinned voice profile version; unavailable = the call is refused.
    voice = (
        voice_rt.resolve(
            db,
            tenant_id,
            uuid.UUID(cfg.voice.profile_id),
            uuid.UUID(cfg.voice.version_id) if cfg.voice.version_id else None,
        )
        if cfg.voice.profile_id
        else None
    )
    return ResolvedAgent(
        agent_id=a.id,
        version_id=v.id,
        version_number=v.version_number,
        config=cfg,
        instructions=comp.compile_instructions(cfg),
        policy=comp.session_policy(cfg).validate(),
        kb_collection_ids=keep,
        dropped_collections=len(wanted) - len(keep),
        voice=voice,
    )
