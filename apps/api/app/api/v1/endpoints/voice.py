"""Phase 8: AI voice engine endpoints (ADR-801).

Provider-facing:
- `WS /api/v1/voice/stream/{token}`: no cookie/CSRF/tenant path; the single-use token
  is the credential. It is claimed once (DB function) before the socket is accepted; a
  wrong, used or expired token is refused at the handshake (403). The stream's `start`
  must then match the session's call and provider account. Sessions with a runtime
  config run the full pipeline (8.7); sessions without one only reach `ready`.

Tenant-facing (`/api/v1/tenants/{tenant_id}/voice`):
- `GET /engine`: whether AI calls can run, per component, with reasons.
- `POST /test-calls`: an authorised AI test call through Phase 6 (every consent, DNC,
  caller-number and rate-limit check applies), bridged into the voice engine.
"""

from __future__ import annotations

import contextlib
import dataclasses
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, WebSocket, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketState

from app.api.v1.endpoints.auth import get_limiter
from app.api.v1.endpoints.telephony import CallOut, call_out
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError, NotFoundError, ServiceUnavailableError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_telephony import TelephonyCall
from app.db.models_voice import VoiceSession, VoiceSessionEvent, VoiceTurn
from app.db.session import _session_factory
from app.services.agents import service as agent_svc
from app.services.kb import search as kb_search
from app.services.kb.access import visible_collection_ids
from app.services.telephony import service as tel
from app.services.tenant_audit import record_tenant_event
from app.services.voice import runtime as rt
from app.services.voice import sessions as vs
from app.services.voice.adapters.base import AudioChunk
from app.services.voice.audio.bridge import (
    AudioSink,
    BridgeResult,
    MediaStreamBridge,
    StreamBinding,
    StreamClosedError,
)
from app.services.voice.metrics import SessionMetrics
from app.services.voice.metrics import aggregate as metrics_aggregate
from app.services.voice.policy import PolicyError, SessionPolicy
from app.services.voice.state_machine import SessionStateMachine
from app.services.voice_studio import runtime as voice_rt

logger = logging.getLogger("kvl.voice")
router = APIRouter(prefix="/voice", tags=["voice"])
tenant_router = APIRouter(
    prefix="/tenants/{tenant_id}/voice",
    tags=["voice"],
    dependencies=[Depends(enforce_trusted_origin)],
)

POLICY_VIOLATION = 1008
INTERNAL_ERROR = 1011
# Engine failures that make an otherwise normal stream end a failed session.
FAILED_ENGINE_REASONS = frozenset({"failures", "stt_failure", "stt_unavailable"})
# Tests replace this with a factory that injects fake providers.
PIPELINE_FACTORY = rt.build_pipeline


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


# ------------------------------------------------------------------ provider stream


