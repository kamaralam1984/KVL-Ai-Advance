# ruff: noqa: E501
"""Turn-based voice simulation (Phase 12.5), ADR-1201.

Push-to-talk, not a live stream: the browser records one caller utterance (with explicit
microphone permission), the server transcribes it with Deepgram's pre-recorded API
(same model family as live calls), the text runs through the normal simulator, and the
agent's reply can be synthesized with the session's pinned voice profile in the exact
telephone format. Audio is never stored.

Not covered here (stated in the UI): streaming partials, endpointing / turn detection
and barge-in. Those need the live media path: use a real AI test call (Phase 8).
"""

from __future__ import annotations

import time
import uuid
from datetime import timedelta
from typing import Any, Final

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ServiceUnavailableError
from app.db.models_testing import TestingEvent, TestingSession, TestingTurn
from app.services.testing.engine import event, now
from app.services.voice_studio import catalog, registry
from app.services.voice_studio import preview as vp
from app.services.voice_studio.schema import VoiceControls

MAX_UPLOAD_BYTES: Final = 2 * 1024 * 1024  # ~60 s of compressed speech
AUDIO_TYPES: Final = ("audio/webm", "audio/ogg", "audio/wav", "audio/mpeg", "audio/mp4")


def capabilities(snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    s = get_settings()
    stt = bool(s.deepgram_api_key and s.deepgram_api_key.get_secret_value())
    tts = bool(s.elevenlabs_api_key and s.elevenlabs_api_key.get_secret_value())
    llm = bool(s.anthropic_api_key and s.anthropic_api_key.get_secret_value())
    voice = (snapshot or {}).get("voice")
    return {
        "text_simulation": {"available": True, "model_replies": llm,
                            "reason": None if llm else "ANTHROPIC_API_KEY is not set: platform checks run, the model cannot reply."},
        "voice_input": {"available": stt, "mode": "push-to-talk (pre-recorded STT)",
                        "reason": None if stt else "DEEPGRAM_API_KEY is not set."},
        "voice_output": {"available": tts and (snapshot is None or voice is not None), "format": "μ-law 8 kHz (telephone), played as WAV",
                         "reason": None if tts and (snapshot is None or voice is not None)
                         else ("ELEVENLABS_API_KEY is not set." if not tts else "The agent has no voice profile bound (Agent → Voice tab).")},
        "not_supported": ["streaming partial transcripts", "endpointing / turn detection", "barge-in",
                          "live telephony audio (use an AI test call)"],
        "calls": "never",
    }  # fmt: skip


def _audio_used(db: Session, tenant_id: uuid.UUID) -> int:
    since = now() - timedelta(hours=24)
    return int(db.scalar(select(func.count()).select_from(TestingEvent).where(
        TestingEvent.tenant_id == tenant_id, TestingEvent.occurred_at >= since,
        TestingEvent.event_type.in_(("stt.completed", "tts.completed")))) or 0)  # fmt: skip


def _quota(db: Session, tenant_id: uuid.UUID) -> None:
    limit = get_settings().testing_daily_audio_limit
    if _audio_used(db, tenant_id) >= limit:
        exc = AppError(
            f"This workspace used its {limit} voice test operations for the last 24 hours.",
            code="testing_audio_quota",
        )
        exc.status_code = 429
        raise exc


def transcribe(db: Session, sess: TestingSession, audio: bytes, content_type: str) -> str:
    s = get_settings()
    key = s.deepgram_api_key.get_secret_value() if s.deepgram_api_key else ""
    if not key:
        raise ServiceUnavailableError(
            "DEEPGRAM_API_KEY is not set: voice input is unavailable.",
            code="testing_stt_unavailable",
        )
    ctype = content_type.split(";")[0].strip().lower()
    if ctype not in AUDIO_TYPES:
        raise AppError("Unsupported audio type.", code="invalid_test_audio")
    if not audio or len(audio) > MAX_UPLOAD_BYTES:
        raise AppError(
            "The recording is empty or too long (max about a minute).", code="invalid_test_audio"
        )
    _quota(db, sess.tenant_id)
    language = sess.configuration_snapshot.get("language", "multi")
    started = time.monotonic()
    try:
        with httpx.Client(
            base_url=s.deepgram_api_base,
            timeout=20.0,
            transport=catalog._TEST_TRANSPORT.get("deepgram"),
        ) as client:
            res = client.post("/v1/listen", params={"model": "nova-3", "language": language, "smart_format": "true"},
                              headers={"Authorization": f"Token {key}", "Content-Type": ctype}, content=audio)  # fmt: skip
    except httpx.HTTPError:
        event(db, sess, "stt.failed", "stt", "error", meta={"code": "unavailable"})
        raise ServiceUnavailableError(
            "Could not reach Deepgram.", code="testing_stt_failed"
        ) from None
    ms = (time.monotonic() - started) * 1000
    if res.status_code != 200:
        code = (
            "auth_failed"
            if res.status_code in (401, 403)
            else "rate_limited"
            if res.status_code == 429
            else "failed"
        )
        event(
            db,
            sess,
            "stt.failed",
            "stt",
            "error",
            duration_ms=ms,
            meta={"code": code, "http": res.status_code},
        )
        db.commit()
        raise ServiceUnavailableError(
            f"Deepgram could not transcribe the recording ({code}).", code="testing_stt_failed"
        )
    try:
        alt = res.json()["results"]["channels"][0]["alternatives"][0]
        transcript = str(alt.get("transcript") or "").strip()
        confidence = alt.get("confidence")
    except (ValueError, KeyError, IndexError, TypeError):
        event(
            db, sess, "stt.failed", "stt", "error", duration_ms=ms, meta={"code": "protocol_error"}
        )
        db.commit()
        raise ServiceUnavailableError(
            "Deepgram returned an unreadable result.", code="testing_stt_failed"
        ) from None
    event(db, sess, "stt.completed", "stt", "ok", duration_ms=ms,
          meta={"chars": len(transcript), "confidence": round(float(confidence), 3) if isinstance(confidence, int | float) else None,
                "model": "nova-3", "bytes": len(audio)})  # fmt: skip
    if not transcript:
        db.commit()
        raise AppError(
            "No speech was recognised. Try again closer to the microphone.",
            code="testing_stt_empty",
        )
    return transcript


def turn_audio(db: Session, sess: TestingSession, turn_index: int) -> tuple[bytes, str]:
    voice = sess.configuration_snapshot.get("voice")
    if not voice:
        raise AppError(
            "This agent has no voice profile bound, so there is no voice to play.",
            code="testing_no_voice",
        )
    t = db.scalar(select(TestingTurn).where(TestingTurn.session_id == sess.id, TestingTurn.tenant_id == sess.tenant_id,
                                            TestingTurn.turn_index == turn_index))  # fmt: skip
    if t is None or t.speaker != "agent" or not t.content:
        raise AppError("Only agent turns with text can be played.", code="invalid_test_turn")
    provider = voice.get("provider") or "elevenlabs"
    if not registry.configured(provider):
        p = registry.provider(provider)
        raise ServiceUnavailableError(
            f"{p.secret_env if p else provider} is not set.", code="voice_provider_unconfigured"
        )
    _quota(db, sess.tenant_id)
    req = vp.PreviewRequest(provider=provider, model=voice["model"], voice_id=voice["voice_id"], language=voice["language"],
                            settings=VoiceControls(**voice["settings"]), gain_db=float(voice["gain_db"]),
                            text=t.content[:1000], output="telephone")  # fmt: skip
    started = time.monotonic()
    data, error = vp.synthesize(req)
    ms = (time.monotonic() - started) * 1000
    if error:
        event(
            db,
            sess,
            "tts.failed",
            "tts",
            "error",
            duration_ms=ms,
            turn=turn_index,
            meta={"code": error[0]},
        )
        db.commit()
        exc = AppError(error[1], code=f"testing_tts_{error[0]}")
        exc.status_code = error[2]
        raise exc
    audio, media = vp.to_playable(req, data)
    event(db, sess, "tts.completed", "tts", "ok", duration_ms=ms, turn=turn_index,
          meta={"model": voice["model"], "format": "ulaw_8000", "voice_profile_version": voice["version_number"], "bytes": len(data)})  # fmt: skip
    db.commit()
    return audio, media
