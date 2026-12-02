# ruff: noqa: E501
"""Transcript ingestion and normalisation (spec §7).

Sources, in order of trust (an existing current transcript is never re-made unless a
reprocess asks for it):
1. `voice_session` — AI calls: the Phase 8 runtime's final turns (caller / AI), already
   redacted at capture; speakers are known.
2. `recording_stt` — call-center recordings (Phase 15) sent to Deepgram's pre-recorded
   API, only when the tenant enabled transcription and a key is configured. Diarization
   speakers stay "speaker_1/2…": the agent/customer mapping is not guessed.
3. `upload` — a transcript an authorised user uploads.

Only provider-supplied confidence values are stored; none are invented.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Final

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models_callcenter import CallCenterRecording
from app.db.models_intelligence import CallTranscript, IntelligenceSettings, TranscriptSegment
from app.db.models_telephony import TelephonyCall, TelephonyProvider
from app.db.models_voice import VoiceSession, VoiceTurn
from app.services.intelligence import redaction

logger = logging.getLogger("kvl.intelligence")
DEEPGRAM_URL: Final = "https://api.deepgram.com/v1/listen"
DEEPGRAM_MODEL: Final = "nova-3"
MAX_SEGMENTS: Final = 2000
MAX_SEGMENT_CHARS: Final = 4000
_TEST_TRANSPORT: dict[str, httpx.BaseTransport | None] = {"deepgram": None}


class TranscriptUnavailableError(Exception):
    """No usable source. `code` is shown to users; nothing is invented."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


@dataclass
class RawSegment:
    speaker: str
    text: str
    start_ms: int | None = None
    end_ms: int | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def policy_for(s: IntelligenceSettings) -> redaction.Policy:
    return redaction.Policy(phone=s.redact_phone, email=s.redact_email, payment=s.redact_payment, gov_id=s.redact_gov_id,
                            custom=tuple((p.get("label", "REDACTED"), p["pattern"]) for p in s.custom_patterns if p.get("pattern")))  # fmt: skip


def current(db: Session, tenant_id: uuid.UUID, call_id: uuid.UUID) -> CallTranscript | None:
    return db.scalar(select(CallTranscript).where(CallTranscript.tenant_id == tenant_id, CallTranscript.call_id == call_id,
                                                  CallTranscript.is_current.is_(True)))  # fmt: skip


def segments(db: Session, t: CallTranscript) -> list[TranscriptSegment]:
    return list(db.scalars(select(TranscriptSegment).where(TranscriptSegment.tenant_id == t.tenant_id, TranscriptSegment.transcript_id == t.id)
                           .order_by(TranscriptSegment.segment_index)))  # fmt: skip


def store(db: Session, call: TelephonyCall, s: IntelligenceSettings, *, source: str, raw: list[RawSegment], language: str | None,
          provider: str | None, provider_ref: str | None, meta: dict[str, Any], status: str = "completed",
          created_by: uuid.UUID | None = None) -> CallTranscript:  # fmt: skip
    """New transcript version (the previous one stays, no longer current)."""
    raw = [r for r in raw if r.text.strip()][:MAX_SEGMENTS]
    prev = db.scalar(select(CallTranscript.version).where(CallTranscript.tenant_id == call.tenant_id, CallTranscript.call_id == call.id)
                     .order_by(CallTranscript.version.desc()).limit(1))  # fmt: skip
    db.execute(update(CallTranscript).where(CallTranscript.tenant_id == call.tenant_id, CallTranscript.call_id == call.id)
               .values(is_current=False))  # fmt: skip
    pol = policy_for(s)
    counts: dict[str, int] = {}
    t = CallTranscript(tenant_id=call.tenant_id, call_id=call.id, source=source, language=language, status=status, version=(prev or 0) + 1,
                       is_current=True, provider=provider, provider_reference=provider_ref, redaction_version=redaction.VERSION,
                       transcript_metadata={**meta, "segments": len(raw)}, created_by=created_by)  # fmt: skip
    db.add(t)
    db.flush()
    for i, r in enumerate(raw):
        text = r.text.strip()[:MAX_SEGMENT_CHARS]
        red = redaction.redact(text, pol)
        for k, v in red.counts.items():
            counts[k] = counts.get(k, 0) + v
        db.add(TranscriptSegment(tenant_id=call.tenant_id, transcript_id=t.id, segment_index=i, speaker_label=r.speaker[:16],
                                 start_ms=r.start_ms, end_ms=r.end_ms, original_text=text if s.store_original else None,
                                 redacted_text=red.text, segment_metadata=r.meta))  # fmt: skip
    t.transcript_metadata = {**t.transcript_metadata, "redactions": counts}
    db.flush()
    return t


# ------------------------------------------------------------------ sources


def from_voice_session(
    db: Session, call: TelephonyCall
) -> tuple[list[RawSegment], dict[str, Any]] | None:
    vs = db.scalar(select(VoiceSession).where(VoiceSession.tenant_id == call.tenant_id, VoiceSession.call_id == call.id)
                   .order_by(VoiceSession.created_at.desc()).limit(1))  # fmt: skip
    if vs is None:
        return None
    turns = list(db.scalars(select(VoiceTurn).where(VoiceTurn.tenant_id == call.tenant_id, VoiceTurn.session_id == vs.id)
                            .order_by(VoiceTurn.seq)))  # fmt: skip
    if not turns:
        return None
    t0 = turns[0].started_at or turns[0].created_at
    out = []
    for tr in turns:
        if not tr.text_redacted:
            continue
        st = tr.started_at or tr.created_at
        en = tr.finalized_at
        out.append(RawSegment(speaker="customer" if tr.speaker == "caller" else "ai", text=tr.text_redacted,
                              start_ms=int((st - t0).total_seconds() * 1000) if st and t0 else None,
                              end_ms=int((en - t0).total_seconds() * 1000) if en and t0 else None,
                              meta={"turn_state": tr.turn_state}))  # fmt: skip
    meta = {"voice_session_id": str(vs.id), "speaker_attribution": "known (AI call)",
            "interrupted_turns": sum(1 for tr in turns if tr.turn_state == "interrupted")}  # fmt: skip
    return out, meta