class _Socket:
    """Starlette WebSocket → bridge transport (disconnects become StreamClosedError)."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws

    async def receive_text(self) -> str:
        msg = await self.ws.receive()
        if msg["type"] == "websocket.disconnect":
            raise StreamClosedError
        data = msg.get("text")
        if data is None:
            raw = msg.get("bytes") or b""
            data = raw.decode("utf-8", errors="replace")
        return str(data)

    async def send_text(self, data: str) -> None:
        if self.ws.client_state != WebSocketState.CONNECTED:
            raise StreamClosedError
        try:
            await self.ws.send_text(data)
        except Exception as exc:  # socket already gone
            raise StreamClosedError from exc


class TransportSink:
    """Sink for sessions without a runtime config: reaches `ready`, plays nothing."""

    def __init__(self, sm: SessionStateMachine) -> None:
        self.sm = sm

    async def on_start(self, bridge: MediaStreamBridge) -> None:
        self.sm.apply("ready", reason="stream_started")

    async def on_audio(self, chunk: AudioChunk) -> None:
        return None

    async def on_dtmf(self, digit: str) -> None:
        return None

    async def on_mark(self, name: str, played_after_ms: float) -> None:
        return None

    async def on_stop(self, reason: str) -> None:
        return None


class RecordingSink:
    """Delegates to the engine sink and persists the stream start once it happens."""

    def __init__(
        self, inner: AudioSink, tenant_id: uuid.UUID, session_id: uuid.UUID, sm: SessionStateMachine
    ) -> None:
        self.inner, self.tenant_id, self.session_id, self.sm = inner, tenant_id, session_id, sm

    async def on_start(self, bridge: MediaStreamBridge) -> None:
        with contextlib.suppress(Exception):  # bookkeeping must never break the call
            await run_in_threadpool(
                _with_db, vs.record_started, self.tenant_id, self.session_id,
                stream_sid=bridge.stream_sid or "", sm=self.sm,
            )  # fmt: skip
        await self.inner.on_start(bridge)

    async def on_audio(self, chunk: AudioChunk) -> None:
        await self.inner.on_audio(chunk)

    async def on_dtmf(self, digit: str) -> None:
        await self.inner.on_dtmf(digit)

    async def on_mark(self, name: str, played_after_ms: float) -> None:
        await self.inner.on_mark(name, played_after_ms)

    async def on_stop(self, reason: str) -> None:
        await self.inner.on_stop(reason)


def _with_db(fn, *args, **kwargs):  # type: ignore[no-untyped-def]
    db = _session_factory()()
    try:
        return fn(db, *args, **kwargs)
    finally:
        db.close()


class _Claim(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    tenant_id: uuid.UUID
    binding: StreamBinding
    runtime: dict[str, Any]
    policy: dict[str, Any]


def _fail_session(db: Any, tenant_id: uuid.UUID, session_id: uuid.UUID, reason: str) -> None:
    sm = SessionStateMachine()
    sm.end(reason, failed=True)
    vs.record_ended(
        db,
        tenant_id,
        session_id,
        result=BridgeResult("binding_mismatch", None, [], {}),
        sm=sm,
        metrics=SessionMetrics(),
        end_reason=reason,
    )


def _claim_and_bind(token: str) -> _Claim | None:
    db = _session_factory()()
    try:
        claimed = vs.claim_stream(db, token)
        if claimed is None:
            return None
        tenant_id, session_id = claimed
        binding = vs.load_binding(db, tenant_id, session_id)
        if binding is None:
            _fail_session(db, tenant_id, session_id, "binding_mismatch")
            return None
        session = db.get(VoiceSession, session_id)
        if session is None:
            return None
        return _Claim(
            tenant_id=tenant_id,
            binding=binding,
            runtime=dict(session.runtime_config or {}),
            policy=dict(session.policy or {}),
        )
    finally:
        db.close()


@router.websocket("/stream/{token}")
async def media_stream(ws: WebSocket, token: str) -> None:
    try:
        claim = await run_in_threadpool(_claim_and_bind, token)
    except Exception:
        logger.exception("voice_stream_claim_failed")
        await ws.close(code=INTERNAL_ERROR)
        return
    if claim is None:
        logger.warning("voice_stream_refused")
        await ws.close(code=POLICY_VIOLATION)  # before accept: handshake gets 403
        return
    tenant_id, session_id = claim.tenant_id, claim.binding.session_id

    sm = SessionStateMachine()
    sm.apply("initializing", reason="stream_connected")
    metrics = SessionMetrics()
    engine: Any = TransportSink(sm)
    if claim.runtime:

        async def opt_out() -> None:
            await run_in_threadpool(_with_db, vs.record_opt_out, tenant_id, session_id)

        async def handoff() -> None:
            await run_in_threadpool(_with_db, vs.record_handoff, tenant_id, session_id)

        kb_ids = list(claim.runtime.get("kb_collection_ids") or [])

        async def retrieve(query: str) -> list[Any]:
            # Own DB session per lookup, in a thread: never blocks the audio loop.
            return await run_in_threadpool(
                _with_db, kb_search.voice_evidence, tenant_id, kb_ids, query
            )

        try:
            engine = PIPELINE_FACTORY(
                runtime=rt.RuntimeConfig.from_dict(claim.runtime),
                policy=rt.policy_from_snapshot(claim.policy),
                sm=sm,
                metrics=metrics,
                on_opt_out=opt_out,
                on_handoff=handoff,
                retrieve=retrieve if kb_ids else None,
            )
        except (rt.EngineUnavailableError, ValueError, PolicyError):
            logger.warning("voice_engine_unavailable", extra={"session_id": str(session_id)})
            await run_in_threadpool(
                _with_db, _fail_session, tenant_id, session_id, "engine_unavailable"
            )
            await ws.close(code=INTERNAL_ERROR)
            return
    await ws.accept()

    bridge = MediaStreamBridge(
        _Socket(ws),
        claim.binding,
        RecordingSink(engine, tenant_id, session_id, sm),
        metrics=metrics,
    )
    result = await bridge.run()
    end_reason = getattr(engine, "end_reason", None)
    normal = result.reason in vs.NORMAL_END and end_reason not in FAILED_ENGINE_REASONS
    sm.end(end_reason or result.reason, failed=not normal)
    logger.info(
        "voice_stream_ended",
        extra={"session_id": str(session_id), "reason": end_reason or result.reason},
    )
    try:
        await run_in_threadpool(
            _with_db, vs.record_ended, tenant_id, session_id,
            result=result, sm=sm, metrics=metrics, end_reason=end_reason,
            transcript=getattr(engine, "transcript", None),
        )  # fmt: skip
    except Exception:
        logger.exception("voice_stream_record_failed")
    if ws.client_state == WebSocketState.CONNECTED:
        with contextlib.suppress(Exception):
            await ws.close(code=1000 if normal else POLICY_VIOLATION)


# ------------------------------------------------------------------ tenant API


class ComponentOut(BaseModel):
    provider: str
    model: str
    configured: bool
    verified: bool
    reason: str | None


class EngineOut(BaseModel):
    ready: bool
    reason: str | None
    components: dict[str, ComponentOut]


@tenant_router.get("/engine", response_model=EngineOut)
def engine_status(ctx: TenantContext = Depends(perm("voice.sessions.view"))) -> EngineOut:
    return EngineOut.model_validate(rt.engine_status())


class TestCallIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: uuid.UUID
    from_number_id: uuid.UUID
    to: Annotated[str, Field(max_length=40)] | None = None
    lead_id: uuid.UUID | None = None
    idempotency_key: Annotated[str, Field(min_length=8, max_length=80)]
    # A provider voice id for ad-hoc calls. Ignored when a voice profile supplies the voice
    # (the agent's pinned binding, or voice_profile_id below).
    voice_id: Annotated[str, Field(max_length=64)] = ""
    # Phase 11: a published voice profile (its current version) for calls without an agent
    # binding. Profile settings replace the device knobs below.
    voice_profile_id: uuid.UUID | None = None
    # Phase 10: a published agent. When set, its pinned version supplies instructions,
    # language, disclosure, limits, knowledge scope and handoff (fields below are ignored).
    agent_id: uuid.UUID | None = None
    language: Literal["multi", "hi", "en"] = "multi"
    instructions: Annotated[str, Field(max_length=rt.MAX_INSTRUCTIONS)] = ""
    disclosure_text: Annotated[str, Field(min_length=10, max_length=300)] | None = None
    llm_model: Literal["claude-opus-5-5", "claude-haiku-5-5"] = "claude-opus-5-5"
    max_duration_s: Annotated[int, Field(ge=30, le=600)] = 300
    persist_transcripts: bool = False
    # Knowledge collections the AI may use as evidence (Phase 9); must be visible to you.
    kb_collection_ids: Annotated[list[uuid.UUID], Field(max_length=rt.MAX_KB_COLLECTIONS)] = []
    # Device knobs (apply with or without an agent): provider voice settings + output gain.
    voice_stability: Annotated[float, Field(ge=0, le=1)] = 0.5
    voice_similarity: Annotated[float, Field(ge=0, le=1)] = 0.75
    voice_style: Annotated[float, Field(ge=0, le=1)] = 0.0
    voice_speed: Annotated[float, Field(ge=0.7, le=1.2)] = 1.0
    output_gain_db: Annotated[float, Field(ge=-12, le=6)] = 0.0

    def with_knobs(self, runtime: rt.RuntimeConfig) -> rt.RuntimeConfig:
        return dataclasses.replace(
            runtime,
            voice_stability=self.voice_stability,
            voice_similarity=self.voice_similarity,
            voice_style=self.voice_style,
            voice_speed=self.voice_speed,
            output_gain_db=self.output_gain_db,
        ).validate()


class TestCallOut(BaseModel):
    call: CallOut
    session_id: uuid.UUID | None


def _profile_voice(ctx: TenantContext, body: TestCallIn) -> voice_rt.ResolvedVoice | None:
    if body.voice_profile_id is None:
        return None
    ctx.require("voice_studio.view")
    return voice_rt.resolve(ctx.db, ctx.tenant_id, body.voice_profile_id)


def _apply_voice(runtime: rt.RuntimeConfig, v: voice_rt.ResolvedVoice) -> rt.RuntimeConfig:
    """A voice profile version supplies voice, model, settings and gain (pinned)."""
    c = v.config
    return dataclasses.replace(
        runtime,
        voice_id=c.voice_id,
        tts_model=c.model,
        voice_stability=c.settings.stability,
        voice_similarity=c.settings.similarity_boost,
        voice_style=c.settings.style,
        voice_speed=c.settings.speed,
        output_gain_db=c.gain_db,
        voice_profile_id=str(v.profile_id),
        voice_profile_version_id=str(v.version_id),
        tts_provider=c.provider,
    ).validate()


def _call_config(
    ctx: TenantContext, body: TestCallIn
) -> tuple[rt.RuntimeConfig, SessionPolicy, agent_svc.ResolvedAgent | None]:
    """A published agent's pinned version supplies the configuration; otherwise the
    ad-hoc engineering fields are used. Raises ValueError/PolicyError for bad input."""
    if body.agent_id is not None:
        ctx.require("agents.view")
        pinned = agent_svc.resolve(ctx.db, ctx.tenant_id, body.agent_id)
        handoff = pinned.config.handoff
        voice = pinned.voice or _profile_voice(ctx, body)
        runtime = rt.RuntimeConfig(
            voice_id=voice.config.voice_id if voice else body.voice_id,
            language=pinned.config.language.primary,
            instructions=pinned.instructions,
            llm_model=body.llm_model,
            kb_collection_ids=pinned.kb_collection_ids,
            handoff_message=handoff.message if handoff.on_request_for_human else "",
        ).validate()
        runtime = _apply_voice(runtime, voice) if voice else body.with_knobs(runtime)
        policy = dataclasses.replace(pinned.policy, persist_transcripts=body.persist_transcripts)
        return runtime, policy.validate(), pinned
    if not body.disclosure_text:
        raise ValueError("An AI disclosure is required (or choose a published agent).")
    if body.kb_collection_ids:
        allowed = set(visible_collection_ids(ctx)) if ctx.can("kb.view") else set()
        if not set(body.kb_collection_ids) <= allowed:
            raise ValueError("Choose knowledge collections you can access (active only).")
    voice = _profile_voice(ctx, body)
    runtime = rt.RuntimeConfig(
        voice_id=voice.config.voice_id if voice else body.voice_id,
        language=body.language,
        instructions=body.instructions,
        llm_model=body.llm_model,
        kb_collection_ids=tuple(str(c) for c in dict.fromkeys(body.kb_collection_ids)),
    ).validate()
    runtime = _apply_voice(runtime, voice) if voice else body.with_knobs(runtime)
    policy = SessionPolicy(
        disclosure_text=body.disclosure_text,
        max_duration_s=body.max_duration_s,
        persist_transcripts=body.persist_transcripts,
    ).validate()
    return runtime, policy, None


@tenant_router.post("/test-calls", response_model=TestCallOut, status_code=status.HTTP_201_CREATED)
def test_call(
    body: TestCallIn,
    response: Response,
    ctx: TenantContext = Depends(perm("voice.config.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> TestCallOut:
    ctx.require("telephony.calls.initiate")
    try:
        runtime, policy, pinned = _call_config(ctx, body)
    except (ValueError, PolicyError) as exc:
        raise AppError(str(exc), code="invalid_voice_config") from None
    try:  # STT + LLM keys, and the TTS of this call's voice (ElevenLabs or self-hosted)
        rt.require_ready(runtime.tts_provider)
    except rt.EngineUnavailableError as exc:
        raise ServiceUnavailableError(str(exc), code="engine_unavailable") from None
    limiter.hit("voice_test_call_user", str(ctx.user_id))
    limiter.hit("voice_test_call_tenant", str(ctx.tenant_id))

    issued: dict[str, uuid.UUID] = {}

    def twiml(call: TelephonyCall) -> str:
        session, raw = vs.issue_session(
            ctx.db,
            tenant_id=ctx.tenant_id,
            call=call,
            created_by=ctx.user_id,
            environment="test",
            policy=policy,
            runtime=runtime.as_dict(),
            agent_id=pinned.agent_id if pinned else None,
            agent_version_id=pinned.version_id if pinned else None,
            voice_profile_version_id=(
                uuid.UUID(runtime.voice_profile_version_id)
                if runtime.voice_profile_version_id
                else None
            ),
        )
        issued["session_id"] = session.id
        record_tenant_event(
            ctx.db,
            ctx.tenant_id,
            "voice.test_call.requested",
            actor_user_id=ctx.user_id,
            resource_type="telephony_call",
            resource_id=call.id,
            details={
                "session_id": str(session.id),
                "llm_model": runtime.llm_model,
                "agent_version": pinned.version_number if pinned else None,
                "voice_profile_version": runtime.voice_profile_version_id,
            },
        )
        ctx.db.commit()  # the session must exist before the provider can connect
        return vs.stream_twiml(session, raw)

    call, created = tel.initiate_call(
        ctx,
        limiter,
        provider_id=body.provider_id,
        from_number_id=body.from_number_id,
        to=body.to,
        lead_id=body.lead_id,
        idempotency_key=body.idempotency_key,
        source_type="test",
        channel="ai_voice",
        twiml_factory=twiml,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    session_id = issued.get("session_id") or ctx.db.scalar(
        select(VoiceSession.id).where(
            VoiceSession.tenant_id == ctx.tenant_id, VoiceSession.call_id == call.id
        )
    )
    return TestCallOut(call=call_out(ctx, call), session_id=session_id)


# ------------------------------------------------------------------ monitor (8.8)

ACTIVE_STATES = ("created", "initializing", "ready", "listening", "transcribing", "processing",
                 "speaking", "interrupted", "recovering", "ending")  # fmt: skip


class SessionOut(BaseModel):
    id: uuid.UUID
    call_id: uuid.UUID | None
    state: str
    active: bool
    environment: str
    stt: str
    llm: str
    tts: str
    started_at: datetime | None
    ended_at: datetime | None
    duration_s: int | None
    termination_reason: str | None
    error: str | None
    response_ms_p50: float | None
    created_at: datetime


class SessionList(BaseModel):
    items: list[SessionOut]
    total: int
    page: int
    page_size: int


class SessionEventOut(BaseModel):
    seq: int
    event_type: str
    at: datetime
    details: dict[str, Any]


class TurnOut(BaseModel):
    seq: int
    speaker: str
    text: str | None
    interrupted: bool


class SessionDetail(BaseModel):
    session: SessionOut
    events: list[SessionEventOut]
    latency: dict[str, dict[str, float | int | None]]
    counters: dict[str, Any]
    transcript_stored: bool
    transcript: list[TurnOut] | None  # None = not permitted to read transcripts


def _session_out(s: VoiceSession) -> SessionOut:
    resp = (s.latency_summary or {}).get("response_ms") or {}
    duration = (
        int((s.ended_at - s.started_at).total_seconds()) if s.started_at and s.ended_at else None
    )
    return SessionOut(
        id=s.id,
        call_id=s.call_id,
        state=s.state,
        active=s.state in ACTIVE_STATES and s.ended_at is None,
        environment=s.environment,
        stt=f"{s.stt_provider_key}/{s.stt_model_key or '-'}",
        llm=f"{s.llm_provider_key}/{s.llm_model_key or '-'}",
        tts=f"{s.tts_provider_key}/{s.tts_model_key or '-'}",
        started_at=s.started_at,
        ended_at=s.ended_at,
        duration_s=duration,
        termination_reason=s.termination_reason,
        error=s.error_summary_safe,
        response_ms_p50=resp.get("p50") if isinstance(resp, dict) else None,
        created_at=s.created_at,
    )


def _latency_without_samples(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        k: {kk: vv for kk, vv in v.items() if kk != "samples"}
        for k, v in (summary or {}).items()
        if isinstance(v, dict)
    }


def _get_session(ctx: TenantContext, session_id: uuid.UUID) -> VoiceSession:
    s = ctx.db.scalar(
        select(VoiceSession).where(
            VoiceSession.id == session_id, VoiceSession.tenant_id == ctx.tenant_id
        )
    )
    if s is None:
        raise NotFoundError("Voice session not found.", code="voice_session_not_found")
    return s


@tenant_router.get("/sessions", response_model=SessionList)
def list_sessions(
    ctx: TenantContext = Depends(perm("voice.sessions.view")),
    state: Annotated[Literal["active", "completed", "failed"] | None, Query()] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> SessionList:
    stmt = select(VoiceSession).where(VoiceSession.tenant_id == ctx.tenant_id)
    if state == "active":
        stmt = stmt.where(VoiceSession.state.in_(ACTIVE_STATES), VoiceSession.ended_at.is_(None))
    elif state:
        stmt = stmt.where(VoiceSession.state == state)
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = ctx.db.scalars(
        stmt.order_by(VoiceSession.created_at.desc(), VoiceSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return SessionList(
        items=[_session_out(s) for s in rows], total=total, page=page, page_size=page_size
    )


@tenant_router.get("/sessions/{session_id}", response_model=SessionDetail)
def session_detail(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice.sessions.view"))
) -> SessionDetail:
    s = _get_session(ctx, session_id)
    events = ctx.db.scalars(
        select(VoiceSessionEvent)
        .where(VoiceSessionEvent.tenant_id == ctx.tenant_id, VoiceSessionEvent.session_id == s.id)
        .order_by(VoiceSessionEvent.seq)
        .limit(500)
    ).all()
    transcript: list[TurnOut] | None = None
    if ctx.can("voice.transcripts.view"):
        turns = ctx.db.scalars(
            select(VoiceTurn)
            .where(VoiceTurn.tenant_id == ctx.tenant_id, VoiceTurn.session_id == s.id)
            .order_by(VoiceTurn.seq)
        ).all()
        transcript = [
            TurnOut(
                seq=t.seq,
                speaker=t.speaker,
                text=t.text_redacted,
                interrupted=t.turn_state == "interrupted",
            )
            for t in turns
        ]
    return SessionDetail(
        session=_session_out(s),
        events=[
            SessionEventOut(
                seq=e.seq, event_type=e.event_type, at=e.event_timestamp, details=e.details
            )
            for e in events
        ],
        latency=_latency_without_samples(s.latency_summary),
        counters=dict(s.counters or {}),
        transcript_stored=s.persist_transcripts,
        transcript=transcript,
    )


@tenant_router.post("/sessions/{session_id}/terminate", response_model=SessionOut)
def terminate_session(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("voice.sessions.manage", True))
) -> SessionOut:
    """End an AI call now: hang up the provider call (the stream then stops and the
    session records its end). Sessions without a live call cannot be terminated here."""
    s = _get_session(ctx, session_id)
    if s.ended_at is not None or s.state not in ACTIVE_STATES:
        raise AppError("This session has already ended.", code="voice_session_ended")
    if s.call_id is None:
        raise AppError("This session has no call to hang up.", code="voice_session_no_call")
    tel.hangup(ctx, s.call_id)
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "voice.session.terminated",
        actor_user_id=ctx.user_id,
        resource_type="telephony_call",
        resource_id=s.call_id,
        details={"session_id": str(s.id)},
    )
    ctx.db.commit()
    return _session_out(s)


class DiagnosticsOut(BaseModel):
    window_hours: int
    sessions: int
    by_state: dict[str, int]
    by_reason: dict[str, int]
    latency: dict[str, dict[str, float | int | None]]
    errors: dict[str, int]


@tenant_router.get("/diagnostics", response_model=DiagnosticsOut)
def diagnostics(
    ctx: TenantContext = Depends(perm("voice.sessions.view")),
    hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
) -> DiagnosticsOut:
    """Measured data only: percentiles pool the sessions' stored samples and stay null
    until enough exist (spec §17)."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = ctx.db.execute(
        select(
            VoiceSession.state,
            VoiceSession.termination_reason,
            VoiceSession.latency_summary,
            VoiceSession.counters,
        ).where(VoiceSession.tenant_id == ctx.tenant_id, VoiceSession.created_at >= since)
    ).all()
    by_state: dict[str, int] = {}
    by_reason: dict[str, int] = {}
    errors: dict[str, int] = {}
    for state_, reason, _lat, counters in rows:
        by_state[state_] = by_state.get(state_, 0) + 1
        if reason:
            by_reason[reason] = by_reason.get(reason, 0) + 1
        for key, value in (counters or {}).items():
            if key.endswith("_error") or key in ("protocol_errors", "retrieval_errors"):
                errors[key] = errors.get(key, 0) + int(value or 0)
    return DiagnosticsOut(
        window_hours=hours,
        sessions=len(rows),
        by_state=by_state,
        by_reason=by_reason,
        latency=metrics_aggregate([r[2] for r in rows]),
        errors=errors,
    )


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voice_id: Annotated[str, Field(min_length=1, max_length=64)]


class CheckResult(BaseModel):
    ok: bool
    code: str | None
    message: str | None


@tenant_router.post("/engine/check", response_model=dict[str, CheckResult])
async def engine_check(
    body: CheckIn,
    ctx: TenantContext = Depends(perm("voice.config.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, CheckResult]:
    limiter.hit("voice_engine_check_user", str(ctx.user_id))
    try:
        results = await rt.check_providers(body.voice_id)
    except rt.EngineUnavailableError as exc:
        raise ServiceUnavailableError(str(exc), code="engine_unavailable") from None
    except ValueError as exc:
        raise AppError(str(exc), code="invalid_voice_config") from None
    return {
        k: CheckResult(ok=v["ok"], code=v["code"], message=v["message"]) for k, v in results.items()
    }
