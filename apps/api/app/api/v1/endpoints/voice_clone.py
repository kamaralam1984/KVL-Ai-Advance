# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/voice-studio/my-voice/* — own-voice studio (ADR-1103).

Consent, line-by-line recording with measured quality, playback and the training dataset
export. Recording, playback and export are for the speaker only (their own voice).
"""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Path, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_voice_clone import VoiceCloneProject
from app.services.voice_clone import service as svc
from app.services.voice_clone.script import LINES, SCRIPT_VERSION

router = APIRouter(
    prefix="/tenants/{tenant_id}/voice-studio/my-voice",
    tags=["voice-clone"],
    dependencies=[Depends(enforce_trusted_origin)],
)
LineId = Annotated[str, Path(pattern=r"^[a-z0-9]{2,4}-[0-9]{3}$")]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=80)]
    language: str = "hi"


class RevokeIn(_Strict):
    reason: Annotated[str, Field(max_length=300)] | None = None


def _rec(r: Any) -> dict[str, Any]:
    return {"line_id": r.line_id, "duration_ms": r.duration_ms, "peak_dbfs": r.peak_dbfs, "rms_dbfs": r.rms_dbfs,
            "noise_dbfs": r.noise_dbfs, "snr_db": r.snr_db, "clipped_pct": r.clipped_pct, "verdict": r.verdict,
            "issues": r.issues, "attempts": r.attempts, "updated_at": r.updated_at.isoformat()}  # fmt: skip


def _out(ctx: TenantContext, p: VoiceCloneProject, *, full: bool = False) -> dict[str, Any]:
    is_speaker = p.speaker_user_id == ctx.user_id
    c = svc.consent_of(ctx, p)
    d: dict[str, Any] = {"id": str(p.id), "name": p.name, "language": p.language, "status": p.status, "script_version": p.script_version,
                         "is_speaker": is_speaker, "created_at": p.created_at.isoformat(),
                         "revoked_at": p.revoked_at.isoformat() if p.revoked_at else None,
                         "consent": {"speaker_name": c.speaker_name, "recorded_at": c.created_at.isoformat(), "verification": c.verification,
                                     "duration_ms": c.duration_ms} if c else None,
                         "progress": svc.progress(ctx, p),
                         "model": {"voice_id": p.model_voice_id, "uploaded_at": p.model_uploaded_at.isoformat() if p.model_uploaded_at else None,
                                   **(p.model_meta or {})} if p.model_voice_id else None}  # fmt: skip
    if full and is_speaker:
        d["consent_code"] = p.consent_code if p.status == "consent_pending" else None
        recs = svc.recordings(ctx, p)
        d["lines"] = [
            {"id": lid, "text": text, "recording": _rec(recs[lid]) if lid in recs else None}
            for lid, text in LINES
        ]
    return d


@router.get("")
def list_projects(ctx: TenantContext = Depends(perm("voice_studio.view"))) -> dict[str, Any]:
    return {
        "items": [_out(ctx, p) for p in svc.listing(ctx)],
        "script_version": SCRIPT_VERSION,
        "script_lines": len(LINES),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(
    body: CreateIn,
    ctx: TenantContext = Depends(perm("voice_studio.view", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("voice_clone_write_user", str(ctx.user_id))
    return _out(ctx, svc.create(ctx, body.name, body.language), full=True)


@router.get("/{project_id}")
def project(
    project_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice_studio.view"))
) -> dict[str, Any]:
    return _out(ctx, svc.get(ctx, project_id), full=True)


@router.get("/{project_id}/consent-statement")
def consent_statement(
    project_id: uuid.UUID,
    name: Annotated[str, Field(min_length=2, max_length=120)],
    ctx: TenantContext = Depends(perm("voice_studio.view")),
) -> dict[str, Any]:
    p = svc.get(ctx, project_id)
    if p.speaker_user_id != ctx.user_id or p.status != "consent_pending":
        raise AppError(
            "Consent can only be recorded once, by the speaker.", code="voice_consent_exists"
        )
    return {
        "statement": svc.statement(" ".join(name.split())[:120], p.consent_code),
        "code": p.consent_code,
    }


async def _read(upload: UploadFile) -> bytes:
    data = await upload.read(svc.MAX_UPLOAD_BYTES + 1)
    if len(data) > svc.MAX_UPLOAD_BYTES:
        raise AppError("The recording is too large.", code="voice_audio_too_large")
    return data


@router.post("/{project_id}/consent", status_code=status.HTTP_201_CREATED)
async def consent(project_id: uuid.UUID, audio: Annotated[UploadFile, File()], speaker_name: Annotated[str, Form(max_length=120)],
                  attestation: Annotated[str, Form(max_length=500)], ctx: TenantContext = Depends(perm("voice_studio.view", True)),
                  limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("voice_clone_write_user", str(ctx.user_id))
    try:
        attest = json.loads(attestation)
    except ValueError:
        raise AppError("Invalid attestation.", code="voice_consent_attestation") from None
    if not isinstance(attest, dict):
        raise AppError("Invalid attestation.", code="voice_consent_attestation")
    data = await _read(audio)
    svc.record_consent(
        ctx,
        project_id,
        speaker_name=speaker_name,
        data=data,
        attest={k: v is True for k, v in attest.items()},
    )
    return _out(ctx, svc.get(ctx, project_id), full=True)


@router.put("/{project_id}/lines/{line_id}")
async def save_line(project_id: uuid.UUID, line_id: LineId, audio: Annotated[UploadFile, File()],
                    ctx: TenantContext = Depends(perm("voice_studio.view", True)), limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("voice_clone_upload_user", str(ctx.user_id))
    r = svc.save_line(ctx, project_id, line_id, await _read(audio))
    p = svc.get(ctx, project_id)
    return {"recording": _rec(r), "progress": svc.progress(ctx, p)}


@router.get("/{project_id}/lines/{line_id}/audio")
def line_audio(
    project_id: uuid.UUID, line_id: LineId, ctx: TenantContext = Depends(perm("voice_studio.view"))
) -> Response:
    return Response(
        svc.line_audio(ctx, project_id, line_id),
        media_type="audio/wav",
        headers={"Cache-Control": "private, no-store"},
    )


@router.delete("/{project_id}/lines/{line_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_line(
    project_id: uuid.UUID,
    line_id: LineId,
    ctx: TenantContext = Depends(perm("voice_studio.view", True)),
) -> Response:
    svc.delete_line(ctx, project_id, line_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/dataset")
def dataset(
    project_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("voice_studio.view")),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    limiter.hit("voice_clone_export_user", str(ctx.user_id))
    data, name = svc.export_zip(ctx, project_id)
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/{project_id}/model")
async def upload_model(project_id: uuid.UUID, model: Annotated[UploadFile, File()], ctx: TenantContext = Depends(perm("voice_studio.view", True)),
                       limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("voice_clone_write_user", str(ctx.user_id))
    data = await model.read(svc.MAX_MODEL_ZIP_BYTES + 1)
    return _out(ctx, svc.upload_model(ctx, project_id, data), full=True)


@router.post("/{project_id}/revoke")
def revoke(
    project_id: uuid.UUID,
    body: RevokeIn,
    ctx: TenantContext = Depends(perm("voice_studio.view", True)),
) -> dict[str, Any]:
    return _out(ctx, svc.revoke(ctx, project_id, body.reason))
