# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Voice profile lifecycle (Phase 11.4/11.8), ADR-1101.

Mirrors the Phase 10 agent lifecycle: draft → (validate) → publish; disable stops new
calls; archive hides; delete only before the first publish. Drafts change only with the
matching revision; published versions are immutable (DB trigger) and carry a capability
snapshot. Rollback publishes an older snapshot as a new version.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_voice_studio import VoiceProfile, VoiceProfileVersion
from app.services.agents.compile import diff
from app.services.tenant_audit import record_tenant_event
from app.services.voice_studio import providers
from app.services.voice_studio.schema import ProfileConfig, parse
from app.services.voice_studio.validation import capability_snapshot, validate

MAX_PROFILES: Final = 200


class RevisionConflictError(AppError):
    status_code = 409
    code = "voice_profile_revision_conflict"


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, p: VoiceProfile, **details: Any) -> None:
    record_tenant_event(
        ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id,
        resource_type="voice_profile", resource_id=p.id, details=details,
    )  # fmt: skip


def _flush_unique(ctx: TenantContext) -> None:
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError(
            "A voice profile with this name already exists.", code="voice_profile_exists"
        ) from None


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 80:
        raise AppError("Name must be 2 to 80 characters.", code="invalid_voice_profile")
    return name


def get_profile(ctx: TenantContext, profile_id: uuid.UUID) -> VoiceProfile:
    p: VoiceProfile | None = ctx.db.scalar(
        select(VoiceProfile).where(
            VoiceProfile.id == profile_id, VoiceProfile.tenant_id == ctx.tenant_id
        )
    )
    if p is None:
        raise NotFoundError("Voice profile not found.", code="voice_profile_not_found")
    return p


def listing(ctx: TenantContext, status: str | None, q: str | None) -> list[VoiceProfile]:
    stmt = select(VoiceProfile).where(VoiceProfile.tenant_id == ctx.tenant_id)
    stmt = (
        stmt.where(VoiceProfile.status == status)
        if status
        else stmt.where(VoiceProfile.status != "archived")
    )
    if q:
        stmt = stmt.where(VoiceProfile.name.ilike(f"%{q.strip()[:80]}%"))
    return list(ctx.db.scalars(stmt.order_by(VoiceProfile.updated_at.desc()).limit(MAX_PROFILES)))


def _parse(config: dict[str, Any]) -> dict[str, Any]:
    try:
        return parse(config).model_dump()
    except ValidationError as exc:
        err = exc.errors()[0]
        raise AppError(
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}",
            code="invalid_voice_profile_config",
        ) from None


def create(
    ctx: TenantContext, name: str, description: str | None, config: dict[str, Any] | None = None
) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    count = ctx.db.scalar(
        select(func.count())
        .select_from(VoiceProfile)
        .where(VoiceProfile.tenant_id == ctx.tenant_id)
    )
    if (count or 0) >= MAX_PROFILES:
        raise AppError(
            f"A workspace can have at most {MAX_PROFILES} voice profiles.",
            code="voice_profile_limit",
        )
    if config is None:
        default = providers.effective(ctx.db, ctx.tenant_id, "elevenlabs").default_model
        config = ProfileConfig(model=default or "eleven_flash_v2_5").model_dump()
    p = VoiceProfile(
        tenant_id=ctx.tenant_id,
        name=_clean_name(name),
        description=(description or "").strip()[:500] or None,
        status="draft",
        draft_config=_parse(config),
        draft_revision=1,
        created_by=ctx.user_id,
        updated_by=ctx.user_id,
    )
    ctx.db.add(p)
    _flush_unique(ctx)
    _audit(ctx, "voice_profile.created", p)
    ctx.db.commit()
    return p


def duplicate(ctx: TenantContext, profile_id: uuid.UUID, name: str) -> VoiceProfile:
    src = get_profile(ctx, profile_id)
    copy = create(ctx, name, src.description, dict(src.draft_config))
    _audit(ctx, "voice_profile.duplicated", copy, source_profile=str(src.id))
    ctx.db.commit()
    return copy


