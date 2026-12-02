# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Voice preview (Phase 11.3), ADR-1101.

- User-triggered only; the text is length-capped (VOICE_PREVIEW_MAX_TEXT_LENGTH) and
  each generation counts against a per-workspace 24 h quota (VOICE_PREVIEW_MAX_REQUESTS)
  because it spends provider characters. Per-user rate limits apply on top.
- One synchronous provider call (`POST /v1/text-to-speech/{voice_id}`). Audio is returned
  once and never stored (retention 0). Cancelling = the browser aborts the request.
- "telephone" mode requests the exact live-call format (8 kHz μ-law), applies the
  profile's server-side gain like the call pipeline does, and wraps it as 16-bit PCM WAV
  so a browser can play it. "studio" mode is MP3 44.1 kHz and is labelled as *not* what
  callers hear.
- The sandbox has no side effects: no calls, messages or CRM writes. Only a usage row
  (no text, no audio) is recorded.
"""

from __future__ import annotations

import struct
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ServiceUnavailableError
from app.db.models_voice_studio import VoicePreviewJob
from app.services.voice.adapters.elevenlabs import LANGUAGE_CODE_MODELS
from app.services.voice.audio.gain import apply_gain, ulaw_decode
from app.services.voice_studio import catalog, providers, registry
from app.services.voice_studio.schema import VoiceControls

Output = Literal["telephone", "studio"]
_FORMAT: Final = {"telephone": "ulaw_8000", "studio": "mp3_44100_128"}
MAX_AUDIO_BYTES: Final = 5 * 1024 * 1024


class QuotaExceededError(AppError):
    status_code = 429
    code = "voice_preview_quota"


@dataclass(frozen=True)
class PreviewRequest:
    provider: str
    model: str
    voice_id: str
    language: str
    settings: VoiceControls
    gain_db: float
    text: str
    output: Output
    profile_id: uuid.UUID | None = None


@dataclass(frozen=True)
class PreviewAudio:
    data: bytes
    media_type: str
    job_id: uuid.UUID
    remaining: int
    output: Output


def ulaw_to_wav(data: bytes, sample_rate: int = 8000) -> bytes:
    pcm = b"".join(struct.pack("<h", ulaw_decode(b)) for b in data)
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
    return header + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm


def used_today(db: Session, tenant_id: uuid.UUID) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    return int(
        db.scalar(
            select(func.count())
            .select_from(VoicePreviewJob)
            .where(
                VoicePreviewJob.tenant_id == tenant_id,
                VoicePreviewJob.created_at >= since,
                VoicePreviewJob.status == "succeeded",
            )
        )
        or 0
    )


def usage(db: Session, tenant_id: uuid.UUID) -> dict[str, int | bool]:
    s = get_settings()
    used = used_today(db, tenant_id)
    failed = int(
        db.scalar(
            select(func.count())
            .select_from(VoicePreviewJob)
            .where(
                VoicePreviewJob.tenant_id == tenant_id,
                VoicePreviewJob.created_at >= datetime.now(UTC) - timedelta(hours=24),
                VoicePreviewJob.status != "succeeded",
            )
        )
        or 0
    )
    return {
        "enabled": s.voice_preview_enabled,
        "used_24h": used,
        "failed_24h": failed,
        "limit_24h": s.voice_preview_max_requests,
        "remaining": max(0, s.voice_preview_max_requests - used),
        "max_text_length": s.voice_preview_max_text_length,
        "retention_s": s.voice_preview_retention_s,
    }


def _check(db: Session, tenant_id: uuid.UUID, req: PreviewRequest) -> registry.ModelCaps:
    s = get_settings()
    if not s.voice_preview_enabled:
        raise ServiceUnavailableError(
            "Voice previews are turned off on this server.", code="voice_preview_disabled"
        )
    text = req.text.strip()
    if not text:
        raise AppError("Enter some text to preview.", code="invalid_voice_preview")
    if len(text) > s.voice_preview_max_text_length:
        raise AppError(f"Preview text is limited to {s.voice_preview_max_text_length} characters.",
                       code="invalid_voice_preview")  # fmt: skip
    p = registry.provider(req.provider)
    m = registry.model(req.provider, req.model)
    if p is None or m is None:
        raise AppError("Unknown provider or model.", code="invalid_voice_preview")
    eff = providers.effective(db, tenant_id, req.provider)
    if not eff.enabled:
        raise AppError(
            f"{p.display_name} is disabled for this workspace.", code="voice_provider_disabled"
        )
    if req.model not in eff.allowed_models:
        raise AppError(
            f"{m.display_name} is not allowed for this workspace.", code="voice_model_not_allowed"
        )
    if not registry.configured(req.provider):
        raise ServiceUnavailableError(
            f"{p.secret_env} is not set on the server.", code="voice_provider_unconfigured"
        )
    e = catalog.entry(db, req.voice_id, req.provider, tenant_id)
    if e is None or e.status != "available":
        raise AppError(
            "Choose a voice from the provider's premade catalog.", code="voice_not_in_catalog"
        )
    for key, rng in m.settings.items():
        if not rng.min <= getattr(req.settings, key) <= rng.max:
            raise AppError(
                f"{rng.label} must be between {rng.min:g} and {rng.max:g}.",
                code="invalid_voice_preview",
            )
    if not registry.GAIN.min <= req.gain_db <= registry.GAIN.max:
        raise AppError("Volume is out of range.", code="invalid_voice_preview")
    if req.language != "multi" and req.language not in m.languages:
        raise AppError(
            f"{m.display_name} does not support this language.", code="invalid_voice_preview"
        )
    return m


def _record(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None, req: PreviewRequest,
            status: str, error: str | None, started: float, size: int | None) -> VoicePreviewJob:  # fmt: skip
    job = VoicePreviewJob(
        tenant_id=tenant_id, user_id=user_id, profile_id=req.profile_id, provider_key=req.provider,
        model_key=req.model, voice_id=req.voice_id, output=req.output, characters=len(req.text.strip()),
        status=status, error_code=error, duration_ms=int((time.monotonic() - started) * 1000),
        audio_bytes=size,
    )  # fmt: skip
    db.add(job)
    db.commit()
    return job


def _synthesize_local(req: PreviewRequest) -> tuple[bytes, tuple[str, str, int] | None]:
    """Self-hosted kvl-tts: telephone = raw 8 kHz μ-law (same path as calls), studio =
    WAV at the voice's native rate. Free: no provider characters are spent."""
    s = get_settings()
    token = registry.api_key("kvl_local") or ""
    body = {"voice_id": req.voice_id, "text": req.text.strip(),
            "format": "ulaw_8000" if req.output == "telephone" else "wav_full",
            "speed": min(1.3, max(0.7, req.settings.speed)), "steadiness": req.settings.stability}  # fmt: skip
    try:
        with httpx.Client(base_url=s.kvl_tts_url, timeout=60.0,
                          transport=catalog._TEST_TRANSPORT["kvl_local"]) as client:  # fmt: skip
            res = client.post(
                "/v1/synthesize", json=body, headers={"Authorization": f"Bearer {token}"}
            )
    except httpx.TimeoutException:
        return b"", ("timeout", "The local TTS service did not answer in time.", 503)
    except httpx.HTTPError:
        return b"", ("unavailable", "Could not reach the local TTS service (kvl-tts).", 503)
    if res.status_code == 401:
        return b"", ("auth_failed", "The local TTS service rejected KVL_TTS_TOKEN.", 502)
    if res.status_code == 404:
        return b"", ("invalid_request", "The local TTS service does not have this voice.", 400)
    if res.status_code != 200 or not res.content or len(res.content) > MAX_AUDIO_BYTES:
        return b"", ("unavailable", "The local TTS service returned no usable audio.", 503)
    return res.content, None


