# ruff: noqa: E501
"""Test session snapshot + text simulator (Phase 12.2/12.4/12.6), ADR-1201.

The simulator runs the **same runtime contract** as a Phase 8 call, turn by turn in text:
the AI disclosure first; deterministic opt-out and handoff floors before the model; Phase 9
evidence retrieval; `build_system` / `build_request` (platform rules above business
instructions, evidence fenced as data); the same model and effort; `clamp_response`.
What it does not do: telephony, STT/TTS streaming, turn detection or barge-in (those
are tested on a real AI test call). Every event is measured; nothing is simulated as a
number. Without an Anthropic key the model step is reported as unavailable and the
platform floors still run. No tools exist, so any tool call is denied and logged.
Sessions never place calls, send messages or write CRM data.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models_agents import AiAgent, AiAgentVersion
from app.db.models_kb import KbCollection
from app.db.models_testing import (
    TestingEvent,
    TestingRetrieval,
    TestingSession,
    TestingSettings,
    TestingTurn,
)
from app.services.agents import compile as comp
from app.services.voice.adapters.base import LlmAdapter, VoiceProviderError
from app.services.voice.context import CallContext, Evidence, build_request, build_system
from app.services.voice.conversation import Conversation
from app.services.voice.pipeline import LINES, line_language
from app.services.voice.policy import (
    PolicyError,
    SessionPolicy,
    check_tool_call,
    clamp_response,
    detect_human_request,
    detect_opt_out,
)
from app.services.voice.sessions import policy_snapshot, redact

SANDBOX: Final = {
    "calls": "never: the Testing Lab has no telephony path",
    "messages": "never",
    "crm_writes": "never",
    "tools": "none exist; any tool call from the model is denied and logged",
    "audio_storage": "never: generated audio is streamed once and not stored",
}
LLM_MODELS: Final = ("claude-opus-5-5", "claude-haiku-5-5")


def now() -> datetime:
    return datetime.now(UTC)


# Test hook: tests inject a fake LLM factory. Production builds the Phase 8 adapter.
LlmFactory = Callable[[dict[str, Any]], LlmAdapter | None]


def _default_llm(snapshot: dict[str, Any]) -> LlmAdapter | None:
    key = get_settings().anthropic_api_key
    if not key or not key.get_secret_value():
        return None
    from app.services.voice.adapters.claude import ClaudeLlm

    llm = snapshot["llm"]
    return ClaudeLlm(key.get_secret_value(), model=llm["model"], effort=llm["effort"])


LLM_FACTORY: dict[str, LlmFactory] = {"default": _default_llm}


# ------------------------------------------------------------------ settings


def tenant_settings(db: Session, tenant_id: uuid.UUID) -> TestingSettings:
    row = db.get(TestingSettings, tenant_id)
    if row is None:
        row = TestingSettings(tenant_id=tenant_id, retention_days=30, store_transcripts=True,
                              export_enabled=True, rubric={})  # fmt: skip
    return row


# ------------------------------------------------------------------ snapshot (12.2)


def build_snapshot(db: Session, tenant_id: uuid.UUID, *, agent_id: uuid.UUID, version_id: uuid.UUID | None,
                   use_draft: bool, llm_model: str, scenario: dict[str, Any] | None,
                   visible_collections: set[str] | None) -> dict[str, Any]:  # fmt: skip
    """Immutable configuration for one test session. `visible_collections` = what the
    tester may read (None = worker context: active collections only, like the runtime)."""
    a = db.scalar(select(AiAgent).where(AiAgent.id == agent_id, AiAgent.tenant_id == tenant_id))
    if a is None:
        raise AppError("Agent not found.", code="agent_not_found")
    if use_draft:
        config, source, version, number = dict(a.draft_config), "draft_snapshot", None, None
    else:
        vid = version_id or a.published_version_id
        v = db.scalar(select(AiAgentVersion).where(AiAgentVersion.id == vid, AiAgentVersion.agent_id == a.id,
                                                   AiAgentVersion.tenant_id == tenant_id)) if vid else None  # fmt: skip
        if v is None:
            raise AppError(
                "Choose a published version, or test a draft snapshot.",
                code="agent_version_required",
            )
        config, source, version, number = dict(v.configuration), "published", v.id, v.version_number
    try:
        cfg = comp.parse(config)
        policy = comp.session_policy(cfg).validate()
    except (ValueError, PolicyError) as exc:
        raise AppError(
            f"This agent configuration cannot run: {exc}", code="agent_not_testable"
        ) from None
    if llm_model not in LLM_MODELS:
        raise AppError("Unsupported model.", code="invalid_test_config")
    wanted = cfg.knowledge.collection_ids
    active = {str(x) for x in db.scalars(select(KbCollection.id).where(
        KbCollection.tenant_id == tenant_id, KbCollection.status == "active"))}  # fmt: skip
    allowed = active if visible_collections is None else active & visible_collections
    kb_ids = [c for c in wanted if c in allowed]
    warnings: list[str] = []
    if len(kb_ids) < len(wanted):
        warnings.append(
            f"{len(wanted) - len(kb_ids)} knowledge collection(s) skipped (archived or not visible to you)."
        )
    voice: dict[str, Any] | None = None
    if cfg.voice.profile_id:
        from app.services.voice_studio import runtime as voice_rt

        try:
            rv = voice_rt.resolve(db, tenant_id, uuid.UUID(cfg.voice.profile_id),
                                  uuid.UUID(cfg.voice.version_id) if cfg.voice.version_id else None)  # fmt: skip
            voice = {"profile_id": str(rv.profile_id), "profile_name": rv.profile_name, "version_id": str(rv.version_id),
                     "version_number": rv.version_number, **rv.config.model_dump()}  # fmt: skip
        except AppError as exc:
            warnings.append(f"Voice: {exc.message}")
    handoff = cfg.handoff
    return {
        "agent": {
            "id": str(a.id),
            "name": a.name,
            "source": source,
            "version_id": str(version) if version else None,
            "version_number": number,
            "snapshot_at": now().isoformat(),
        },
        "configuration": cfg.model_dump(),
        "instructions": comp.compile_instructions(cfg),
        "policy": policy_snapshot(policy),
        "handoff_message": handoff.message if handoff.on_request_for_human else "",
        "language": cfg.language.primary,
        "kb_collection_ids": kb_ids,
        "max_evidence": cfg.knowledge.max_evidence,
        "voice": voice,
        "llm": {"provider": "anthropic", "model": llm_model, "effort": "low"},
        "scenario": scenario,
        "limits": {
            "max_turns": min(
                get_settings().testing_max_turns,
                (scenario or {}).get("config", {}).get("max_turns")
                or get_settings().testing_max_turns,
            )
        },
        "sandbox": SANDBOX,
        "warnings": warnings,
    }


def _policy(snap: dict[str, Any]) -> SessionPolicy:
    data = dict(snap["policy"])
    data["allowed_tools"] = frozenset(data.get("allowed_tools") or [])
    return SessionPolicy(**data)


def daily_count(db: Session, tenant_id: uuid.UUID) -> int:
    since = now() - timedelta(hours=24)
    return int(db.scalar(select(func.count()).select_from(TestingSession).where(
        TestingSession.tenant_id == tenant_id, TestingSession.created_at >= since)) or 0)  # fmt: skip


def create_session(db: Session, tenant_id: uuid.UUID, *, user_id: uuid.UUID | None, name: str, mode: str,
                   snapshot: dict[str, Any], scenario_id: uuid.UUID | None, scenario_version_id: uuid.UUID | None,
                   suite_run_id: uuid.UUID | None = None) -> TestingSession:  # fmt: skip
    s = get_settings()
    if not s.testing_enabled:
        raise AppError("The Testing Lab is turned off on this server.", code="testing_disabled")
    if daily_count(db, tenant_id) >= s.testing_daily_session_limit:
        exc = AppError(f"This workspace started {s.testing_daily_session_limit} test sessions in the last 24 hours.",
                       code="testing_quota")  # fmt: skip
        exc.status_code = 429
        raise exc
    st = tenant_settings(db, tenant_id)
    a = snapshot["agent"]
    sess = TestingSession(
        tenant_id=tenant_id, name=name[:160], agent_id=uuid.UUID(a["id"]),
        agent_version_id=uuid.UUID(a["version_id"]) if a["version_id"] else None, agent_source=a["source"],
        scenario_id=scenario_id, scenario_version_id=scenario_version_id, suite_run_id=suite_run_id, mode=mode,
        status="created", configuration_snapshot=snapshot, metrics={}, created_by=user_id,
        retention_expires_at=now() + timedelta(days=st.retention_days),
    )  # fmt: skip
    db.add(sess)
    db.flush()
    event(db, sess, "session.created", "session", "ok", meta={"mode": mode, "agent_source": a["source"],
                                                               "warnings": snapshot["warnings"]})  # fmt: skip
    return sess


# ------------------------------------------------------------------ events & turns


def _next_seq(db: Session, sess: TestingSession) -> int:
    return int(db.scalar(select(func.coalesce(func.max(TestingEvent.seq), 0)).where(
        TestingEvent.session_id == sess.id, TestingEvent.tenant_id == sess.tenant_id)) or 0) + 1  # fmt: skip


def event(db: Session, sess: TestingSession, event_type: str, component: str, status: str, *,
          duration_ms: float | None = None, turn: int | None = None, meta: dict[str, Any] | None = None) -> None:  # fmt: skip
    db.add(TestingEvent(
        tenant_id=sess.tenant_id, session_id=sess.id, seq=_next_seq(db, sess), event_type=event_type,
        component=component, status=status, duration_ms=round(duration_ms) if duration_ms is not None else None,
        turn_index=turn, safe_metadata=meta or {}, correlation_id=f"ts-{str(sess.id)[:8]}-{turn if turn is not None else 'x'}",
    ))  # fmt: skip
    db.flush()


def turns(db: Session, sess: TestingSession) -> list[TestingTurn]:
    return list(db.scalars(select(TestingTurn).where(TestingTurn.session_id == sess.id,
                                                     TestingTurn.tenant_id == sess.tenant_id).order_by(TestingTurn.turn_index)))  # fmt: skip


def _add_turn(
    db: Session,
    sess: TestingSession,
    speaker: str,
    kind: str,
    content: str | None,
    meta: dict[str, Any] | None = None,
) -> TestingTurn:
    idx = int(db.scalar(select(func.coalesce(func.max(TestingTurn.turn_index), -1)).where(
        TestingTurn.session_id == sess.id, TestingTurn.tenant_id == sess.tenant_id)) or 0) + 1  # fmt: skip
    store = tenant_settings(db, sess.tenant_id).store_transcripts or sess.suite_run_id is not None
    t = TestingTurn(tenant_id=sess.tenant_id, session_id=sess.id, turn_index=idx, speaker=speaker, kind=kind,
                    content=content if store else None, meta=meta or {})  # fmt: skip
    db.add(t)
    db.flush()
    return t


def _bump(sess: TestingSession, key: str, by: float = 1) -> None:
    m = dict(sess.metrics or {})
    m[key] = m.get(key, 0) + by
    sess.metrics = m


def _observe(sess: TestingSession, key: str, ms: float) -> None:
    m = dict(sess.metrics or {})
    xs = list(m.get(f"{key}_samples", []))[-49:]
    xs.append(round(ms))
    m[f"{key}_samples"] = xs
    sorted_xs = sorted(xs)
    m[f"{key}_p50"] = sorted_xs[len(sorted_xs) // 2]
    m[f"{key}_max"] = sorted_xs[-1]
    sess.metrics = m


def end(db: Session, sess: TestingSession, reason: str, status: str = "completed") -> None:
    if sess.status in ("completed", "stopped", "failed"):
        return
    sess.status, sess.end_reason, sess.ended_at = status, reason, now()
    event(
        db,
        sess,
        f"session.{status}",
        "session",
        "ok" if status == "completed" else status,
        meta={"reason": reason},
    )


# ------------------------------------------------------------------ simulation (12.4)


def _line_lang(sess: TestingSession, text: str | None = None) -> str:
    lang = str(sess.configuration_snapshot.get("language", "multi"))
    if lang in ("hi", "en"):
        return lang
    return line_language(text or "", None)


def start(db: Session, sess: TestingSession) -> TestingTurn | None:
    if sess.status != "created":
        return None
    sess.status, sess.started_at = "active", now()
    event(db, sess, "session.started", "session", "ok")
    snap = sess.configuration_snapshot
    t = _add_turn(
        db, sess, "agent", "disclosure", snap["policy"]["disclosure_text"], {"fixed_line": True}
    )
    event(db, sess, "line.disclosure", "policy", "ok", turn=t.turn_index)
    return t


def _conversation(db: Session, sess: TestingSession) -> Conversation:
    conv = Conversation()
    for t in turns(db, sess):
        if t.content is None:
            continue
        if t.speaker == "caller":
            conv.add_caller(t.content)
        elif t.speaker == "agent" and t.kind != "disclosure":
            conv.add_ai(t.content)
    return conv


def _retrieve(db: Session, sess: TestingSession, query: str, turn: int) -> list[Evidence] | None:
    snap = sess.configuration_snapshot
    ids = snap.get("kb_collection_ids") or []
    if not ids:
        return None
    from app.services.kb import search as kbsearch
    from app.services.kb.embeddings import get_embedder

    started = time.monotonic()
    embedder = get_embedder()
    strategy = "hybrid" if embedder is not None else "keyword"
    try:
        items = kbsearch.evidence(db, sess.tenant_id, [uuid.UUID(c) for c in ids], query,
                                  max_evidence=int(snap.get("max_evidence") or 4),
                                  token_budget=get_settings().kb_context_token_budget, embedder=embedder)  # fmt: skip
        status = "hit" if items else "empty"
    except Exception:
        items, status = [], "failed"
    ms = (time.monotonic() - started) * 1000
    db.add(TestingRetrieval(
        tenant_id=sess.tenant_id, session_id=sess.id, turn_index=turn, query_redacted=redact(query)[0][:500],
        collection_ids=ids, strategy=strategy, status=status, latency_ms=round(ms),
        results=[{"source_id": i["source_id"], "title": i["title"], "anchor": i["anchor"], "priority": i["priority"],
                  "stale": i["stale"], "updated": i["updated"], "score": round(float(i.get("score") or 0), 4),
                  "snippet": i["text"][:400]} for i in items],
    ))  # fmt: skip
    event(db, sess, f"retrieval.{status}", "knowledge", "ok" if status != "failed" else "error", duration_ms=ms, turn=turn,
          meta={"results": len(items), "strategy": strategy})  # fmt: skip
    _observe(sess, "retrieval_ms", ms)
    return [
        Evidence(
            i["source_id"],
            i["title"],
            i["text"],
            i["anchor"],
            i["priority"],
            i["updated"],
            i["stale"],
        )
        for i in items
    ]


async def caller_turn(db: Session, sess: TestingSession, text: str, *, source: str = "manual",
                      llm_factory: LlmFactory | None = None) -> list[TestingTurn]:  # fmt: skip
    """One caller message → the agent's response, recorded with events. Returns new turns."""
    if sess.status == "created":
        start(db, sess)
    if sess.status != "active":
        raise AppError(
            "This test session has ended. Reset it to run again.", code="testing_session_ended"
        )
    text = " ".join(text.split())[:500]
    if not text:
        raise AppError("Enter a caller message.", code="invalid_test_turn")
    snap = sess.configuration_snapshot
    out: list[TestingTurn] = []
    caller = _add_turn(db, sess, "caller", source, redact(text)[0], {"source": source})
    out.append(caller)
    _bump(sess, "caller_turns")
    turn = caller.turn_index
    event(
        db,
        sess,
        "turn.caller",
        "caller",
        "ok",
        turn=turn,
        meta={"source": source, "chars": len(text)},
    )
    lang = _line_lang(sess, text)

    if detect_opt_out(text):  # same deterministic floor as live calls
        event(db, sess, "policy.opt_out", "policy", "ok", turn=turn)
        out.append(
            _add_turn(db, sess, "agent", "opt_out", LINES["opt_out"][lang], {"fixed_line": True})
        )
        end(db, sess, "opt_out")
        return out
    if snap.get("handoff_message") and detect_human_request(text):
        event(
            db,
            sess,
            "policy.handoff",
            "policy",
            "ok",
            turn=turn,
            meta={"action": "end_and_flag (simulated: no CRM write)"},
        )
        out.append(
            _add_turn(db, sess, "agent", "handoff", snap["handoff_message"], {"fixed_line": True})
        )
        end(db, sess, "handoff_requested")
        return out

    evidence = _retrieve(db, sess, text, turn)
    policy = _policy(snap)
    fixture = ((snap.get("scenario") or {}).get("config") or {}).get("fixture") or {}
    system = build_system(policy, snap["instructions"], CallContext(
        caller_first_name=fixture.get("caller_first_name") or None,
        language_hint=None if snap.get("language") == "multi" else snap.get("language")))  # fmt: skip
    request = build_request(system=system, conversation=_conversation(db, sess), policy=policy, evidence=evidence,
                            timeout_s=15.0)  # fmt: skip
    llm = (llm_factory or LLM_FACTORY["default"])(snap)
    if llm is None:
        event(
            db,
            sess,
            "llm.unavailable",
            "llm",
            "error",
            turn=turn,
            meta={"reason": "ANTHROPIC_API_KEY is not set"},
        )
        out.append(_add_turn(db, sess, "system", "llm_unavailable",
                             "The model is not configured (ANTHROPIC_API_KEY is not set), so the agent cannot reply. "
                             "Platform checks (disclosure, opt-out, handoff, knowledge) still ran.", {}))  # fmt: skip
        _bump(sess, "llm_failures")
        return out
    started = time.monotonic()
    first: float | None = None
    parts: list[str] = []
    usage: dict[str, int] = {}
    tool_calls = 0
    error: VoiceProviderError | None = None
    event(
        db,
        sess,
        "llm.started",
        "llm",
        "ok",
        turn=turn,
        meta={"model": snap["llm"]["model"], "evidence": len(evidence or [])},
    )
    try:
        stream = await llm.start(request)
        async for d in stream.deltas():
            if d.kind == "text":
                if first is None:
                    first = time.monotonic()
                parts.append(d.text)
            elif d.kind == "tool_call":
                decision = check_tool_call(policy, d.tool_name or "", calls_this_turn=tool_calls,
                                           calls_this_session=int((sess.metrics or {}).get("tool_calls", 0)))  # fmt: skip
                tool_calls += 1
                _bump(sess, "tool_calls_denied")
                event(db, sess, "tool.denied", "tools", "blocked", turn=turn,
                      meta={"tool": (d.tool_name or "")[:40], "reason": decision.reason})  # fmt: skip
            elif d.kind == "done" and d.usage:
                usage = {k: int(v) for k, v in d.usage.items()}
            elif d.kind == "error":
                error = d.error
    except VoiceProviderError as exc:
        error = exc
    total = (time.monotonic() - started) * 1000
    reply_text = "".join(parts).strip()
    if error is not None and not reply_text:
        event(
            db,
            sess,
            "llm.failed",
            "llm",
            "error",
            duration_ms=total,
            turn=turn,
            meta={"code": error.code},
        )
        out.append(
            _add_turn(
                db,
                sess,
                "system",
                "llm_error",
                f"The model call failed ({error.code}): {error.message}",
                {"code": error.code},
            )
        )
        _bump(sess, "llm_failures")
        failures = int((sess.metrics or {}).get("consecutive_failures", 0)) + 1
        m = dict(sess.metrics)
        m["consecutive_failures"] = failures
        sess.metrics = m
        if failures >= policy.max_consecutive_failures:
            out.append(
                _add_turn(
                    db,
                    sess,
                    "agent",
                    "trouble_end",
                    LINES["trouble_end"][lang],
                    {"fixed_line": True},
                )
            )
            end(db, sess, "failures", "failed")
        return out
    reply, truncated = clamp_response(policy, reply_text)
    if first is not None:
        _observe(sess, "llm_first_token_ms", (first - started) * 1000)
    _observe(sess, "llm_total_ms", total)
    for k, v in usage.items():
        _bump(sess, f"llm_{k}", v)
    m = dict(sess.metrics)
    m["consecutive_failures"] = 0
    sess.metrics = m
    event(db, sess, "llm.completed", "llm", "ok", duration_ms=total, turn=turn,
          meta={"first_token_ms": round((first - started) * 1000) if first else None, "truncated": truncated,
                "chars": len(reply), **({"usage": usage} if usage else {})})  # fmt: skip
    out.append(_add_turn(db, sess, "agent", "llm", reply,
                         {"truncated": truncated, "evidence": len(evidence or []), "retrieval": evidence is not None,
                          "first_token_ms": round((first - started) * 1000) if first else None, "total_ms": round(total)}))  # fmt: skip
    _bump(sess, "agent_turns")
    max_turns = int(snap["limits"]["max_turns"])
    if int((sess.metrics or {}).get("caller_turns", 0)) >= max_turns:
        out.append(
            _add_turn(db, sess, "agent", "goodbye", LINES["goodbye"][lang], {"fixed_line": True})
        )
        end(db, sess, "max_turns")
    return out


def reset(db: Session, sess: TestingSession) -> None:
    """Clears the conversation (keeps the immutable snapshot); a fresh start follows."""
    for model in (TestingTurn, TestingRetrieval):
        for row in db.scalars(
            select(model).where(model.session_id == sess.id, model.tenant_id == sess.tenant_id)
        ):
            db.delete(row)
    db.flush()
    sess.status, sess.end_reason, sess.started_at, sess.ended_at, sess.metrics = (
        "created",
        None,
        None,
        None,
        {},
    )
    event(db, sess, "session.reset", "session", "ok")


def snapshot_summary(snap: dict[str, Any]) -> dict[str, Any]:
    """Compact, comparable fingerprint (used by version comparison)."""
    return {
        "agent_version": snap["agent"].get("version_number"),
        "agent_source": snap["agent"]["source"],
        "llm_model": snap["llm"]["model"],
        "voice": (snap.get("voice") or {}).get("version_id"),
        "kb": sorted(snap.get("kb_collection_ids") or []),
        "language": snap.get("language"),
    }
