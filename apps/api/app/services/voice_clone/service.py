# ruff: noqa: E501
"""Own-voice studio (ADR-1103): consent, line-by-line recording with measured quality,
and a training dataset export (Piper / LJSpeech layout).

Rules (server-enforced):
- A project belongs to one speaker (the user who created it). Only that user can record
  consent, record lines, or export the dataset: it is *their* voice. Admins can see the
  progress and revoke, never record or download someone's voice.
- Consent first: a live recording of a fixed statement that includes a one-time code,
  plus a typed attestation. The consent row is immutable. The spoken code is not checked
  automatically (no speech recognition is used here); the recording is kept for audit and
  `verification` says so.
- Revoking deletes every recording file and stops further use. There is no path to
  record or upload someone else's voice.
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import re
import secrets
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_voice_clone import VoiceCloneConsent, VoiceCloneProject, VoiceCloneRecording
from app.services.tenant_audit import record_tenant_event
from app.services.voice_clone import audio as au
from app.services.voice_clone.script import BY_ID, LINES, MIN_LINES_FOR_TRAINING, SCRIPT_VERSION

MAX_PROJECTS_PER_USER: Final = 3
MAX_MODEL_ZIP_BYTES: Final = 200 * 1024 * 1024
# Commercial use is decided by the base checkpoint the voice was fine-tuned from
# (see services/tts/training/kvl_train.py); unknown bases fail closed.
BASE_COMMERCIAL: Final = {"ljspeech": True, "rohan": False}
MAX_UPLOAD_BYTES: Final = 2 * 1024 * 1024
MIN_CONSENT_S: Final = 4.0
_KEY: Final = re.compile(r"^[0-9a-f-]{36}/[0-9a-f-]{36}/(consent|lines)/[0-9a-f-]{36}\.wav$")


def now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ storage


def _root() -> Path:
    return Path(get_settings().voice_data_dir).resolve()


def _path(tenant_id: uuid.UUID, key: str) -> Path:
    if not _KEY.match(key) or not key.startswith(f"{tenant_id}/"):
        raise NotFoundError("Recording not found.", code="voice_recording_not_found")
    p = (_root() / key).resolve()
    if not p.is_relative_to(_root() / str(tenant_id)):
        raise NotFoundError("Recording not found.", code="voice_recording_not_found")
    return p


def _put(tenant_id: uuid.UUID, project_id: uuid.UUID, kind: str, data: bytes) -> str:
    key = f"{tenant_id}/{project_id}/{kind}/{uuid.uuid4()}.wav"
    p = _path(tenant_id, key)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(p)
    return key


def _delete(tenant_id: uuid.UUID, key: str) -> None:
    with contextlib.suppress(NotFoundError):
        _path(tenant_id, key).unlink(missing_ok=True)


def read(tenant_id: uuid.UUID, key: str) -> bytes:
    try:
        return _path(tenant_id, key).read_bytes()
    except FileNotFoundError:
        raise NotFoundError("Recording not found.", code="voice_recording_not_found") from None


# ------------------------------------------------------------------ projects


def _audit(ctx: TenantContext, event: str, p: VoiceCloneProject, **details: Any) -> None:
    record_tenant_event(ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id, resource_type="voice_clone_project",
                        resource_id=p.id, details=details)  # fmt: skip


def get(ctx: TenantContext, project_id: uuid.UUID) -> VoiceCloneProject:
    p = ctx.db.scalar(
        select(VoiceCloneProject).where(
            VoiceCloneProject.tenant_id == ctx.tenant_id, VoiceCloneProject.id == project_id
        )
    )
    # Visible to the speaker, and to voice-studio managers (progress only).
    if p is None or (p.speaker_user_id != ctx.user_id and not ctx.can("voice_studio.manage")):
        raise NotFoundError("Voice project not found.", code="voice_project_not_found")
    return p


def _speaker_only(ctx: TenantContext, p: VoiceCloneProject) -> None:
    if p.speaker_user_id != ctx.user_id:
        raise ForbiddenError(
            "Only the person whose voice this is can do this.", code="voice_not_speaker"
        )


def _active(p: VoiceCloneProject) -> None:
    if p.status == "revoked":
        raise AppError("This voice project was revoked.", code="voice_project_revoked")


def listing(ctx: TenantContext) -> list[VoiceCloneProject]:
    stmt = select(VoiceCloneProject).where(VoiceCloneProject.tenant_id == ctx.tenant_id)
    if not ctx.can("voice_studio.manage"):
        stmt = stmt.where(VoiceCloneProject.speaker_user_id == ctx.user_id)
    return list(ctx.db.scalars(stmt.order_by(VoiceCloneProject.created_at.desc())))


def create(ctx: TenantContext, name: str, language: str = "hi") -> VoiceCloneProject:
    ctx.require("voice_studio.view")
    name = " ".join(name.split())[:80]
    if len(name) < 2:
        raise AppError("Give the project a name.", code="invalid_voice_project")
    if language != "hi":
        raise AppError(
            "The recording script is available in Hindi (Hinglish) for now.",
            code="invalid_voice_project",
        )
    n = ctx.db.scalar(select(func.count()).select_from(VoiceCloneProject).where(
        VoiceCloneProject.tenant_id == ctx.tenant_id, VoiceCloneProject.speaker_user_id == ctx.user_id,
        VoiceCloneProject.status != "revoked"))  # fmt: skip
    if (n or 0) >= MAX_PROJECTS_PER_USER:
        raise AppError(
            f"At most {MAX_PROJECTS_PER_USER} active voice projects per person.",
            code="voice_project_limit",
        )
    p = VoiceCloneProject(tenant_id=ctx.tenant_id, speaker_user_id=ctx.user_id, name=name, language=language,
                          script_version=SCRIPT_VERSION, status="consent_pending", consent_code=f"{secrets.randbelow(10**6):06d}")  # fmt: skip
    ctx.db.add(p)
    ctx.db.flush()
    _audit(ctx, "voice_clone.project_created", p, name=name)
    ctx.db.commit()
    return p


def statement(speaker_name: str, code: str) -> str:
    spoken = " ".join(code)
    return (f"मैं {speaker_name}, अपनी मर्ज़ी से अपनी आवाज़ रिकॉर्ड कर रहा या रही हूँ, ताकि इससे मेरी एक सिंथेटिक आवाज़ बनाई जा सके। "
            f"यह मेरी अपनी आवाज़ है। मेरा पुष्टि कोड है {spoken}।")  # fmt: skip


def record_consent(
    ctx: TenantContext,
    project_id: uuid.UUID,
    *,
    speaker_name: str,
    data: bytes,
    attest: dict[str, bool],
) -> VoiceCloneConsent:
    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    _active(p)
    if p.status != "consent_pending":
        raise AppError(
            "Consent was already recorded for this project.", code="voice_consent_exists"
        )
    required = ("own_voice", "voluntary", "understands_use", "can_revoke")
    if not all(attest.get(k) is True for k in required):
        raise AppError(
            "Confirm every statement before recording consent.", code="voice_consent_attestation"
        )
    speaker_name = " ".join(speaker_name.split())[:120]
    if len(speaker_name) < 2:
        raise AppError("Enter your full name.", code="voice_consent_name")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError("The recording is too large.", code="voice_audio_too_large")
    try:
        q = au.measure(au.parse_wav(data))
    except au.AudioError as exc:
        raise AppError(str(exc), code="voice_audio_invalid") from None
    if q.duration_ms < MIN_CONSENT_S * 1000 or "Almost no speech detected." in q.issues:
        raise AppError(
            "Read the whole consent statement aloud (it should take at least a few seconds).",
            code="voice_consent_too_short",
        )
    key = _put(ctx.tenant_id, p.id, "consent", data)
    c = VoiceCloneConsent(tenant_id=ctx.tenant_id, project_id=p.id, speaker_user_id=ctx.user_id, speaker_name=speaker_name,
                          statement=statement(speaker_name, p.consent_code), code=p.consent_code, audio_key=key,
                          audio_sha256=hashlib.sha256(data).hexdigest(), duration_ms=q.duration_ms,
                          attestation={**{k: True for k in required}, "at": now().isoformat()},
                          verification="self_attested")  # fmt: skip
    ctx.db.add(c)
    p.status = "recording"
    _audit(
        ctx,
        "voice_clone.consent_recorded",
        p,
        duration_ms=q.duration_ms,
        verification="self_attested",
    )
    ctx.db.commit()
    return c


def consent_of(ctx: TenantContext, p: VoiceCloneProject) -> VoiceCloneConsent | None:
    return ctx.db.scalar(
        select(VoiceCloneConsent).where(
            VoiceCloneConsent.tenant_id == ctx.tenant_id, VoiceCloneConsent.project_id == p.id
        )
    )


# ------------------------------------------------------------------ recordings


def recordings(ctx: TenantContext, p: VoiceCloneProject) -> dict[str, VoiceCloneRecording]:
    return {r.line_id: r for r in ctx.db.scalars(select(VoiceCloneRecording).where(
        VoiceCloneRecording.tenant_id == ctx.tenant_id, VoiceCloneRecording.project_id == p.id))}  # fmt: skip


def save_line(
    ctx: TenantContext, project_id: uuid.UUID, line_id: str, data: bytes
) -> VoiceCloneRecording:
    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    _active(p)
    if p.status != "recording":
        raise AppError("Record your consent first.", code="voice_consent_required")
    text = BY_ID.get(line_id)
    if text is None:
        raise NotFoundError("Unknown script line.", code="voice_line_not_found")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError("The recording is too large.", code="voice_audio_too_large")
    try:
        q = au.measure(au.parse_wav(data), text_chars=len(text))
    except au.AudioError as exc:
        raise AppError(str(exc), code="voice_audio_invalid") from None
    key = _put(ctx.tenant_id, p.id, "lines", data)
    r = recordings(ctx, p).get(line_id)
    old_key = r.audio_key if r else None
    if r is None:
        r = VoiceCloneRecording(
            tenant_id=ctx.tenant_id, project_id=p.id, line_id=line_id, attempts=1
        )
        ctx.db.add(r)
    else:
        r.attempts += 1
    r.line_text, r.audio_key, r.audio_sha256 = text, key, hashlib.sha256(data).hexdigest()
    r.duration_ms, r.peak_dbfs, r.rms_dbfs, r.noise_dbfs = (
        q.duration_ms,
        q.peak_dbfs,
        q.rms_dbfs,
        q.noise_dbfs,
    )
    r.snr_db, r.clipped_pct, r.verdict, r.issues = q.snr_db, q.clipped_pct, q.verdict, q.issues
    ctx.db.commit()
    if old_key:
        _delete(ctx.tenant_id, old_key)
    return r


def delete_line(ctx: TenantContext, project_id: uuid.UUID, line_id: str) -> None:
    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    r = recordings(ctx, p).get(line_id)
    if r is None:
        raise NotFoundError("No recording for this line.", code="voice_recording_not_found")
    key = r.audio_key
    ctx.db.delete(r)
    ctx.db.commit()
    _delete(ctx.tenant_id, key)


def line_audio(ctx: TenantContext, project_id: uuid.UUID, line_id: str) -> bytes:
    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    r = recordings(ctx, p).get(line_id)
    if r is None:
        raise NotFoundError("No recording for this line.", code="voice_recording_not_found")
    return read(ctx.tenant_id, r.audio_key)


def progress(ctx: TenantContext, p: VoiceCloneProject) -> dict[str, Any]:
    recs = recordings(ctx, p)
    usable = [r for r in recs.values() if r.verdict != "fail"]
    return {"total_lines": len(LINES), "recorded": len(recs), "usable": len(usable),
            "failed": sum(1 for r in recs.values() if r.verdict == "fail"),
            "usable_minutes": round(sum(r.duration_ms for r in usable) / 60000, 1),
            "min_lines_for_training": MIN_LINES_FOR_TRAINING,
            "ready_for_training": len(usable) >= MIN_LINES_FOR_TRAINING}  # fmt: skip


# ------------------------------------------------------------------ export + revoke

README: Final = """KVL AI CALL — own-voice training dataset
========================================