def synthesize(req: PreviewRequest) -> tuple[bytes, tuple[str, str, int] | None]:
    """One provider TTS call (no quota, no record). Returns (raw audio, error)."""
    if req.provider == "kvl_local":
        return _synthesize_local(req)
    key = registry.api_key(req.provider) or ""
    body: dict[str, object] = {
        "text": req.text.strip(),
        "model_id": req.model,
        "voice_settings": {
            "stability": req.settings.stability,
            "similarity_boost": req.settings.similarity_boost,
            "style": req.settings.style,
            "speed": req.settings.speed,
        },
        "apply_text_normalization": "on",
    }
    if req.language != "multi" and req.model in LANGUAGE_CODE_MODELS:
        body["language_code"] = req.language
    error: tuple[str, str, int] | None = None
    data = b""
    try:
        with httpx.Client(base_url=get_settings().elevenlabs_api_base, timeout=20.0,
                          transport=catalog._TEST_TRANSPORT["elevenlabs"]) as client:  # fmt: skip
            res = client.post(
                f"/v1/text-to-speech/{req.voice_id}",
                params={"output_format": _FORMAT[req.output]},
                headers={"xi-api-key": key},
                json=body,
            )
        if res.status_code in (401, 403):
            error = ("auth_failed", "ElevenLabs rejected the API key.", 502)
        elif res.status_code == 429:
            error = (
                "rate_limited",
                "ElevenLabs rate or concurrency limit reached. Try again shortly.",
                503,
            )
        elif 400 <= res.status_code < 500:
            error = ("invalid_request", "ElevenLabs rejected these voice settings.", 400)
        elif res.status_code != 200:
            error = ("unavailable", "ElevenLabs is unavailable.", 503)
        else:
            data = res.content
            if not data or len(data) > MAX_AUDIO_BYTES:
                error = ("protocol_error", "ElevenLabs returned no usable audio.", 502)
    except httpx.TimeoutException:
        error = ("timeout", "ElevenLabs did not answer in time.", 503)
    except httpx.HTTPError:
        error = ("unavailable", "Could not reach ElevenLabs.", 503)
    return data, error


def to_playable(req: PreviewRequest, data: bytes) -> tuple[bytes, str]:
    if req.output == "telephone":
        return ulaw_to_wav(apply_gain(data, req.gain_db)), "audio/wav"
    return data, "audio/wav" if req.provider == "kvl_local" else "audio/mpeg"


def generate(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None, req: PreviewRequest
) -> PreviewAudio:
    _check(db, tenant_id, req)
    limit = get_settings().voice_preview_max_requests
    if used_today(db, tenant_id) >= limit:
        raise QuotaExceededError(f"This workspace used its {limit} previews for the last 24 hours.")
    started = time.monotonic()
    data, error = synthesize(req)
    if error:
        _record(db, tenant_id, user_id, req, "failed", error[0], started, None)
        exc = AppError(error[1], code=f"voice_preview_{error[0]}")
        exc.status_code = error[2]
        raise exc
    audio, media = to_playable(req, data)
    job = _record(db, tenant_id, user_id, req, "succeeded", None, started, len(audio))
    return PreviewAudio(audio, media, job.id, max(0, limit - used_today(db, tenant_id)), req.output)
