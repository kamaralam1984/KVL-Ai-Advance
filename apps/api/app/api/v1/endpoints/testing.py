# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/testing/* — Phase 12 AI Call Testing Lab (ADR-1201).

Simulation only: nothing here can place a call, send a message or write CRM data.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_agents import AiAgent, AiAgentVersion
from app.db.models_testing import (
    TestingAnnotation,
    TestingEvaluation,
    TestingEvent,
    TestingRetrieval,
    TestingScenario,
    TestingScenarioVersion,
    TestingSession,
    TestingSettings,
    TestingSuite,
    TestingSuiteRun,
    TestingTurn,
)
from app.services.kb.access import visible_collection_ids
from app.services.tenant_audit import record_tenant_event
from app.services.testing import engine, evaluation, suites
from app.services.testing import scenarios as scn
from app.services.testing import voice as tvoice
from app.services.testing.schema import CATEGORIES, EXPECTATIONS

router = APIRouter(
    prefix="/tenants/{tenant_id}/testing",
    tags=["testing"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


# ------------------------------------------------------------------ overview & capabilities


@router.get("/overview")
def overview(ctx: TenantContext = Depends(perm("testing.view"))) -> dict[str, Any]:
    since = engine.now() - timedelta(days=7)
    by_status = dict(ctx.db.execute(select(TestingSession.status, func.count()).where(
        TestingSession.tenant_id == ctx.tenant_id, TestingSession.created_at >= since).group_by(TestingSession.status)).all())  # fmt: skip
    evals = list(ctx.db.scalars(select(TestingEvaluation).where(TestingEvaluation.tenant_id == ctx.tenant_id,
                                                                TestingEvaluation.created_at >= since)))  # fmt: skip
    outcome: dict[str, int] = {}
    for e in evals:
        k = e.override_status or e.status
        outcome[k] = outcome.get(k, 0) + 1
    recent = ctx.db.scalars(select(TestingSession).where(TestingSession.tenant_id == ctx.tenant_id)
                            .order_by(TestingSession.created_at.desc()).limit(8))  # fmt: skip
    runs = ctx.db.scalars(select(TestingSuiteRun).where(TestingSuiteRun.tenant_id == ctx.tenant_id)
                          .order_by(TestingSuiteRun.created_at.desc()).limit(5))  # fmt: skip
    return {
        "window_days": 7,
        "sessions": {k: int(v) for k, v in by_status.items()},
        "evaluations": outcome,
        "critical_failures": sum(len(e.critical_failures or []) for e in evals),
        "sessions_today": engine.daily_count(ctx.db, ctx.tenant_id),
        "daily_limit": get_settings().testing_daily_session_limit,
        "recent_sessions": [_session_row(s) for s in recent],
        "recent_runs": [_run_row(ctx, r) for r in runs],
        "capabilities": tvoice.capabilities(),
    }


@router.get("/capabilities")
def capabilities(ctx: TenantContext = Depends(perm("testing.view"))) -> dict[str, Any]:
    return {**tvoice.capabilities(), "scenario_categories": list(CATEGORIES), "expectation_types": list(EXPECTATIONS),
            "llm_models": list(engine.LLM_MODELS), "rubric_version": evaluation.RUBRIC_VERSION,
            "rubric_weights": evaluation.DEFAULT_WEIGHTS, "sandbox": engine.SANDBOX,
            "max_turns": get_settings().testing_max_turns}  # fmt: skip


@router.get("/agents")
def agents(ctx: TenantContext = Depends(perm("testing.view"))) -> list[dict[str, Any]]:
    """Agents and their immutable versions (what a test can target)."""
    out = []
    for a in ctx.db.scalars(
        select(AiAgent)
        .where(AiAgent.tenant_id == ctx.tenant_id, AiAgent.status != "archived")
        .order_by(AiAgent.name)
    ):
        vs = ctx.db.scalars(select(AiAgentVersion).where(AiAgentVersion.tenant_id == ctx.tenant_id, AiAgentVersion.agent_id == a.id)
                            .order_by(AiAgentVersion.version_number.desc()).limit(20))  # fmt: skip
        out.append({"id": str(a.id), "name": a.name, "status": a.status, "draft_revision": a.draft_revision,
                    "published_version_id": str(a.published_version_id) if a.published_version_id else None,
                    "voice_bound": bool((a.draft_config.get("voice") or {}).get("profile_id")),
                    "kb_collections": len((a.draft_config.get("knowledge") or {}).get("collection_ids") or []),
                    "versions": [{"id": str(v.id), "version_number": v.version_number, "published_at": v.published_at.isoformat(),
                                  "current": v.id == a.published_version_id} for v in vs]})  # fmt: skip
    return out


class SetupIn(_Strict):
    agent_id: uuid.UUID
    version_id: uuid.UUID | None = None
    use_draft: bool = False
    llm_model: Literal["claude-opus-5-5", "claude-haiku-5-5"] = "claude-opus-5-5"
    scenario_id: uuid.UUID | None = None


def _visible(ctx: TenantContext) -> set[str]:
    return {str(x) for x in visible_collection_ids(ctx)} if ctx.can("kb.view") else set()


def _scenario_part(
    ctx: TenantContext, scenario_id: uuid.UUID | None
) -> tuple[dict[str, Any] | None, TestingScenarioVersion | None]:
    if scenario_id is None:
        return None, None
    s = scn.get(ctx, scenario_id)
    if s.status == "archived":
        raise AppError("Archived scenarios cannot run.", code="scenario_archived")
    report = scn.validate(scn.parse(s.config))
    if report.status == "blocked":
        raise AppError(
            "This scenario has blocked validation checks. Fix it first.", code="scenario_invalid"
        )
    v = scn.current_version(ctx, s)
    return {
        "id": str(s.id),
        "version_id": str(v.id),
        "version_number": v.version_number,
        **v.snapshot,
    }, v


def _snapshot(
    ctx: TenantContext, body: SetupIn
) -> tuple[dict[str, Any], TestingScenarioVersion | None]:
    if body.use_draft:
        ctx.require("agents.manage")  # testing an unpublished draft is an authoring action
    scenario, v = _scenario_part(ctx, body.scenario_id)
    snap = engine.build_snapshot(ctx.db, ctx.tenant_id, agent_id=body.agent_id, version_id=body.version_id,
                                 use_draft=body.use_draft, llm_model=body.llm_model, scenario=scenario,
                                 visible_collections=_visible(ctx))  # fmt: skip
    return snap, v


@router.post("/configurations/validate")
def validate_configuration(
    body: SetupIn, ctx: TenantContext = Depends(perm("testing.view", True))
) -> dict[str, Any]:
    snap, _ = _snapshot(ctx, body)
    return {"snapshot": {k: snap[k] for k in ("agent", "language", "kb_collection_ids", "voice", "llm", "limits", "sandbox", "warnings")},
            "capabilities": tvoice.capabilities(snap)}  # fmt: skip


# ------------------------------------------------------------------ sessions


def _session_row(s: TestingSession) -> dict[str, Any]:
    a = s.configuration_snapshot.get("agent", {})
    sc = s.configuration_snapshot.get("scenario") or {}
    return {"id": str(s.id), "name": s.name, "mode": s.mode, "status": s.status, "end_reason": s.end_reason,
            "agent_name": a.get("name"), "agent_source": a.get("source"), "agent_version": a.get("version_number"),
            "scenario": sc.get("name"), "suite_run_id": str(s.suite_run_id) if s.suite_run_id else None,
            "created_at": s.created_at.isoformat(), "ended_at": _iso(s.ended_at)}  # fmt: skip


def _get_session(ctx: TenantContext, session_id: uuid.UUID) -> TestingSession:
    s: TestingSession | None = ctx.db.scalar(
        select(TestingSession).where(
            TestingSession.id == session_id, TestingSession.tenant_id == ctx.tenant_id
        )
    )
    if s is None:
        raise NotFoundError("Test session not found.", code="testing_session_not_found")
    return s


def _turn(t: TestingTurn) -> dict[str, Any]:
    return {"index": t.turn_index, "speaker": t.speaker, "kind": t.kind, "content": t.content, "meta": t.meta,
            "at": t.created_at.isoformat()}  # fmt: skip


def _eval(e: TestingEvaluation | None) -> dict[str, Any] | None:
    if e is None:
        return None
    return {"id": str(e.id), "rubric_version": e.rubric_version, "evaluator_type": e.evaluator_type, "status": e.status,
            "effective_status": e.override_status or e.status, "score": e.score, "score_summary": e.score_summary,
            "results": e.results, "critical_failures": e.critical_failures, "override_status": e.override_status,
            "override_reason": e.override_reason, "reviewed_at": _iso(e.reviewed_at), "created_at": e.created_at.isoformat()}  # fmt: skip


def _detail(ctx: TenantContext, s: TestingSession) -> dict[str, Any]:
    ctx.db.refresh(s)
    snap = s.configuration_snapshot
    script = ((snap.get("scenario") or {}).get("config") or {}).get("script") or []
    used = ctx.db.scalar(select(func.count()).select_from(TestingTurn).where(
        TestingTurn.session_id == s.id, TestingTurn.tenant_id == ctx.tenant_id, TestingTurn.kind == "script")) or 0  # fmt: skip
    return {**_session_row(s), "snapshot": snap, "metrics": {k: v for k, v in (s.metrics or {}).items() if not k.endswith("_samples")},
            "turns": [_turn(t) for t in engine.turns(ctx.db, s)], "evaluation": _eval(evaluation.latest(ctx.db, s)),
            "script": {"total": len(script), "next": int(used), "remaining": max(0, len(script) - int(used))},
            "capabilities": tvoice.capabilities(snap), "retention_expires_at": _iso(s.retention_expires_at)}  # fmt: skip


class SessionIn(SetupIn):
    name: Annotated[str, Field(max_length=160)] = ""
    mode: Literal["text", "voice", "scenario"] = "text"
    acknowledge_safety: bool


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionIn,
    ctx: TenantContext = Depends(perm("testing.run", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    if not body.acknowledge_safety:
        raise AppError(
            "Confirm the test-session safety notice first.", code="testing_safety_unconfirmed"
        )
    if body.mode == "scenario" and body.scenario_id is None:
        raise AppError("Choose a scenario for scenario mode.", code="invalid_test_config")
    limiter.hit("testing_session_user", str(ctx.user_id))
    snap, v = _snapshot(ctx, SetupIn(**body.model_dump(include=set(SetupIn.model_fields))))
    name = (
        body.name.strip()
        or f"{snap['agent']['name']} · {('draft' if body.use_draft else 'v' + str(snap['agent']['version_number']))}"
    )
    s = engine.create_session(ctx.db, ctx.tenant_id, user_id=ctx.user_id, name=name, mode=body.mode, snapshot=snap,
                              scenario_id=body.scenario_id, scenario_version_id=v.id if v else None)  # fmt: skip
    engine.start(ctx.db, s)
    record_tenant_event(ctx.db, ctx.tenant_id, "testing.session_created", actor_user_id=ctx.user_id, resource_type="testing_session",
                        resource_id=s.id, details={"mode": body.mode, "agent_source": snap["agent"]["source"],
                                                   "agent_version": snap["agent"]["version_number"]})  # fmt: skip
    ctx.db.commit()
    return _detail(ctx, s)


@router.get("/sessions")
def list_sessions(
    ctx: TenantContext = Depends(perm("testing.view")),
    status_: Annotated[
        Literal["created", "active", "completed", "stopped", "failed"] | None, Query(alias="status")
    ] = None,
    mode: Annotated[Literal["text", "voice", "scenario", "suite"] | None, Query()] = None,
    agent_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
) -> list[dict[str, Any]]:
    stmt = select(TestingSession).where(TestingSession.tenant_id == ctx.tenant_id)
    if status_:
        stmt = stmt.where(TestingSession.status == status_)
    if mode:
        stmt = stmt.where(TestingSession.mode == mode)
    if agent_id:
        stmt = stmt.where(TestingSession.agent_id == agent_id)
    if q:
        stmt = stmt.where(TestingSession.name.ilike(f"%{q.strip()}%"))
    return [
        _session_row(s)
        for s in ctx.db.scalars(stmt.order_by(TestingSession.created_at.desc()).limit(100))
    ]


@router.get("/sessions/{session_id}")
def get_session(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> dict[str, Any]:
    return _detail(ctx, _get_session(ctx, session_id))


class TurnIn(_Strict):
    text: Annotated[str, Field(min_length=1, max_length=500)]


@router.post("/sessions/{session_id}/turn")
async def turn(
    session_id: uuid.UUID,
    body: TurnIn,
    ctx: TenantContext = Depends(perm("testing.run", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("testing_turn_user", str(ctx.user_id))
    s = _get_session(ctx, session_id)
    if s.mode == "suite":
        raise AppError("Suite sessions are run by the worker.", code="invalid_test_turn")
    await engine.caller_turn(ctx.db, s, body.text, source="manual")
    ctx.db.commit()
    return _detail(ctx, s)


@router.post("/sessions/{session_id}/next-scripted")
async def next_scripted(
    session_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("testing.run", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("testing_turn_user", str(ctx.user_id))
    s = _get_session(ctx, session_id)
    script = ((s.configuration_snapshot.get("scenario") or {}).get("config") or {}).get(
        "script"
    ) or []
    used = int(ctx.db.scalar(select(func.count()).select_from(TestingTurn).where(
        TestingTurn.session_id == s.id, TestingTurn.tenant_id == ctx.tenant_id, TestingTurn.kind == "script")) or 0)  # fmt: skip
    if used >= len(script):
        raise AppError("The scenario script has no more turns.", code="testing_script_done")
    await engine.caller_turn(ctx.db, s, script[used], source="script")
    if s.status == "active" and used + 1 >= len(script):
        engine.end(ctx.db, s, "script_complete")
    ctx.db.commit()
    return _detail(ctx, s)


@router.post("/sessions/{session_id}/voice-turn")
async def voice_turn(
    session_id: uuid.UUID,
    audio: Annotated[UploadFile, File()],
    ctx: TenantContext = Depends(perm("testing.run", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("testing_turn_user", str(ctx.user_id))
    s = _get_session(ctx, session_id)
    data = await audio.read(tvoice.MAX_UPLOAD_BYTES + 1)
    transcript = tvoice.transcribe(ctx.db, s, data, audio.content_type or "")
    await engine.caller_turn(ctx.db, s, transcript, source="voice")
    ctx.db.commit()
    return _detail(ctx, s)


@router.get("/sessions/{session_id}/turns/{turn_index}/audio")
def turn_audio(
    session_id: uuid.UUID,
    turn_index: int,
    ctx: TenantContext = Depends(perm("testing.run")),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    limiter.hit("testing_turn_user", str(ctx.user_id))
    audio, media = tvoice.turn_audio(ctx.db, _get_session(ctx, session_id), turn_index)
    return Response(content=audio, media_type=media, headers={"Cache-Control": "no-store"})


@router.post("/sessions/{session_id}/stop")
def stop(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.run", True))
) -> dict[str, Any]:
    s = _get_session(ctx, session_id)
    if s.status in ("created", "active"):
        engine.end(ctx.db, s, "stopped_by_tester", "stopped")
    ctx.db.commit()
    return _detail(ctx, s)


@router.post("/sessions/{session_id}/reset")
def reset(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.run", True))
) -> dict[str, Any]:
    s = _get_session(ctx, session_id)
    if s.mode == "suite":
        raise AppError("Suite sessions cannot be reset; rerun the suite.", code="invalid_test_turn")
    engine.reset(ctx.db, s)
    engine.start(ctx.db, s)
    ctx.db.commit()
    return _detail(ctx, s)


@router.get("/sessions/{session_id}/events")
def events(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> list[dict[str, Any]]:
    s = _get_session(ctx, session_id)
    rows = ctx.db.scalars(
        select(TestingEvent)
        .where(TestingEvent.session_id == s.id, TestingEvent.tenant_id == ctx.tenant_id)
        .order_by(TestingEvent.seq)
    )
    return [{"seq": e.seq, "type": e.event_type, "component": e.component, "status": e.status, "duration_ms": e.duration_ms,
             "turn": e.turn_index, "meta": e.safe_metadata, "correlation_id": e.correlation_id, "at": e.occurred_at.isoformat()} for e in rows]  # fmt: skip


@router.get("/sessions/{session_id}/retrieval")
def retrieval(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> list[dict[str, Any]]:
    s = _get_session(ctx, session_id)
    rows = ctx.db.scalars(select(TestingRetrieval).where(TestingRetrieval.session_id == s.id, TestingRetrieval.tenant_id == ctx.tenant_id)
                          .order_by(TestingRetrieval.turn_index))  # fmt: skip
    return [{"turn": r.turn_index, "query": r.query_redacted, "collections": r.collection_ids, "strategy": r.strategy,
             "status": r.status, "latency_ms": r.latency_ms, "results": r.results} for r in rows]  # fmt: skip


@router.post("/sessions/{session_id}/evaluate")
def evaluate(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.run", True))
) -> dict[str, Any]:
    s = _get_session(ctx, session_id)
    if s.status in ("created",):
        raise AppError("Run the session before evaluating it.", code="testing_not_run")
    ev = evaluation.evaluate(ctx.db, s)
    ctx.db.commit()
    return _eval(ev) or {}


class OverrideIn(_Strict):
    status: Literal["passed", "failed", "needs_review"]
    reason: Annotated[str, Field(min_length=10, max_length=500)]


@router.post("/evaluations/{evaluation_id}/override")
def override(
    evaluation_id: uuid.UUID,
    body: OverrideIn,
    ctx: TenantContext = Depends(perm("testing.review", True)),
) -> dict[str, Any]:
    return _eval(evaluation.override(ctx, evaluation_id, body.status, body.reason)) or {}


class AnnotationIn(_Strict):
    turn_index: int | None = None
    label: Literal[
        "note",
        "missing_knowledge",
        "irrelevant_knowledge",
        "conflicting_knowledge",
        "outdated_knowledge",
        "bad_reply",
        "good_reply",
    ] = "note"
    note: Annotated[str, Field(min_length=1, max_length=1000)]


@router.post("/sessions/{session_id}/annotations", status_code=status.HTTP_201_CREATED)
def annotate(
    session_id: uuid.UUID,
    body: AnnotationIn,
    ctx: TenantContext = Depends(perm("testing.run", True)),
) -> dict[str, Any]:
    s = _get_session(ctx, session_id)
    a = TestingAnnotation(tenant_id=ctx.tenant_id, session_id=s.id, turn_index=body.turn_index, label=body.label,
                          note=body.note.strip(), created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(a)
    ctx.db.commit()
    return {
        "id": str(a.id),
        "turn": a.turn_index,
        "label": a.label,
        "note": a.note,
        "at": a.created_at.isoformat(),
    }


@router.get("/sessions/{session_id}/annotations")
def list_annotations(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> list[dict[str, Any]]:
    s = _get_session(ctx, session_id)
    rows = ctx.db.scalars(select(TestingAnnotation).where(TestingAnnotation.session_id == s.id, TestingAnnotation.tenant_id == ctx.tenant_id)
                          .order_by(TestingAnnotation.created_at))  # fmt: skip
    return [
        {
            "id": str(a.id),
            "turn": a.turn_index,
            "label": a.label,
            "note": a.note,
            "at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/sessions/{session_id}/export")
def export_session(
    session_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("testing.export")),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    if not engine.tenant_settings(ctx.db, ctx.tenant_id).export_enabled:
        raise AppError("Exports are turned off for this workspace.", code="testing_export_disabled")
    limiter.hit("testing_export_user", str(ctx.user_id))
    s = _get_session(ctx, session_id)
    payload: dict[str, Any] = {"notice": "SIMULATION / TEST SESSION - not a real customer call. Long numbers are masked.",
               **_detail(ctx, s), "events": events(session_id, ctx), "retrieval": retrieval(session_id, ctx),
               "annotations": list_annotations(session_id, ctx)}  # fmt: skip
    payload["snapshot"] = {k: v for k, v in payload["snapshot"].items() if k != "instructions"}
    record_tenant_event(ctx.db, ctx.tenant_id, "testing.report_exported", actor_user_id=ctx.user_id, resource_type="testing_session",
                        resource_id=s.id, details={"format": "json"})  # fmt: skip
    ctx.db.commit()
    return Response(content=json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="test-session-{s.id}.json"', "Cache-Control": "no-store"})  # fmt: skip


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.delete", True))
) -> Response:
    s = _get_session(ctx, session_id)
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "testing.session_deleted",
        actor_user_id=ctx.user_id,
        resource_type="testing_session",
        resource_id=s.id,
    )
    ctx.db.delete(s)
    ctx.db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ scenarios


def _scenario(s: TestingScenario, full: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"id": str(s.id), "name": s.name, "description": s.description, "category": s.category, "tags": s.tags,
           "severity": s.severity, "status": s.status, "version_number": s.version_number,
           "script_turns": len(s.config.get("script") or []), "expectations": len(s.config.get("expectations") or []),
           "updated_at": s.updated_at.isoformat()}  # fmt: skip
    if full:
        out["config"] = s.config
        out["validation"] = scn.validate(scn.parse(s.config)).as_dict()
    return out


Severity = Literal["low", "normal", "high", "critical"]


class ScenarioIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    description: Annotated[str, Field(max_length=500)] | None = None
    category: Literal[CATEGORIES] = "happy_path"  # type: ignore[valid-type]
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] = []
    severity: Severity = "normal"
    config: dict[str, Any] = {}


class ScenarioPatch(_Strict):
    version: int
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None
    category: Literal[CATEGORIES] | None = None  # type: ignore[valid-type]
    tags: Annotated[list[Annotated[str, Field(max_length=30)]], Field(max_length=10)] | None = None
    severity: Severity | None = None
    config: dict[str, Any] | None = None


@router.get("/scenarios")
def list_scenarios(ctx: TenantContext = Depends(perm("testing.view")),
                   status_: Annotated[Literal["draft", "active", "archived"] | None, Query(alias="status")] = None,
                   category: Annotated[str | None, Query(max_length=40)] = None, q: Annotated[str | None, Query(max_length=80)] = None) -> list[dict[str, Any]]:  # fmt: skip
    return [_scenario(s) for s in scn.listing(ctx, status_, category, q)]


@router.post("/scenarios", status_code=status.HTTP_201_CREATED)
def create_scenario(
    body: ScenarioIn, ctx: TenantContext = Depends(perm("testing.scenarios.manage", True))
) -> dict[str, Any]:
    s = scn.create(ctx, name=body.name, description=body.description, category=body.category, tags=body.tags,
                   severity=body.severity, config=body.config)  # fmt: skip
    return _scenario(s, True)


@router.get("/scenarios/{scenario_id}")
def get_scenario(
    scenario_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> dict[str, Any]:
    return _scenario(scn.get(ctx, scenario_id), True)


@router.patch("/scenarios/{scenario_id}")
def update_scenario(
    scenario_id: uuid.UUID,
    body: ScenarioPatch,
    ctx: TenantContext = Depends(perm("testing.scenarios.manage", True)),
) -> dict[str, Any]:
    s = scn.update(ctx, scenario_id, version=body.version, name=body.name, description=body.description, category=body.category,
                   tags=body.tags, severity=body.severity, config=body.config)  # fmt: skip
    return _scenario(s, True)


@router.post("/scenarios/{scenario_id}/validate")
def validate_scenario(
    scenario_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view", True))
) -> dict[str, Any]:
    return scn.validate(scn.parse(scn.get(ctx, scenario_id).config)).as_dict()


class DuplicateIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)]


@router.post("/scenarios/{scenario_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate_scenario(
    scenario_id: uuid.UUID,
    body: DuplicateIn,
    ctx: TenantContext = Depends(perm("testing.scenarios.manage", True)),
) -> dict[str, Any]:
    return _scenario(scn.duplicate(ctx, scenario_id, body.name), True)


@router.post("/scenarios/{scenario_id}/activate")
def activate_scenario(
    scenario_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.scenarios.manage", True))
) -> dict[str, Any]:
    return _scenario(scn.set_status(ctx, scenario_id, "active"), True)


@router.post("/scenarios/{scenario_id}/archive")
def archive_scenario(
    scenario_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.scenarios.manage", True))
) -> dict[str, Any]:
    return _scenario(scn.set_status(ctx, scenario_id, "archived"), True)


@router.get("/scenarios/{scenario_id}/versions")
def scenario_versions(
    scenario_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> list[dict[str, Any]]:
    return [{"id": str(v.id), "version_number": v.version_number, "created_at": v.created_at.isoformat(), "snapshot": v.snapshot}
            for v in scn.versions(ctx, scenario_id)]  # fmt: skip


# ------------------------------------------------------------------ suites & runs


def _suite(ctx: TenantContext, s: TestingSuite) -> dict[str, Any]:
    cs = suites.cases(ctx, s.id)
    names = (
        {
            x.id: x.name
            for x in ctx.db.scalars(
                select(TestingScenario).where(TestingScenario.id.in_([c.scenario_id for c in cs]))
            )
        }
        if cs
        else {}
    )
    return {"id": str(s.id), "name": s.name, "description": s.description, "status": s.status, "configuration": s.configuration,
            "cases": [{"scenario_id": str(c.scenario_id), "name": names.get(c.scenario_id, "?"), "order": c.order_index} for c in cs],
            "updated_at": s.updated_at.isoformat()}  # fmt: skip


def _run_row(ctx: TenantContext, r: TestingSuiteRun) -> dict[str, Any]:
    suite = ctx.db.get(TestingSuite, r.suite_id)
    return {"id": str(r.id), "suite_id": str(r.suite_id), "suite": suite.name if suite else "?", "status": r.status,
            "agent_version": r.run_config.get("agent_version_number"), "agent_id": str(r.agent_id),
            "baseline_run_id": str(r.baseline_run_id) if r.baseline_run_id else None, "summary": r.summary,
            "cancel_requested": r.cancel_requested, "created_at": r.created_at.isoformat(), "started_at": _iso(r.started_at),
            "ended_at": _iso(r.ended_at)}  # fmt: skip


class SuiteIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    description: Annotated[str, Field(max_length=500)] | None = None
    scenario_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]
    configuration: dict[str, Any] = {}


class SuitePatch(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=500)] | None = None
    scenario_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)] | None = None
    configuration: dict[str, Any] | None = None
    status: Literal["active", "archived"] | None = None


@router.get("/suites")
def list_suites(ctx: TenantContext = Depends(perm("testing.view"))) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(
        select(TestingSuite)
        .where(TestingSuite.tenant_id == ctx.tenant_id)
        .order_by(TestingSuite.updated_at.desc())
        .limit(200)
    )
    return [_suite(ctx, s) for s in rows]


@router.post("/suites", status_code=status.HTTP_201_CREATED)
def create_suite(
    body: SuiteIn, ctx: TenantContext = Depends(perm("testing.scenarios.manage", True))
) -> dict[str, Any]:
    return _suite(
        ctx,
        suites.create_suite(
            ctx, body.name, body.description, body.scenario_ids, body.configuration
        ),
    )


@router.get("/suites/{suite_id}")
def get_suite(
    suite_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> dict[str, Any]:
    return _suite(ctx, suites.get_suite(ctx, suite_id))


@router.patch("/suites/{suite_id}")
def update_suite(
    suite_id: uuid.UUID,
    body: SuitePatch,
    ctx: TenantContext = Depends(perm("testing.scenarios.manage", True)),
) -> dict[str, Any]:
    return _suite(ctx, suites.update_suite(ctx, suite_id, name=body.name, description=body.description, scenario_ids=body.scenario_ids,
                                           configuration=body.configuration, status=body.status))  # fmt: skip


class RunIn(_Strict):
    agent_id: uuid.UUID
    version_id: uuid.UUID | None = None
    baseline_run_id: uuid.UUID | None = None
    idempotency_key: Annotated[str, Field(min_length=8, max_length=80)]


@router.post("/suites/{suite_id}/runs", status_code=status.HTTP_201_CREATED)
def start_run(
    suite_id: uuid.UUID,
    body: RunIn,
    response: Response,
    ctx: TenantContext = Depends(perm("testing.run", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("testing_suite_run_tenant", str(ctx.tenant_id))
    run, created = suites.start_run(ctx, suite_id, agent_id=body.agent_id, version_id=body.version_id,
                                    baseline_run_id=body.baseline_run_id, idempotency_key=body.idempotency_key)  # fmt: skip
    if not created:
        response.status_code = status.HTTP_200_OK
    return run_detail(run.id, ctx)


@router.get("/suites/{suite_id}/runs")
def suite_runs(
    suite_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> list[dict[str, Any]]:
    suites.get_suite(ctx, suite_id)
    rows = ctx.db.scalars(select(TestingSuiteRun).where(TestingSuiteRun.tenant_id == ctx.tenant_id, TestingSuiteRun.suite_id == suite_id)
                          .order_by(TestingSuiteRun.created_at.desc()).limit(50))  # fmt: skip
    return [_run_row(ctx, r) for r in rows]


@router.get("/suite-runs/{run_id}")
def run_detail(
    run_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> dict[str, Any]:
    r = suites.get_run(ctx, run_id)
    ctx.db.refresh(r)
    cases = []
    for c in suites.run_cases(ctx.db, r):
        v = ctx.db.get(TestingScenarioVersion, c.scenario_version_id)
        cases.append({"id": str(c.id), "scenario_id": str(c.scenario_id), "scenario": v.snapshot["name"] if v else "?",
                      "scenario_version": v.version_number if v else None, "status": c.status, "attempt": c.attempt,
                      "session_id": str(c.session_id) if c.session_id else None, "result": c.result_summary,
                      "error": c.error_summary, "started_at": _iso(c.started_at), "ended_at": _iso(c.ended_at)})  # fmt: skip
    live = suites.summarize(ctx.db, r)
    return {**_run_row(ctx, r), "cases": cases, "live_summary": live}


@router.post("/suite-runs/{run_id}/cancel")
def cancel_run(
    run_id: uuid.UUID, ctx: TenantContext = Depends(perm("testing.run", True))
) -> dict[str, Any]:
    suites.cancel_run(ctx, run_id)
    return run_detail(run_id, ctx)


@router.get("/suite-runs/{run_id}/report")
def run_report(
    run_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("testing.export")),
    fmt: Annotated[Literal["csv", "json"], Query(alias="format")] = "csv",
) -> Response:
    if not engine.tenant_settings(ctx.db, ctx.tenant_id).export_enabled:
        raise AppError("Exports are turned off for this workspace.", code="testing_export_disabled")
    r = suites.get_run(ctx, run_id)
    record_tenant_event(ctx.db, ctx.tenant_id, "testing.report_exported", actor_user_id=ctx.user_id, resource_type="testing_suite_run",
                        resource_id=r.id, details={"format": fmt})  # fmt: skip
    ctx.db.commit()
    if fmt == "json":
        body = json.dumps(
            {
                "notice": "SIMULATION / TEST RESULTS - not real customer calls.",
                **run_detail(run_id, ctx),
            },
            indent=2,
        )
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="suite-run-{r.id}.json"'},
        )
    return Response(
        content=suites.run_csv(ctx, r),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="suite-run-{r.id}.csv"'},
    )


@router.get("/compare")
def compare(
    baseline: uuid.UUID, candidate: uuid.UUID, ctx: TenantContext = Depends(perm("testing.view"))
) -> dict[str, Any]:
    return suites.compare(ctx, baseline, candidate)


# ------------------------------------------------------------------ settings


class SettingsIn(_Strict):
    retention_days: Annotated[int, Field(ge=1, le=365)]
    store_transcripts: bool
    export_enabled: bool
    weights: dict[
        Literal["reliability", "policy", "expectations", "grounding", "quality"],
        Annotated[int, Field(ge=0, le=100)],
    ] = {}


def _settings_out(st: TestingSettings) -> dict[str, Any]:
    return {"retention_days": st.retention_days, "store_transcripts": st.store_transcripts, "export_enabled": st.export_enabled,
            "weights": {**evaluation.DEFAULT_WEIGHTS, **(st.rubric or {}).get("weights", {})}, "rubric_version": evaluation.RUBRIC_VERSION}  # fmt: skip


@router.get("/settings")
def get_settings_(ctx: TenantContext = Depends(perm("testing.view"))) -> dict[str, Any]:
    return _settings_out(engine.tenant_settings(ctx.db, ctx.tenant_id))


@router.put("/settings")
def put_settings(
    body: SettingsIn, ctx: TenantContext = Depends(perm("testing.delete", True))
) -> dict[str, Any]:
    st = engine.tenant_settings(ctx.db, ctx.tenant_id)
    before = _settings_out(st)
    st.retention_days, st.store_transcripts, st.export_enabled = (
        body.retention_days,
        body.store_transcripts,
        body.export_enabled,
    )
    st.rubric = {"weights": dict(body.weights)}
    st.updated_by = ctx.user_id
    ctx.db.add(st)
    record_tenant_event(ctx.db, ctx.tenant_id, "testing.settings_updated", actor_user_id=ctx.user_id, resource_type="testing_settings",
                        details={"before": before, "after": body.model_dump()})  # fmt: skip
    ctx.db.commit()
    return _settings_out(st)