def from_recording(
    db: Session, call: TelephonyCall, s: IntelligenceSettings
) -> tuple[list[RawSegment], dict[str, Any], str | None, str]:
    from app.services.callcenter import conference

    rec = db.scalar(select(CallCenterRecording).where(CallCenterRecording.tenant_id == call.tenant_id, CallCenterRecording.call_id == call.id,
                                                      CallCenterRecording.status == "completed").order_by(CallCenterRecording.created_at.desc()).limit(1))  # fmt: skip
    if rec is None:
        raise TranscriptUnavailableError(
            "no_source",
            "No transcript source: this call was not recorded and is not an AI call. Upload a transcript to analyse it.",
        )
    if not s.transcription_enabled:
        raise TranscriptUnavailableError(
            "transcription_disabled",
            "A recording exists but transcription is turned off (Intelligence settings).",
        )
    key = get_settings().deepgram_api_key
    if key is None:
        raise TranscriptUnavailableError(
            "transcription_not_configured", "Transcription needs DEEPGRAM_API_KEY on the server."
        )
    p = db.get(TelephonyProvider, rec.provider_id)
    if p is None:
        raise TranscriptUnavailableError("no_source", "The recording's provider was removed.")
    from app.services.telephony.adapters.base import ProviderError

    try:
        with conference._adapter(db, p) as a:
            audio = a.fetch_recording(rec.recording_sid)
    except ProviderError as exc:
        raise TranscriptUnavailableError(
            "recording_unavailable",
            f"The provider did not return the recording: {exc.message}",
            retryable=True,
        ) from None
    params = {"model": DEEPGRAM_MODEL, "diarize": "true", "utterances": "true", "punctuate": "true", "smart_format": "true",
              "detect_language": "true"}  # fmt: skip
    try:
        with httpx.Client(timeout=120.0, transport=_TEST_TRANSPORT["deepgram"]) as c:
            res = c.post(DEEPGRAM_URL, params=params, content=audio,
                         headers={"Authorization": f"Token {key.get_secret_value()}", "Content-Type": "audio/mpeg"})  # fmt: skip
    except httpx.HTTPError:
        raise TranscriptUnavailableError(
            "transcription_unavailable", "Deepgram could not be reached.", retryable=True
        ) from None
    if res.status_code >= 400:
        retry = res.status_code == 429 or res.status_code >= 500
        raise TranscriptUnavailableError(
            "transcription_failed", f"Deepgram returned HTTP {res.status_code}.", retryable=retry
        )
    body = res.json()
    results = body.get("results") or {}
    utts = results.get("utterances") or []
    out = [RawSegment(speaker=f"speaker_{int(u.get('speaker', 0)) + 1}" if u.get("speaker") is not None else "unknown",
                      text=str(u.get("transcript") or ""), start_ms=int(float(u.get("start", 0)) * 1000),
                      end_ms=int(float(u.get("end", 0)) * 1000),
                      meta={"confidence": u["confidence"]} if isinstance(u.get("confidence"), (int, float)) else {}) for u in utts]  # fmt: skip
    ch = (results.get("channels") or [{}])[0]
    lang = ch.get("detected_language")
    confs = [u["confidence"] for u in utts if isinstance(u.get("confidence"), (int, float))]
    meta: dict[str, Any] = {"recording_id": str(rec.id), "speaker_attribution": "diarized (speaker roles not assigned)",
                            "model": DEEPGRAM_MODEL}  # fmt: skip
    if confs:
        meta["provider_confidence_mean"] = round(sum(confs) / len(confs), 3)
    if not out:
        raise TranscriptUnavailableError("empty_transcript", "Transcription returned no speech.")
    return out, meta, lang, str((body.get("metadata") or {}).get("request_id") or "")[:100]


def parse_upload(text: str | None, items: list[dict[str, Any]] | None) -> list[RawSegment]:
    """Uploaded transcript: JSON segments, or plain lines like "Agent: hello"."""
    out: list[RawSegment] = []
    if items:
        for it in items[:MAX_SEGMENTS]:
            sp = str(it.get("speaker") or "unknown").lower()
            out.append(RawSegment(speaker=sp if sp in ("agent", "customer", "ai") else "unknown", text=str(it.get("text") or ""),
                                  start_ms=it.get("start_ms"), end_ms=it.get("end_ms")))  # fmt: skip
        return out
    for line in (text or "").splitlines()[:MAX_SEGMENTS]:
        line = line.strip()
        if not line:
            continue
        head, sep, rest = line.partition(":")
        h = head.strip().lower()
        if sep and h in ("agent", "customer", "caller", "ai", "bot"):
            out.append(RawSegment(speaker={"caller": "customer", "bot": "ai"}.get(h, h), text=rest))
        else:
            out.append(RawSegment(speaker="unknown", text=line))
    return out
