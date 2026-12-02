"""Voice session persistence and stream credentials (Phase 8.2), ADR-801.

The real-time path never waits on these functions: they run before the stream starts
(issue, claim, bind), once when it starts, and once when it ends. Events store reason
codes and counts only, never transcript text or audio.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models_crm import Lead
from app.db.models_telephony import TelephonyCall, TelephonyProvider
from app.db.models_voice import VoiceSession, VoiceSessionEvent, VoiceTurn
from app.db.session import set_rls_context
from app.services.crm.leads import record_activity
from app.services.tenant_audit import record_tenant_event
from app.services.voice.audio.bridge import BridgeResult, StreamBinding
from app.services.voice.audio.twilio_media import connect_stream_twiml
from app.services.voice.metrics import SessionMetrics
from app.services.voice.policy import SessionPolicy
from app.services.voice.state_machine import SessionStateMachine

SAMPLES_PER_KEY: Final = 200  # stored per metric per session, for diagnostics
TOKEN_TTL: Final = timedelta(minutes=5)  # covers ringing before the callee answers
MAX_TOKEN_LEN: Final = 128
# ADR-801 defaults; tenant configuration arrives with the adapters (8.3-8.6).
DEFAULT_STACK: Final = {
    "stt": ("deepgram", "nova-3"),
    "llm": ("anthropic", "claude-opus-5-5"),
    "tts": ("elevenlabs", "eleven_flash_v2_5"),
}
# Bridge end reasons that are a normal end of conversation (anything else = failed).
NORMAL_END: Final = frozenset({"stream_stopped", "transport_disconnected", "closed_by_engine"})
SAFE_ERROR: Final = {
    "start_timeout": "The call's audio stream never started.",
    "binding_mismatch": "The audio stream did not belong to this call and was refused.",
    "protocol_error": "The provider sent an invalid audio stream message.",
    "idle_timeout": "The provider stopped sending audio.",
}


_LONG_NUMBER: Final = re.compile(r"(?:\d[\s-]?){6,}\d")


def redact(text_: str) -> tuple[str, int]:
    """Mask long digit runs (phone, card, account, OTP-like) before storage."""
    return _LONG_NUMBER.subn("[number]", text_)


def now() -> datetime:
    return datetime.now(UTC)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def policy_snapshot(policy: SessionPolicy) -> dict[str, Any]:
    data = dataclasses.asdict(policy)
    data["allowed_tools"] = sorted(policy.allowed_tools)
    return data


def issue_session(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    call: TelephonyCall | None,
    created_by: uuid.UUID | None,
    environment: str,
    policy: SessionPolicy,
    runtime: dict[str, Any] | None = None,
    agent_id: uuid.UUID | None = None,
    agent_version_id: uuid.UUID | None = None,
    voice_profile_version_id: uuid.UUID | None = None,
) -> tuple[VoiceSession, str]:
    """Create a session and its single-use stream token. Returns (session, raw token);
    only the token's hash is stored."""
    policy.validate()
    raw = secrets.token_urlsafe(32)
    session = VoiceSession(
        tenant_id=tenant_id,
        call_id=call.id if call else None,
        created_by=created_by,
        state="created",
        environment=environment,
        stt_provider_key=DEFAULT_STACK["stt"][0],
        stt_model_key=DEFAULT_STACK["stt"][1],
        llm_provider_key=DEFAULT_STACK["llm"][0],
        llm_model_key=DEFAULT_STACK["llm"][1],
        tts_provider_key=(runtime or {}).get("tts_provider") or DEFAULT_STACK["tts"][0],
        tts_model_key=(runtime or {}).get("tts_model") or DEFAULT_STACK["tts"][1],
        policy=policy_snapshot(policy),
        persist_transcripts=policy.persist_transcripts,
        runtime_config=runtime or {},
        agent_id=agent_id,
        agent_version_id=agent_version_id,  # pinned: later publishes never change this call
        voice_profile_version_id=voice_profile_version_id,  # pinned voice (Phase 11)
        stream_token_hash=hash_token(raw),
        stream_token_expires_at=now() + TOKEN_TTL,
    )
    db.add(session)
    db.flush()
    _add_events(db, session, [("session.created", now(), {})])
    return session, raw