def update_meta(
    ctx: TenantContext, profile_id: uuid.UUID, name: str | None, description: str | None
) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    if p.status == "archived":
        raise AppError("Archived voice profiles are read-only.", code="voice_profile_archived")
    if name is not None:
        p.name = _clean_name(name)
    if description is not None:
        p.description = description.strip()[:500] or None
    p.updated_by = ctx.user_id
    _flush_unique(ctx)
    _audit(ctx, "voice_profile.updated", p,
           fields=[k for k, v in (("name", name), ("description", description)) if v is not None])  # fmt: skip
    ctx.db.commit()
    return p


def save_draft(
    ctx: TenantContext, profile_id: uuid.UUID, config: dict[str, Any], revision: int
) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    if p.status == "archived":
        raise AppError("Archived voice profiles are read-only.", code="voice_profile_archived")
    if revision != p.draft_revision:
        raise RevisionConflictError(
            "Someone else saved this voice profile. Reload to see their changes.",
            details={"current_revision": p.draft_revision},
        )
    cfg = _parse(config)
    changes = diff(p.draft_config, cfg)["count"]
    p.draft_config, p.draft_revision, p.updated_by = cfg, p.draft_revision + 1, ctx.user_id
    _audit(ctx, "voice_profile.updated", p, revision=p.draft_revision, changed_fields=changes)
    ctx.db.commit()
    return p


def run_validation(ctx: TenantContext, profile_id: uuid.UUID) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    report = validate(ctx.db, ctx.tenant_id, p.draft_config)
    p.validation_report = {
        **report.as_dict(),
        "revision": p.draft_revision,
        "at": now().isoformat(),
    }
    p.validated_revision = p.draft_revision
    _audit(ctx, "voice_profile.validated", p, status=report.status, revision=p.draft_revision)
    ctx.db.commit()
    return p


def versions(ctx: TenantContext, profile_id: uuid.UUID) -> list[VoiceProfileVersion]:
    p = get_profile(ctx, profile_id)
    return list(
        ctx.db.scalars(
            select(VoiceProfileVersion)
            .where(
                VoiceProfileVersion.tenant_id == ctx.tenant_id,
                VoiceProfileVersion.profile_id == p.id,
            )
            .order_by(VoiceProfileVersion.version_number.desc())
        )
    )


def get_version(
    ctx: TenantContext, profile_id: uuid.UUID, version_id: uuid.UUID
) -> VoiceProfileVersion:
    v: VoiceProfileVersion | None = ctx.db.scalar(
        select(VoiceProfileVersion).where(
            VoiceProfileVersion.id == version_id,
            VoiceProfileVersion.profile_id == profile_id,
            VoiceProfileVersion.tenant_id == ctx.tenant_id,
        )
    )
    if v is None:
        raise NotFoundError("Version not found.", code="voice_profile_version_not_found")
    return v


def _new_version(
    ctx: TenantContext,
    p: VoiceProfile,
    config: dict[str, Any],
    report: dict[str, Any],
    source: uuid.UUID | None,
) -> VoiceProfileVersion:
    current = versions(ctx, p.id)
    previous = current[0] if current else None
    v = VoiceProfileVersion(
        tenant_id=ctx.tenant_id,
        profile_id=p.id,
        version_number=(previous.version_number if previous else 0) + 1,
        configuration=config,
        capability_snapshot=capability_snapshot(parse(config)),
        validation_report=report,
        change_summary=diff(previous.configuration if previous else None, config),
        source_version_id=source,
        published_by=ctx.user_id,
    )
    ctx.db.add(v)
    ctx.db.flush()
    p.published_version_id, p.status, p.disabled_at = v.id, "published", None
    return v


