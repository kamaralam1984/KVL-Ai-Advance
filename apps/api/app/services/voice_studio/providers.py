# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Per-workspace provider settings (Phase 11.1), ADR-1101.

A workspace can disable a provider or narrow its allowed models; it can never widen
what the platform allows (VOICE_PROVIDER_ALLOWED_MODELS) or see credentials. The
secret is referenced by its setting name only.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_voice_studio import VoiceStudioSettings
from app.services.tenant_audit import record_tenant_event
from app.services.voice_studio import catalog, registry


@dataclass(frozen=True)
class Effective:
    enabled: bool
    allowed_models: tuple[str, ...]
    default_model: str | None


def _row(db: Session, tenant_id: uuid.UUID, provider_key: str) -> VoiceStudioSettings | None:
    row: VoiceStudioSettings | None = db.scalar(
        select(VoiceStudioSettings).where(
            VoiceStudioSettings.tenant_id == tenant_id,
            VoiceStudioSettings.provider_key == provider_key,
        )
    )
    return row


def effective(db: Session, tenant_id: uuid.UUID, provider_key: str) -> Effective:
    p = registry.provider(provider_key)
    if p is None:
        return Effective(False, (), None)
    platform = registry.platform_allowed_models()
    order = [m.model_key for m in p.models if m.model_key in platform]
    row = _row(db, tenant_id, provider_key)
    if row is None:
        default = next(
            (m.model_key for m in p.models if m.runtime_default and m.model_key in platform), None
        )
        return Effective(True, tuple(order), default or (order[0] if order else None))
    chosen = set(row.allowed_models or order)
    allowed = tuple(m for m in order if m in chosen)
    default = (
        row.default_model if row.default_model in allowed else (allowed[0] if allowed else None)
    )
    return Effective(row.enabled, allowed, default)


def provider_view(db: Session, tenant_id: uuid.UUID, provider_key: str) -> dict[str, Any]:
    p = registry.provider(provider_key)
    if p is None:
        raise NotFoundError("Voice provider not found.", code="voice_provider_not_found")
    eff = effective(db, tenant_id, provider_key)
    st = catalog.state(db, provider_key)
    configured = registry.configured(provider_key)
    return {
        "key": p.key,
        "display_name": p.display_name,
        "configured": configured,
        "verified": registry.verified(provider_key),
        "secret_reference": p.secret_env,  # name of the server setting, never the value
        "reason": None if configured else f"{p.secret_env} is not set on the server.",
        "enabled": eff.enabled,
        "allowed_models": list(eff.allowed_models),
        "default_model": eff.default_model,
        "platform_allowed_models": sorted(registry.platform_allowed_models()),
        "catalog": {
            "refreshed_at": st.refreshed_at.isoformat() if st else None,
            "ok": st.ok if st else None,
            "error_code": st.error_code if st else None,
            "voice_count": st.voice_count if st else 0,
            "duration_ms": st.duration_ms if st else None,
        },
        "models": [m.as_dict() for m in p.models],
        "transports": registry.TRANSPORTS,
        "output_formats": {k: v.__dict__ for k, v in registry.OUTPUT_FORMATS.items()},
    }


def update_settings(
    ctx: TenantContext,
    provider_key: str,
    *,
    enabled: bool,
    allowed_models: list[str],
    default_model: str | None,
) -> None:
    ctx.require("voice_studio.settings")
    p = registry.provider(provider_key)
    if p is None:
        raise NotFoundError("Voice provider not found.", code="voice_provider_not_found")
    platform = registry.platform_allowed_models()
    known = {m.model_key for m in p.models}
    bad = [m for m in allowed_models if m not in known or m not in platform]
    if bad:
        raise AppError(
            f"Not available on this platform: {', '.join(sorted(bad))}.",
            code="voice_model_not_allowed",
        )
    if enabled and not allowed_models:
        raise AppError(
            "Allow at least one model, or disable the provider.", code="voice_settings_invalid"
        )
    if default_model is not None and default_model not in allowed_models:
        raise AppError(
            "The default model must be one of the allowed models.", code="voice_settings_invalid"
        )
    row = _row(ctx.db, ctx.tenant_id, provider_key) or VoiceStudioSettings(
        tenant_id=ctx.tenant_id, provider_key=provider_key
    )
    before = {
        "enabled": row.enabled,
        "allowed_models": row.allowed_models,
        "default_model": row.default_model,
    }
    row.enabled, row.allowed_models, row.default_model = (
        enabled,
        list(dict.fromkeys(allowed_models)),
        default_model,
    )
    row.updated_by = ctx.user_id
    ctx.db.add(row)
    record_tenant_event(
        ctx.db, ctx.tenant_id, "voice_studio.provider_settings_updated", actor_user_id=ctx.user_id,
        resource_type="voice_provider", resource_id=None,
        details={"provider": provider_key, "before": before,
                 "after": {"enabled": enabled, "allowed_models": allowed_models, "default_model": default_model}},
    )  # fmt: skip
    ctx.db.commit()