def stream_url(raw_token: str) -> str:
    base = get_settings().public_api_base_url.rstrip("/")
    base = "wss://" + base[8:] if base.startswith("https://") else "ws://" + base[7:]
    return f"{base}/api/v1/voice/stream/{raw_token}"


def stream_twiml(session: VoiceSession, raw_token: str) -> str:
    return connect_stream_twiml(stream_url(raw_token), {"session_id": str(session.id)})


def claim_stream(db: Session, raw_token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Single use: a token works once, only before it expires, only for a new session."""
    if not raw_token or len(raw_token) > MAX_TOKEN_LEN:
        return None
    row = db.execute(
        text("SELECT tenant_id, session_id FROM kvl_voice_claim_stream(:h)"),
        {"h": hash_token(raw_token)},
    ).first()
    db.commit()
    return (row[0], row[1]) if row else None


def load_binding(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> StreamBinding | None:
    """What the stream's `start` must match. None = the session cannot be streamed."""
    set_rls_context(db, tenant_id=str(tenant_id))
    session = db.get(VoiceSession, session_id)
    if session is None or session.tenant_id != tenant_id:
        return None
    if session.call_id is None:
        return StreamBinding(session.id, None, None)
    call = db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.id == session.call_id, TelephonyCall.tenant_id == tenant_id
        )
    )
    if call is None or not call.provider_call_id:
        return None  # never accept "any call" for a call-bound session
    provider = db.get(TelephonyProvider, call.provider_id)
    account = provider.config_public.get("account_sid") if provider else None
    if not account:
        return None
    return StreamBinding(session.id, call.provider_call_id, str(account))


def record_started(
    db: Session,
    tenant_id: uuid.UUID,
    session_id: uuid.UUID,
    *,
    stream_sid: str,
    sm: SessionStateMachine,
) -> None:
    set_rls_context(db, tenant_id=str(tenant_id))
    session = db.get(VoiceSession, session_id)
    if session is None:
        return
    session.provider_stream_id = stream_sid
    session.started_at = session.started_at or now()
    session.state = sm.state
    _add_events(db, session, [("stream.started", now(), {"state": sm.state})])
    db.commit()


def record_ended(
    db: Session,
    tenant_id: uuid.UUID,
    session_id: uuid.UUID,
    *,
    result: BridgeResult,
    sm: SessionStateMachine,
    metrics: SessionMetrics,
    end_reason: str | None = None,
    transcript: list[tuple[str, str, bool]] | None = None,
) -> None:
    set_rls_context(db, tenant_id=str(tenant_id))
    session = db.get(VoiceSession, session_id)
    if session is None:
        return
    session.state = sm.state
    session.ended_at = now()
    # The engine's reason (opt_out, silence, failures...) is more specific than the
    # transport's "closed_by_engine".
    session.termination_reason = (end_reason or result.reason)[:48]
    if session.persist_transcripts and transcript:
        for i, (speaker, text_, interrupted) in enumerate(transcript, start=1):
            redacted, hits = redact(text_)
            db.add(
                VoiceTurn(
                    tenant_id=tenant_id,
                    session_id=session.id,
                    seq=i,
                    speaker=speaker,
                    text_redacted=redacted,
                    turn_state="interrupted" if interrupted else "final",
                    finalized_at=now(),
                    redaction={"numbers_masked": hits} if hits else {},
                )
            )
    session.error_summary_safe = SAFE_ERROR.get(result.reason)
    session.counters = dict(metrics.counters)
    session.latency_summary = metrics.summary(keep_samples=SAMPLES_PER_KEY)
    events = [(e.event_type, e.at_utc, e.details) for e in result.events]
    events.append(("session.ended", now(), {"state": sm.state, "reason": result.reason}))
    _add_events(db, session, events)
    db.commit()