Speaker: {speaker}   Project: {project}   Script: {script}   Exported: {at}
Clips: {clips}  ({minutes} minutes)   Format: 22050 Hz mono 16-bit WAV

Layout (Piper / LJSpeech style):
  wavs/<line_id>.wav
  metadata.csv     <line_id>.wav|<text>   (pipe-separated, UTF-8, Devanagari)
  consent.json     the recorded consent (statement, attestation, time)

This dataset is the speaker's own voice, recorded with their consent. Use it only to
build that speaker's voice. Delete it if the speaker revokes consent.

Next step: train a Piper voice on a free GPU (Kaggle or Colab) with the KVL training
notebook, then upload the resulting model to KVL AI CALL (Voice Studio > My voice).
"""


def export_zip(ctx: TenantContext, project_id: uuid.UUID) -> tuple[bytes, str]:
    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    _active(p)
    c = consent_of(ctx, p)
    if c is None:
        raise AppError("Record your consent first.", code="voice_consent_required")
    recs = sorted(
        (r for r in recordings(ctx, p).values() if r.verdict != "fail"), key=lambda r: r.line_id
    )
    if len(recs) < 20:
        raise AppError(
            "Record at least 20 usable lines before exporting.", code="voice_dataset_too_small"
        )
    buf = io.BytesIO()
    meta = io.StringIO()
    w = csv.writer(
        meta, delimiter="|", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n"
    )
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for r in recs:
            z.writestr(f"wavs/{r.line_id}.wav", read(ctx.tenant_id, r.audio_key))
            # Piper's CSV: first column is the audio *file name* inside --data.audio_dir.
            w.writerow([f"{r.line_id}.wav", r.line_text.replace("|", " ")])
        z.writestr("metadata.csv", meta.getvalue())
        z.writestr("consent.json", json.dumps({"speaker_name": c.speaker_name, "statement": c.statement, "attestation": c.attestation,
                                               "verification": c.verification, "recorded_at": c.created_at.isoformat(),
                                               "consent_audio_sha256": c.audio_sha256, "project": p.name,
                                               "script_version": p.script_version}, ensure_ascii=False, indent=2))  # fmt: skip
        minutes = round(sum(r.duration_ms for r in recs) / 60000, 1)
        z.writestr("README.txt", README.format(speaker=c.speaker_name, project=p.name, script=p.script_version,
                                               at=now().isoformat(timespec="minutes"), clips=len(recs), minutes=minutes))  # fmt: skip
    _audit(ctx, "voice_clone.dataset_exported", p, clips=len(recs))
    ctx.db.commit()
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", p.name).strip("-")[:40] or "voice"
    return buf.getvalue(), f"kvl-voice-dataset-{safe}.zip"


def revoke(ctx: TenantContext, project_id: uuid.UUID, reason: str | None) -> VoiceCloneProject:
    p = get(ctx, project_id)
    if p.speaker_user_id != ctx.user_id:
        ctx.require("voice_studio.manage")
    if p.status == "revoked":
        return p
    keys = [r.audio_key for r in recordings(ctx, p).values()]
    for r in recordings(ctx, p).values():
        ctx.db.delete(r)
    _remove_model(ctx, p)  # the trained voice stops working everywhere at once
    p.status, p.revoked_at, p.revoked_reason = (
        "revoked",
        now(),
        (reason or "").strip()[:300] or None,
    )
    _audit(ctx, "voice_clone.revoked", p, deleted_recordings=len(keys))
    ctx.db.commit()
    for k in keys:
        _delete(ctx.tenant_id, k)
    c = consent_of(ctx, p)
    if c is not None:  # the consent *record* stays (immutable audit); its audio is deleted
        _delete(ctx.tenant_id, c.audio_key)
    shutil.rmtree(_root() / str(ctx.tenant_id) / str(p.id) / "lines", ignore_errors=True)
    return p


# ------------------------------------------------------------------ trained model (step 3)


class ModelError(AppError):
    pass


def _tts() -> tuple[str, str]:
    s = get_settings()
    token = s.kvl_tts_token.get_secret_value() if s.kvl_tts_token else ""
    if not s.kvl_tts_url or not token:
        raise AppError(
            "The self-hosted TTS service is not configured (KVL_TTS_URL / KVL_TTS_TOKEN).",
            code="voice_tts_unconfigured",
        )
    return s.kvl_tts_url, token


def model_voice_id(p: VoiceCloneProject) -> str:
    return f"kvl{p.id.hex[:20]}"


def upload_model(ctx: TenantContext, project_id: uuid.UUID, data: bytes) -> VoiceCloneProject:
    """Install the speaker's trained voice (kvl-voice-model zip from kvl_train.py) in the
    self-hosted TTS service, visible to this workspace only."""
    import httpx

    from app.db.models_voice_studio import VoiceCatalogEntry
    from app.services.voice.adapters import kvl_local

    p = get(ctx, project_id)
    _speaker_only(ctx, p)
    _active(p)
    c = consent_of(ctx, p)
    if c is None:
        raise AppError("Record your consent first.", code="voice_consent_required")
    if len(data) > MAX_MODEL_ZIP_BYTES:
        raise ModelError("The model zip is too large.", code="voice_model_too_large")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            if not {"model.onnx", "model.onnx.json", "kvl-voice.json"} <= names:
                raise ModelError(
                    "This is not a KVL voice model zip (model.onnx, model.onnx.json, kvl-voice.json).",
                    code="voice_model_invalid",
                )
            meta = json.loads(z.read("kvl-voice.json"))
            onnx = z.read("model.onnx")
            config = z.read("model.onnx.json")
    except (zipfile.BadZipFile, ValueError, KeyError):
        raise ModelError(
            "The file is not a valid KVL voice model zip.", code="voice_model_invalid"
        ) from None
    if meta.get("kind") != "kvl-voice-model" or meta.get("language") != "hi":
        raise ModelError(
            "Unsupported voice model (expected a Hindi kvl-voice-model).",
            code="voice_model_invalid",
        )
    # The model must come from THIS project's consented dataset.
    if meta.get("consent_audio_sha256") != c.audio_sha256:
        raise ModelError(
            "This model was not trained from this project's consented dataset.",
            code="voice_model_consent_mismatch",
        )
    if meta.get("onnx_sha256") and meta["onnx_sha256"] != hashlib.sha256(onnx).hexdigest():
        raise ModelError(
            "The model file is corrupted (checksum mismatch).", code="voice_model_invalid"
        )
    base = str(meta.get("base") or "")
    commercial = BASE_COMMERCIAL.get(base, False)
    licence = f"Speaker's own recordings with recorded consent ({c.speaker_name}). Base: {base or 'unknown'}" + (
        "" if commercial else " (non-commercial base licence)")  # fmt: skip
    vid = model_voice_id(p)
    url, token = _tts()
    info = {"name": f"{p.name} (my voice)", "language": "hi", "licence": licence, "commercial": commercial,
            "tenant_id": str(ctx.tenant_id), "description": f"Trained voice of {c.speaker_name}."}  # fmt: skip
    try:
        with httpx.Client(
            base_url=url, timeout=180.0, transport=kvl_local._SYNC_TEST_TRANSPORT["kvl_local"]
        ) as client:
            res = client.put(f"/v1/voices/{vid}", headers={"Authorization": f"Bearer {token}"},
                             files={"model": ("model.onnx", onnx, "application/octet-stream"),
                                    "config": ("model.onnx.json", config, "application/json")},
                             data={"meta": json.dumps(info, ensure_ascii=False)})  # fmt: skip
    except httpx.HTTPError:
        raise AppError(
            "Could not reach the self-hosted TTS service.", code="voice_tts_unavailable"
        ) from None
    if res.status_code == 422:
        raise ModelError(
            "The TTS service rejected the model: it could not be loaded or did not speak.",
            code="voice_model_rejected",
        )
    if res.status_code != 200:
        raise AppError(
            "The self-hosted TTS service could not install the model.", code="voice_tts_unavailable"
        )
    e = ctx.db.scalar(
        select(VoiceCatalogEntry).where(
            VoiceCatalogEntry.provider_key == "kvl_local", VoiceCatalogEntry.voice_id == vid
        )
    )
    data_ = {"voice_id": vid, "name": info["name"], "category": "self_hosted", "description": info["description"],
             "labels": {}, "languages": [{"language": "hi", "locale": None, "accent": None, "model_id": "piper"}],
             "models": ["piper"], "sample_url": None, "licence": licence, "commercial": commercial, "source": "custom"}  # fmt: skip
    if e is None:
        e = VoiceCatalogEntry(provider_key="kvl_local", voice_id=vid, tenant_id=ctx.tenant_id)
        ctx.db.add(e)
    e.name, e.data, e.status, e.verified_at = str(info["name"]), data_, "available", now()
    p.model_voice_id, p.model_uploaded_at = vid, now()
    p.model_meta = {k: meta.get(k) for k in ("base", "epoch", "audio_minutes", "trained_at", "engine", "dataset_sha256")} | {
        "commercial": commercial, "licence": licence}  # fmt: skip
    _audit(
        ctx,
        "voice_clone.model_installed",
        p,
        voice_id=vid,
        base=base,
        commercial=commercial,
        epoch=meta.get("epoch"),
    )
    ctx.db.commit()
    return p


def _remove_model(ctx: TenantContext, p: VoiceCloneProject) -> None:
    import httpx

    from app.db.models_voice_studio import VoiceCatalogEntry
    from app.services.voice.adapters import kvl_local

    if not p.model_voice_id:
        return
    e = ctx.db.scalar(select(VoiceCatalogEntry).where(VoiceCatalogEntry.provider_key == "kvl_local",
                                                      VoiceCatalogEntry.voice_id == p.model_voice_id))  # fmt: skip
    if e is not None:
        e.status = "removed"
    try:
        url, token = _tts()
        with httpx.Client(
            base_url=url, timeout=30.0, transport=kvl_local._SYNC_TEST_TRANSPORT["kvl_local"]
        ) as client:
            client.delete(
                f"/v1/voices/{p.model_voice_id}", headers={"Authorization": f"Bearer {token}"}
            )
    except (AppError, httpx.HTTPError):
        pass  # the catalog entry is removed either way, so the voice cannot be bound or used
