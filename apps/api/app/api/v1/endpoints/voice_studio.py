# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/voice-studio/* — Phase 11 Voice Design Studio (ADR-1101)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_voice_studio import (
    VoiceFavorite,
    VoicePreviewJob,
    VoiceProfile,
    VoiceProfileVersion,
)
from app.services.agents.compile import diff
from app.services.tenant_audit import record_tenant_event
from app.services.voice_studio import catalog as cat
from app.services.voice_studio import preview as prv
from app.services.voice_studio import profiles as svc
from app.services.voice_studio import providers, registry
from app.services.voice_studio.schema import ProfileConfig, VoiceControls

router = APIRouter(
    prefix="/tenants/{tenant_id}/voice-studio",
    tags=["voice-studio"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ overview


@router.get("/overview")
def overview(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> dict[str, Any]:
    """Measured/stored facts only: counts, provider state, preview usage."""
    counts = dict(
        ctx.db.execute(
            select(VoiceProfile.status, func.count())
            .where(VoiceProfile.tenant_id == ctx.tenant_id)
            .group_by(VoiceProfile.status)
        ).all()
    )
    recent = ctx.db.scalars(
        select(VoiceProfile)
        .where(VoiceProfile.tenant_id == ctx.tenant_id, VoiceProfile.status != "archived")
        .order_by(VoiceProfile.updated_at.desc())
        .limit(5)
    )
    warnings = sum(
        1
        for p in ctx.db.scalars(
            select(VoiceProfile).where(
                VoiceProfile.tenant_id == ctx.tenant_id, VoiceProfile.status != "archived"
            )
        )
        if (p.validation_report or {}).get("status") in ("warnings", "blocked")
        and p.validated_revision == p.draft_revision
    )
    return {
        "catalog_voices": len(cat.entries(ctx.db)),
        "profiles": {k: int(v) for k, v in counts.items()},
        "profiles_needing_attention": warnings,
        "providers": [_provider(ctx, key) for key in registry.PROVIDERS],
        "preview": prv.usage(ctx.db, ctx.tenant_id),
        "recent": [
            {
                "id": str(p.id),
                "name": p.name,
                "status": p.status,
                "updated_at": p.updated_at.isoformat(),
            }
            for p in recent
        ],
    }


# ------------------------------------------------------------------ providers (11.1)


def _provider(ctx: TenantContext, key: str) -> dict[str, Any]:
    return providers.provider_view(ctx.db, ctx.tenant_id, key)


@router.get("/providers")
def list_providers(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> list[dict[str, Any]]:
    return [_provider(ctx, k) for k in registry.PROVIDERS]


@router.get("/providers/{provider_key}/capabilities")
def capabilities(
    provider_key: str, ctx: TenantContext = Depends(perm("voice_studio.view"))
) -> dict[str, Any]:
    return _provider(ctx, provider_key)


class ProviderSettingsIn(_Strict):
    enabled: bool
    allowed_models: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=10)]
    default_model: Annotated[str, Field(max_length=64)] | None = None


@router.put("/providers/{provider_key}/settings")
def update_provider(
    provider_key: str,
    body: ProviderSettingsIn,
    ctx: TenantContext = Depends(perm("voice_studio.settings", True)),
) -> dict[str, Any]:
    providers.update_settings(
        ctx,
        provider_key,
        enabled=body.enabled,
        allowed_models=body.allowed_models,
        default_model=body.default_model,
    )
    return _provider(ctx, provider_key)


# ------------------------------------------------------------------ catalog (11.2)


def _favorites(ctx: TenantContext) -> set[str]:
    return set(
        ctx.db.scalars(
            select(VoiceFavorite.voice_id).where(
                VoiceFavorite.tenant_id == ctx.tenant_id, VoiceFavorite.user_id == ctx.user_id
            )
        )
    )


@router.get("/catalog")
def catalog(
    ctx: TenantContext = Depends(perm("voice_studio.view")),
    q: Annotated[str | None, Query(max_length=80)] = None,
    language: Annotated[str | None, Query(max_length=8)] = None,
    model: Annotated[str | None, Query(max_length=64)] = None,
    gender: Annotated[str | None, Query(max_length=20)] = None,
    accent: Annotated[str | None, Query(max_length=40)] = None,
    favorites: bool = False,
    provider: Annotated[Literal["elevenlabs", "kvl_local"] | None, Query()] = None,
) -> dict[str, Any]:
    keys = [provider] if provider else list(registry.PROVIDERS)
    for k in keys:
        cat.ensure_fresh(ctx.db, k)
    favs = _favorites(ctx)
    items = [cat.public(e) for k in keys for e in cat.entries(ctx.db, k, ctx.tenant_id)]
    facets = {
        "languages": sorted({x["language"] for d in items for x in d["languages"]}),
        "genders": sorted({d["labels"]["gender"] for d in items if d["labels"].get("gender")}),
        "accents": sorted({d["labels"]["accent"] for d in items if d["labels"].get("accent")}),
    }
    out = []
    for d in items:
        d["favorite"] = d["voice_id"] in favs
        if favorites and not d["favorite"]:
            continue
        if cat.matches(d, q=q, language=language, model=model, gender=gender, accent=accent):
            out.append(d)
    states = {}
    for k in keys:
        p = registry.provider(k)
        st = cat.state(ctx.db, k)
        configured = registry.configured(k)
        states[k] = {
            "configured": configured,
            "reason": None
            if configured
            else f"{p.secret_env if p else k} is not set on the server.",
            "refreshed_at": st.refreshed_at.isoformat() if st else None,
            "ok": st.ok if st else None,
            "error_code": st.error_code if st else None,
            "duration_ms": st.duration_ms if st else None,
        }
    first = states.get(provider or "elevenlabs") or next(iter(states.values()))
    return {
        "items": out,
        "total": len(items),
        "facets": facets,
        "refresh": {**first, "ttl_s": get_settings().voice_catalog_cache_ttl_s},
        "providers": states,
        "policy": "Only provider premade voices and self-hosted voices are offered. A custom voice can only be trained from the owner's own recordings with recorded consent.",
    }


@router.post("/catalog/refresh")
def refresh_catalog(
    ctx: TenantContext = Depends(perm("voice_studio.settings", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("voice_catalog_refresh_tenant", str(ctx.tenant_id))
    results = [cat.refresh(ctx.db, k) for k in registry.PROVIDERS if registry.configured(k)]
    res = next((r for r in results if not r.ok), None) or (
        cat.RefreshResult(True, sum(r.voice_count for r in results), None, None)
        if results
        else cat.refresh(ctx.db)
    )
    record_tenant_event(
        ctx.db, ctx.tenant_id, "voice_studio.catalog_refreshed", actor_user_id=ctx.user_id,
        resource_type="voice_catalog", details={"ok": res.ok, "voices": res.voice_count, "error": res.error_code},
    )  # fmt: skip
    ctx.db.commit()
    return {
        "ok": res.ok,
        "voice_count": res.voice_count,
        "error_code": res.error_code,
        "message": res.message,
    }


def _entry(ctx: TenantContext, voice_id: str) -> dict[str, Any]:
    e = cat.entry(ctx.db, voice_id, None, ctx.tenant_id)
    if e is None or e.status != "available":
        raise NotFoundError("Voice not found in the catalog.", code="voice_not_found")
    d = cat.public(e)
    d["favorite"] = voice_id in _favorites(ctx)
    return d


@router.get("/catalog/{voice_id}")
def catalog_voice(
    voice_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{1,64}$")],
    ctx: TenantContext = Depends(perm("voice_studio.view")),
) -> dict[str, Any]:
    return _entry(ctx, voice_id)


@router.get("/catalog/{voice_id}/sample")
def catalog_sample(
    voice_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{1,64}$")],
    ctx: TenantContext = Depends(perm("voice_studio.view")),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    """The provider's own sample clip (free). Labelled in the UI as a provider sample."""
    limiter.hit("voice_sample_user", str(ctx.user_id))
    try:
        data = cat.sample(ctx.db, voice_id)
    except cat.CatalogError as exc:
        raise NotFoundError(exc.message, code=f"voice_sample_{exc.code}") from None
    return Response(
        content=data, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.put("/catalog/{voice_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def add_favorite(
    voice_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{1,64}$")],
    ctx: TenantContext = Depends(perm("voice_studio.view", True)),
) -> Response:
    entry = _entry(ctx, voice_id)
    if voice_id not in _favorites(ctx):
        ctx.db.add(
            VoiceFavorite(
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                provider_key=entry["provider"],
                voice_id=voice_id,
            )
        )
        ctx.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/catalog/{voice_id}/favorite", status_code=status.HTTP_204_NO_CONTENT)
def remove_favorite(
    voice_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9]{1,64}$")],
    ctx: TenantContext = Depends(perm("voice_studio.view", True)),
) -> Response:
    for f in ctx.db.scalars(
        select(VoiceFavorite).where(
            VoiceFavorite.tenant_id == ctx.tenant_id,
            VoiceFavorite.user_id == ctx.user_id,
            VoiceFavorite.voice_id == voice_id,
        )
    ):
        ctx.db.delete(f)
    ctx.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ preview (11.3)


class PreviewIn(_Strict):
    text: Annotated[str, Field(min_length=1, max_length=1000)]
    output: Literal["telephone", "studio"] = "telephone"
    # Either a saved profile (its current draft) or explicit settings.
    profile_id: uuid.UUID | None = None
    provider: Literal["elevenlabs", "kvl_local"] = "elevenlabs"
    model: Annotated[str, Field(max_length=64)] = "eleven_flash_v2_5"
    voice_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9]{0,64}$")] = ""
    language: Literal["multi", "hi", "en"] = "multi"
    settings: VoiceControls = VoiceControls()
    gain_db: Annotated[float, Field(ge=-12, le=6)] = 0.0


@router.get("/preview/usage")
def preview_usage(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> dict[str, Any]:
    return prv.usage(ctx.db, ctx.tenant_id)


@router.post("/preview")
def preview(
    body: PreviewIn,
    ctx: TenantContext = Depends(perm("voice_studio.preview", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    """Generate preview audio once (never stored). No calls, messages or CRM writes."""
    limiter.hit("voice_preview_user", str(ctx.user_id))
    if body.profile_id is not None:
        p = svc.get_profile(ctx, body.profile_id)
        c = ProfileConfig.model_validate(p.draft_config)
        req = prv.PreviewRequest(
            c.provider,
            c.model,
            c.voice_id,
            c.language,
            c.settings,
            c.gain_db,
            body.text,
            body.output,
            p.id,
        )
    else:
        req = prv.PreviewRequest(
            body.provider,
            body.model,
            body.voice_id,
            body.language,
            body.settings,
            body.gain_db,
            body.text,
            body.output,
        )
    audio = prv.generate(ctx.db, ctx.tenant_id, ctx.user_id, req)
    return Response(
        content=audio.data,
        media_type=audio.media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Preview-Id": str(audio.job_id),
            "X-Preview-Remaining": str(audio.remaining),
            "X-Preview-Output": audio.output,
        },
    )


@router.get("/preview/jobs")
def preview_jobs(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> list[dict[str, Any]]:
    """Recent preview usage (diagnostics): no text or audio is ever stored."""
    since = datetime.now(UTC) - timedelta(days=7)
    rows = ctx.db.scalars(
        select(VoicePreviewJob)
        .where(VoicePreviewJob.tenant_id == ctx.tenant_id, VoicePreviewJob.created_at >= since)
        .order_by(VoicePreviewJob.created_at.desc())
        .limit(50)
    )
    return [
        {"id": str(j.id), "voice_id": j.voice_id, "model": j.model_key, "output": j.output, "characters": j.characters,
         "status": j.status, "error_code": j.error_code, "duration_ms": j.duration_ms, "created_at": j.created_at.isoformat()}
        for j in rows
    ]  # fmt: skip


# ------------------------------------------------------------------ profiles (11.4, 11.8)


class ProfileOut(BaseModel):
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
    voice_name: str
    language: str
    model: str
    created_at: datetime
    updated_at: datetime


class ProfileDetail(ProfileOut):
    configuration: dict[str, Any]
    validation_report: dict[str, Any] | None


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    published_at: datetime
    published_by: uuid.UUID | None
    validation_status: str
    change_count: int
    source_version_id: uuid.UUID | None
    current: bool
    voice_name: str
    language: str


class VersionDetail(VersionOut):
    configuration: dict[str, Any]
    capability_snapshot: dict[str, Any]
    validation_report: dict[str, Any]
    change_summary: dict[str, Any]


def _out(ctx: TenantContext, p: VoiceProfile) -> ProfileOut:
    pub = (
        ctx.db.get(VoiceProfileVersion, p.published_version_id) if p.published_version_id else None
    )
    rep = p.validation_report or {}
    cfg = p.draft_config or {}
    return ProfileOut(
        id=p.id, name=p.name, description=p.description, status=p.status, draft_revision=p.draft_revision,
        published_version_id=p.published_version_id, published_version_number=pub.version_number if pub else None,
        draft_differs_from_published=bool(pub is None or diff(pub.configuration, p.draft_config)["count"]),
        validation_status=rep.get("status"), validated_current_draft=p.validated_revision == p.draft_revision,
        voice_name=str(cfg.get("voice_name") or ""), language=str(cfg.get("language") or "multi"),
        model=str(cfg.get("model") or ""), created_at=p.created_at, updated_at=p.updated_at,
    )  # fmt: skip


def _detail(ctx: TenantContext, p: VoiceProfile) -> ProfileDetail:
    ctx.db.refresh(p)
    return ProfileDetail(
        **_out(ctx, p).model_dump(),
        configuration=p.draft_config,
        validation_report=p.validation_report,
    )


def _version(v: VoiceProfileVersion, current: uuid.UUID | None) -> VersionOut:
    return VersionOut(
        id=v.id, version_number=v.version_number, published_at=v.published_at, published_by=v.published_by,
        validation_status=str(v.validation_report.get("status", "")), change_count=int(v.change_summary.get("count", 0)),
        source_version_id=v.source_version_id, current=v.id == current,
        voice_name=str(v.configuration.get("voice_name") or ""), language=str(v.configuration.get("language") or "multi"),
    )  # fmt: skip


class CreateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    description: Annotated[str, Field(max_length=500)] | None = None
    configuration: dict[str, Any] | None = None


@router.get("/profiles", response_model=list[ProfileOut])
def list_profiles(
    ctx: TenantContext = Depends(perm("voice_studio.view")),
    status_: Annotated[
        Literal["draft", "published", "disabled", "archived"] | None, Query(alias="status")
    ] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> list[ProfileOut]:
    return [_out(ctx, p) for p in svc.listing(ctx, status_, q)]


@router.post("/profiles", response_model=ProfileDetail, status_code=status.HTTP_201_CREATED)
def create_profile(
    body: CreateIn, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> ProfileDetail:
    return _detail(ctx, svc.create(ctx, body.name, body.description, body.configuration))


@router.get("/profiles/{profile_id}", response_model=ProfileDetail)
def get_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.view"))
) -> ProfileDetail:
    return _detail(ctx, svc.get_profile(ctx, profile_id))


class MetaIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None


@router.patch("/profiles/{profile_id}", response_model=ProfileDetail)
def update_profile(
    profile_id: uuid.UUID,
    body: MetaIn,
    ctx: TenantContext = Depends(perm("voice_studio.manage", True)),
) -> ProfileDetail:
    return _detail(ctx, svc.update_meta(ctx, profile_id, body.name, body.description))


class DuplicateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)]


@router.post(
    "/profiles/{profile_id}/duplicate",
    response_model=ProfileDetail,
    status_code=status.HTTP_201_CREATED,
)
def duplicate_profile(
    profile_id: uuid.UUID,
    body: DuplicateIn,
    ctx: TenantContext = Depends(perm("voice_studio.manage", True)),
) -> ProfileDetail:
    return _detail(ctx, svc.duplicate(ctx, profile_id, body.name))


class ConfigIn(_Strict):
    revision: int
    configuration: dict[str, Any]


@router.put("/profiles/{profile_id}/configuration", response_model=ProfileDetail)
def save_configuration(
    profile_id: uuid.UUID,
    body: ConfigIn,
    ctx: TenantContext = Depends(perm("voice_studio.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> ProfileDetail:
    limiter.hit("voice_profile_save_user", str(ctx.user_id))
    return _detail(ctx, svc.save_draft(ctx, profile_id, body.configuration, body.revision))


@router.post("/profiles/{profile_id}/validate", response_model=ProfileDetail)
def validate_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> ProfileDetail:
    return _detail(ctx, svc.run_validation(ctx, profile_id))


class PublishIn(_Strict):
    revision: int
    acknowledge_warnings: bool = False


@router.post("/profiles/{profile_id}/publish", response_model=VersionDetail)
def publish_profile(
    profile_id: uuid.UUID,
    body: PublishIn,
    ctx: TenantContext = Depends(perm("voice_studio.publish", True)),
) -> VersionDetail:
    v = svc.publish(
        ctx, profile_id, revision=body.revision, acknowledge_warnings=body.acknowledge_warnings
    )
    return get_version(profile_id, v.id, ctx)


class RollbackIn(_Strict):
    version_id: uuid.UUID


@router.post("/profiles/{profile_id}/rollback", response_model=VersionDetail)
def rollback_profile(
    profile_id: uuid.UUID,
    body: RollbackIn,
    ctx: TenantContext = Depends(perm("voice_studio.publish", True)),
) -> VersionDetail:
    v = svc.rollback(ctx, profile_id, body.version_id)
    return get_version(profile_id, v.id, ctx)


@router.post("/profiles/{profile_id}/disable", response_model=ProfileDetail)
def disable_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> ProfileDetail:
    return _detail(ctx, svc.set_enabled(ctx, profile_id, False))


@router.post("/profiles/{profile_id}/enable", response_model=ProfileDetail)
def enable_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> ProfileDetail:
    return _detail(ctx, svc.set_enabled(ctx, profile_id, True))


@router.post("/profiles/{profile_id}/archive", response_model=ProfileDetail)
def archive_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> ProfileDetail:
    return _detail(ctx, svc.archive(ctx, profile_id))


@router.delete("/profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.manage", True))
) -> Response:
    svc.delete(ctx, profile_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/profiles/{profile_id}/versions", response_model=list[VersionOut])
def list_versions(
    profile_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.view"))
) -> list[VersionOut]:
    p = svc.get_profile(ctx, profile_id)
    return [_version(v, p.published_version_id) for v in svc.versions(ctx, profile_id)]


@router.get("/profiles/{profile_id}/versions/{version_id}", response_model=VersionDetail)
def get_version(
    profile_id: uuid.UUID,
    version_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("voice_studio.view")),
) -> VersionDetail:
    p = svc.get_profile(ctx, profile_id)
    v = svc.get_version(ctx, profile_id, version_id)
    return VersionDetail(
        **_version(v, p.published_version_id).model_dump(), configuration=v.configuration,
        capability_snapshot=v.capability_snapshot, validation_report=v.validation_report, change_summary=v.change_summary,
    )  # fmt: skip


@router.get("/profiles/{profile_id}/diff")
def diff_versions(
    profile_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("voice_studio.view")),
    from_: Annotated[uuid.UUID | None, Query(alias="from")] = None,
    to: uuid.UUID | None = None,
) -> dict[str, Any]:
    p = svc.get_profile(ctx, profile_id)
    left = svc.get_version(ctx, profile_id, from_).configuration if from_ else None
    right = svc.get_version(ctx, profile_id, to).configuration if to else p.draft_config
    return diff(left, right)


@router.get("/bindable")
def bindable(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> list[dict[str, Any]]:
    """Published, enabled profiles with their current version: what an agent can bind."""
    out = []
    for p in svc.listing(ctx, "published", None):
        v = (
            ctx.db.get(VoiceProfileVersion, p.published_version_id)
            if p.published_version_id
            else None
        )
        if v is None:
            continue
        out.append({"profile_id": str(p.id), "name": p.name, "version_id": str(v.id), "version_number": v.version_number,
                    "voice_name": v.configuration.get("voice_name") or "", "language": v.configuration.get("language") or "multi",
                    "model": v.configuration.get("model") or ""})  # fmt: skip
    return out