def _add_events(
    db: Session, session: VoiceSession, events: list[tuple[str, datetime, dict[str, Any]]]
) -> None:
    last = db.scalar(
        select(func.coalesce(func.max(VoiceSessionEvent.seq), 0)).where(
            VoiceSessionEvent.tenant_id == session.tenant_id,
            VoiceSessionEvent.session_id == session.id,
        )
    )
    for i, (event_type, at, details) in enumerate(events, start=int(last or 0) + 1):
        db.add(
            VoiceSessionEvent(
                tenant_id=session.tenant_id,
                session_id=session.id,
                seq=i,
                event_type=event_type,
                event_timestamp=at,
                details=details,
            )
        )


OPT_OUT_REASON: Final = "Caller asked not to be called again (AI call)."


def record_opt_out(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> bool:
    """Opt-out heard on an AI call: mark the call's lead do-not-contact at once (its
    eligibility becomes restricted, so Phase 6 blocks further calls) and audit it.
    Returns True when a lead was flagged."""
    set_rls_context(db, tenant_id=str(tenant_id))
    session = db.get(VoiceSession, session_id)
    if session is None:
        return False
    call = db.get(TelephonyCall, session.call_id) if session.call_id else None
    lead = db.get(Lead, call.contact_id) if call is not None and call.contact_id else None
    flagged = False
    if lead is not None and lead.tenant_id == tenant_id and not lead.do_not_contact:
        lead.do_not_contact, lead.dnc_at, lead.dnc_reason = True, now(), OPT_OUT_REASON
        record_activity(
            db,
            tenant_id,
            lead,
            "lead.dnc_set",
            None,
            {"reason": OPT_OUT_REASON, "call_id": str(call.id) if call else None},
        )
        flagged = True
    record_tenant_event(
        db,
        tenant_id,
        "voice.opt_out",
        actor_user_id=None,
        resource_type="telephony_call",
        resource_id=session.call_id,
        details={"session_id": str(session.id), "lead_flagged": flagged},
    )
    _add_events(db, session, [("policy.opt_out", now(), {"lead_flagged": flagged})])
    db.commit()
    return flagged


def purge_transcripts(db: Session, *, older_than_days: int) -> int:
    """Retention (spec §16): delete stored transcript turns older than the window, for
    every tenant. Session metadata, events and latency summaries are kept."""
    from datetime import timedelta as _td

    from sqlalchemy import delete

    from app.services.telephony import operator

    if older_than_days < 1:
        raise ValueError("older_than_days must be at least 1")
    cutoff = now() - _td(days=older_than_days)
    total = 0
    for tenant_id in operator.tenant_ids(db):
        set_rls_context(db, tenant_id=str(tenant_id))
        result = db.execute(
            delete(VoiceTurn).where(VoiceTurn.tenant_id == tenant_id, VoiceTurn.created_at < cutoff)
        )
        total += int(getattr(result, "rowcount", 0) or 0)
        db.commit()
    return total


def record_handoff(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> None:
    """Caller asked for a person (Phase 10 agent handoff, `end_and_flag`): record it on
    the session and the lead's CRM timeline so the team can follow up. No transfer is
    claimed or attempted."""
    set_rls_context(db, tenant_id=str(tenant_id))
    session = db.get(VoiceSession, session_id)
    if session is None:
        return
    call = db.get(TelephonyCall, session.call_id) if session.call_id else None
    lead = db.get(Lead, call.contact_id) if call is not None and call.contact_id else None
    if lead is not None and lead.tenant_id == tenant_id:
        record_activity(
            db, tenant_id, lead, "call.handoff_requested", None,
            {"call_id": str(call.id) if call else None, "session_id": str(session.id)},
        )  # fmt: skip
    record_tenant_event(
        db,
        tenant_id,
        "voice.handoff_requested",
        actor_user_id=None,
        resource_type="telephony_call",
        resource_id=session.call_id,
        details={"session_id": str(session.id), "lead": lead is not None},
    )
    _add_events(db, session, [("policy.handoff_requested", now(), {"lead": lead is not None})])
    db.commit()