def publish(
    ctx: TenantContext, profile_id: uuid.UUID, *, revision: int, acknowledge_warnings: bool
) -> VoiceProfileVersion:
    ctx.require("voice_studio.publish")
    p = get_profile(ctx, profile_id)
    if p.status == "archived":
        raise AppError(
            "Archived voice profiles cannot be published.", code="voice_profile_archived"
        )
    if revision != p.draft_revision:
        raise RevisionConflictError(
            "The draft changed. Validate the latest draft before publishing."
        )
    if p.validated_revision != p.draft_revision or not p.validation_report:
        raise AppError(
            "Validate the current draft before publishing.", code="voice_profile_not_validated"
        )
    report = validate(
        ctx.db, ctx.tenant_id, p.draft_config
    )  # re-check: catalog/settings may have changed
    if report.status == "blocked":
        p.validation_report = {
            **report.as_dict(),
            "revision": p.draft_revision,
            "at": now().isoformat(),
        }
        ctx.db.commit()
        raise AppError(
            "Validation is blocked. Fix the listed problems first.",
            code="voice_profile_validation_blocked",
        )
    if report.status == "warnings" and not acknowledge_warnings:
        raise AppError("Review and acknowledge the validation warnings to publish.",
                       code="voice_profile_warnings_unacknowledged")  # fmt: skip
    v = _new_version(
        ctx, p, dict(p.draft_config), {**report.as_dict(), "revision": p.draft_revision}, None
    )
    _audit(ctx, "voice_profile.published", p, version=v.version_number, status=report.status)
    ctx.db.commit()
    return v


def rollback(
    ctx: TenantContext, profile_id: uuid.UUID, version_id: uuid.UUID
) -> VoiceProfileVersion:
    ctx.require("voice_studio.publish")
    p = get_profile(ctx, profile_id)
    if p.status == "archived":
        raise AppError(
            "Archived voice profiles cannot be published.", code="voice_profile_archived"
        )
    old = get_version(ctx, profile_id, version_id)
    report = validate(ctx.db, ctx.tenant_id, old.configuration)
    if report.status == "blocked":
        raise AppError("That version no longer passes validation (e.g. the model is no longer allowed).",
                       code="voice_profile_validation_blocked")  # fmt: skip
    v = _new_version(
        ctx,
        p,
        dict(old.configuration),
        {**report.as_dict(), "rollback_of": old.version_number},
        old.id,
    )
    p.draft_config, p.draft_revision = dict(old.configuration), p.draft_revision + 1
    p.validated_revision, p.validation_report = None, None
    _audit(
        ctx,
        "voice_profile.rolled_back",
        p,
        to_version=old.version_number,
        new_version=v.version_number,
    )
    ctx.db.commit()
    return v


def set_enabled(ctx: TenantContext, profile_id: uuid.UUID, enabled: bool) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    if p.status == "archived":
        raise AppError("Archived voice profiles cannot be changed.", code="voice_profile_archived")
    if enabled:
        if p.published_version_id is None:
            raise AppError("Publish the voice profile first.", code="voice_profile_unpublished")
        if p.status == "disabled":
            p.status, p.disabled_at = "published", None
            _audit(ctx, "voice_profile.enabled", p)
    elif p.status != "disabled":
        p.status, p.disabled_at = "disabled", now()
        _audit(ctx, "voice_profile.disabled", p)
    ctx.db.commit()
    return p


def archive(ctx: TenantContext, profile_id: uuid.UUID) -> VoiceProfile:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    if p.status != "archived":
        p.status, p.archived_at = "archived", now()
        _audit(ctx, "voice_profile.archived", p)
    ctx.db.commit()
    return p


def delete(ctx: TenantContext, profile_id: uuid.UUID) -> None:
    ctx.require("voice_studio.manage")
    p = get_profile(ctx, profile_id)
    if p.published_version_id is not None:
        raise AppError("Published voice profiles are kept for call history: archive it instead.",
                       code="voice_profile_has_versions")  # fmt: skip
    _audit(ctx, "voice_profile.deleted", p)
    ctx.db.delete(p)
    ctx.db.commit()
