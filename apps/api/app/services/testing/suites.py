# ruff: noqa: E501
"""Test suites, batch runner and version comparison (Phase 12.8), ADR-1201.

A run pins the agent version and each scenario's current version at enqueue time.
Cases are processed by the worker (`python -m app.cli kb-worker` also drains testing
cases): claimed across tenants with SKIP LOCKED, then executed under that tenant's RLS
context. Each case is one scripted simulation + evaluation, persisted as it completes.
Transient model errors (rate limit, timeout, unavailable) are retried up to
TESTING_CASE_MAX_ATTEMPTS with the attempt count visible. Cancel stops queued cases and
is checked between turns of a running case. Idempotency keys prevent duplicate runs.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import time
import uuid
from datetime import timedelta
from typing import Any, Final

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_testing import (
    TestingScenario,
    TestingScenarioVersion,
    TestingSession,
    TestingSuite,
    TestingSuiteCase,
    TestingSuiteRun,
    TestingSuiteRunCase,
)
from app.services.tenant_audit import record_tenant_event
from app.services.testing import engine, evaluation
from app.services.testing.engine import LlmFactory, now

logger = logging.getLogger("kvl.testing")
TRANSIENT: Final = ("rate_limited", "timeout", "unavailable")


def _audit(ctx: TenantContext, event: str, rid: uuid.UUID, **details: Any) -> None:
    record_tenant_event(ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id,
                        resource_type="testing_suite", resource_id=rid, details=details)  # fmt: skip


# ------------------------------------------------------------------ suites


def get_suite(ctx: TenantContext, suite_id: uuid.UUID) -> TestingSuite:
    s: TestingSuite | None = ctx.db.scalar(
        select(TestingSuite).where(
            TestingSuite.id == suite_id, TestingSuite.tenant_id == ctx.tenant_id
        )
    )
    if s is None:
        raise NotFoundError("Suite not found.", code="suite_not_found")
    return s


def cases(ctx: TenantContext, suite_id: uuid.UUID) -> list[TestingSuiteCase]:
    return list(ctx.db.scalars(select(TestingSuiteCase).where(TestingSuiteCase.suite_id == suite_id,
                                                              TestingSuiteCase.tenant_id == ctx.tenant_id).order_by(TestingSuiteCase.order_index)))  # fmt: skip


def _set_cases(ctx: TenantContext, suite: TestingSuite, scenario_ids: list[uuid.UUID]) -> None:
    limit = get_settings().testing_suite_max_cases
    ids = list(dict.fromkeys(scenario_ids))
    if not ids:
        raise AppError("Add at least one scenario.", code="invalid_suite")
    if len(ids) > limit:
        raise AppError(f"A suite can have at most {limit} scenarios.", code="invalid_suite")
    found = {
        s.id: s
        for s in ctx.db.scalars(
            select(TestingScenario).where(
                TestingScenario.tenant_id == ctx.tenant_id, TestingScenario.id.in_(ids)
            )
        )
    }
    missing = [i for i in ids if i not in found or found[i].status == "archived"]
    if missing:
        raise AppError("Some scenarios are missing or archived.", code="invalid_suite")
    for c in cases(ctx, suite.id):
        ctx.db.delete(c)
    ctx.db.flush()
    for i, sid in enumerate(ids):
        ctx.db.add(
            TestingSuiteCase(
                tenant_id=ctx.tenant_id, suite_id=suite.id, scenario_id=sid, order_index=i
            )
        )


def create_suite(
    ctx: TenantContext,
    name: str,
    description: str | None,
    scenario_ids: list[uuid.UUID],
    configuration: dict[str, Any],
) -> TestingSuite:
    ctx.require("testing.scenarios.manage")
    name = " ".join(name.split())
    if not 2 <= len(name) <= 120:
        raise AppError("Name must be 2 to 120 characters.", code="invalid_suite")
    s = TestingSuite(tenant_id=ctx.tenant_id, name=name, description=(description or "").strip()[:500] or None,
                     configuration=_config(configuration), created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(s)
    ctx.db.flush()
    _set_cases(ctx, s, scenario_ids)
    _audit(ctx, "testing.suite_created", s.id, cases=len(scenario_ids))
    ctx.db.commit()
    return s


def _config(raw: dict[str, Any]) -> dict[str, Any]:
    model = raw.get("llm_model", "claude-opus-5-5")
    if model not in engine.LLM_MODELS:
        raise AppError("Unsupported model.", code="invalid_suite")
    return {
        "llm_model": model,
        "max_attempts": max(
            1, min(int(raw.get("max_attempts", 2)), get_settings().testing_case_max_attempts)
        ),
    }


def update_suite(ctx: TenantContext, suite_id: uuid.UUID, *, name: str | None, description: str | None,
                 scenario_ids: list[uuid.UUID] | None, configuration: dict[str, Any] | None, status: str | None) -> TestingSuite:  # fmt: skip
    ctx.require("testing.scenarios.manage")
    s = get_suite(ctx, suite_id)
    if name is not None:
        s.name = " ".join(name.split())[:120]
    if description is not None:
        s.description = description.strip()[:500] or None
    if configuration is not None:
        s.configuration = _config(configuration)
    if scenario_ids is not None:
        _set_cases(ctx, s, scenario_ids)
    if status in ("active", "archived"):
        s.status = status
    _audit(ctx, "testing.suite_updated", s.id)
    ctx.db.commit()
    return s


# ------------------------------------------------------------------ runs


def get_run(ctx: TenantContext, run_id: uuid.UUID) -> TestingSuiteRun:
    r: TestingSuiteRun | None = ctx.db.scalar(
        select(TestingSuiteRun).where(
            TestingSuiteRun.id == run_id, TestingSuiteRun.tenant_id == ctx.tenant_id
        )
    )
    if r is None:
        raise NotFoundError("Suite run not found.", code="suite_run_not_found")
    return r


def run_cases(db: Session, run: TestingSuiteRun) -> list[TestingSuiteRunCase]:
    return list(db.scalars(select(TestingSuiteRunCase).where(TestingSuiteRunCase.run_id == run.id,
                                                             TestingSuiteRunCase.tenant_id == run.tenant_id).order_by(TestingSuiteRunCase.order_index)))  # fmt: skip


def start_run(ctx: TenantContext, suite_id: uuid.UUID, *, agent_id: uuid.UUID, version_id: uuid.UUID | None,
              baseline_run_id: uuid.UUID | None, idempotency_key: str) -> tuple[TestingSuiteRun, bool]:  # fmt: skip
    ctx.require("testing.run")
    existing = ctx.db.scalar(select(TestingSuiteRun).where(TestingSuiteRun.tenant_id == ctx.tenant_id,
                                                           TestingSuiteRun.idempotency_key == idempotency_key))  # fmt: skip
    if existing is not None:
        return existing, False
    suite = get_suite(ctx, suite_id)
    if suite.status != "active":
        raise AppError("Archived suites cannot run.", code="suite_archived")
    if baseline_run_id is not None:
        get_run(ctx, baseline_run_id)
    # Validate the target now (immutable published version; drafts are not suite targets).
    snap = engine.build_snapshot(ctx.db, ctx.tenant_id, agent_id=agent_id, version_id=version_id, use_draft=False,
                                 llm_model=suite.configuration.get("llm_model", "claude-opus-5-5"), scenario=None,
                                 visible_collections=None)  # fmt: skip
    run = TestingSuiteRun(
        tenant_id=ctx.tenant_id, suite_id=suite.id, agent_id=agent_id, agent_version_id=uuid.UUID(snap["agent"]["version_id"]),
        baseline_run_id=baseline_run_id, idempotency_key=idempotency_key, status="queued",
        run_config={**suite.configuration, "agent_version_number": snap["agent"]["version_number"],
                    "fingerprint": engine.snapshot_summary(snap)}, created_by=ctx.user_id,
    )  # fmt: skip
    ctx.db.add(run)
    ctx.db.flush()
    for c in cases(ctx, suite.id):
        sc = ctx.db.get(TestingScenario, c.scenario_id)
        if sc is None or sc.current_version_id is None:
            continue
        ctx.db.add(TestingSuiteRunCase(tenant_id=ctx.tenant_id, run_id=run.id, scenario_id=sc.id,
                                       scenario_version_id=sc.current_version_id, order_index=c.order_index, status="queued"))  # fmt: skip
    _audit(
        ctx,
        "testing.suite_run_started",
        run.id,
        suite=str(suite.id),
        agent_version=snap["agent"]["version_number"],
    )
    ctx.db.commit()
    return run, True


def cancel_run(ctx: TenantContext, run_id: uuid.UUID) -> TestingSuiteRun:
    ctx.require("testing.run")
    run = get_run(ctx, run_id)
    if run.status in ("completed", "cancelled", "failed"):
        return run
    run.cancel_requested = True
    for c in run_cases(ctx.db, run):
        if c.status == "queued":
            c.status, c.ended_at = "cancelled", now()
    _finish_if_done(ctx.db, run)
    _audit(ctx, "testing.suite_run_cancelled", run.id)
    ctx.db.commit()
    return run


def summarize(db: Session, run: TestingSuiteRun) -> dict[str, Any]:
    cs = run_cases(db, run)
    counts: dict[str, int] = {}
    for c in cs:
        counts[c.status] = counts.get(c.status, 0) + 1
    critical = sum(len((c.result_summary or {}).get("critical_failures", [])) for c in cs)
    scores: list[int] = [
        int(c.result_summary["score"])
        for c in cs
        if (c.result_summary or {}).get("score") is not None
    ]
    clusters: dict[str, int] = {}
    for c in cs:
        for f in (c.result_summary or {}).get("failed_criteria", []):
            clusters[f] = clusters.get(f, 0) + 1
    return {"total": len(cs), "counts": counts, "critical_failures": critical,
            "runtime_errors": counts.get("error", 0), "mean_score": round(sum(scores) / len(scores)) if scores else None,
            "failure_clusters": dict(sorted(clusters.items(), key=lambda kv: -kv[1])[:10]),
            "score_definition": "mean of per-case rubric scores (kvl-det-1); n/a when no case produced a score"}  # fmt: skip


def _finish_if_done(db: Session, run: TestingSuiteRun) -> None:
    cs = run_cases(db, run)
    if any(c.status in ("queued", "running") for c in cs):
        return
    run.status = "cancelled" if run.cancel_requested else "completed"
    run.ended_at = now()
    run.summary = summarize(db, run)


# ------------------------------------------------------------------ worker


def claim(db: Session) -> tuple[uuid.UUID, uuid.UUID] | None:
    lease = get_settings().testing_case_timeout_s
    row = db.execute(
        text("SELECT tenant_id, case_id FROM kvl_testing_claim_case(:s)"), {"s": lease}
    ).first()
    db.commit()
    return (row[0], row[1]) if row else None


async def _run_script(db: Session, sess: TestingSession, script: list[str], run: TestingSuiteRun,
                      llm_factory: LlmFactory | None) -> None:  # fmt: skip
    engine.start(db, sess)
    db.commit()
    for line in script:
        db.refresh(run, ["cancel_requested"])
        if run.cancel_requested:
            engine.end(db, sess, "cancelled", "stopped")
            return
        if sess.status != "active":
            break
        await engine.caller_turn(db, sess, line, source="script", llm_factory=llm_factory)
        db.commit()
    if sess.status == "active":
        engine.end(db, sess, "script_complete")


def process_case(
    db: Session, tenant_id: uuid.UUID, case_id: uuid.UUID, *, llm_factory: LlmFactory | None = None
) -> str:
    from app.db.session import set_rls_context

    set_rls_context(db, tenant_id=str(tenant_id))
    case = db.get(TestingSuiteRunCase, case_id)
    if case is None:
        return "missing"
    run = db.get(TestingSuiteRun, case.run_id)
    if run is None:
        return "missing"
    if run.cancel_requested:
        case.status, case.ended_at = "cancelled", now()
        _finish_if_done(db, run)
        db.commit()
        return case.status
    if run.status == "queued":
        run.status, run.started_at = "running", now()
    case.started_at = case.started_at or now()
    db.commit()
    version = db.get(TestingScenarioVersion, case.scenario_version_id)
    started = time.monotonic()
    try:
        if version is None:
            raise AppError("Scenario version missing.", code="scenario_not_found")
        snap = engine.build_snapshot(db, tenant_id, agent_id=run.agent_id, version_id=run.agent_version_id, use_draft=False,
                                     llm_model=run.run_config.get("llm_model", "claude-opus-5-5"),
                                     scenario={"id": str(case.scenario_id), "version_id": str(version.id),
                                               "version_number": version.version_number, **version.snapshot},
                                     visible_collections=None)  # fmt: skip
        sess = engine.create_session(db, tenant_id, user_id=run.created_by, name=f"Suite case: {version.snapshot['name']}",
                                     mode="suite", snapshot=snap, scenario_id=case.scenario_id,
                                     scenario_version_id=version.id, suite_run_id=run.id)  # fmt: skip
        case.session_id = sess.id
        db.commit()
        asyncio.run(
            _run_script(
                db, sess, list(version.snapshot["config"].get("script") or []), run, llm_factory
            )
        )
        ev = evaluation.evaluate(db, sess)
        failed_llm = int((sess.metrics or {}).get("llm_failures", 0))
        transient = (
            failed_llm
            and any(
                r.get("id") == "reliability.model" and r.get("outcome") == "fail"
                for r in ev.results
            )
            and _last_llm_code(db, sess) in TRANSIENT
        )
        if transient and case.attempt < int(run.run_config.get("max_attempts", 1)):
            case.status, case.run_after = "queued", now() + timedelta(seconds=15 * case.attempt)
            case.error_summary = f"Attempt {case.attempt}: transient model error ({_last_llm_code(db, sess)}); retrying."
        else:
            case.status = {"passed": "passed", "failed": "failed", "needs_review": "needs_review"}[
                ev.status
            ]
            if sess.status == "stopped":
                case.status = "cancelled"
            case.ended_at = now()
        case.result_summary = {"evaluation_id": str(ev.id), "status": ev.status, "score": ev.score,
                               "critical_failures": ev.critical_failures, "turns": int((sess.metrics or {}).get("caller_turns", 0)),
                               "failed_criteria": [r["id"] for r in ev.results if r["outcome"] == "fail"],
                               "llm_total_ms_p50": (sess.metrics or {}).get("llm_total_ms_p50"),
                               "duration_ms": round((time.monotonic() - started) * 1000)}  # fmt: skip
    except AppError as exc:
        case.status, case.error_summary, case.ended_at = "error", exc.message[:300], now()
    except Exception:
        logger.exception("testing_case_error")
        db.rollback()
        set_rls_context(db, tenant_id=str(tenant_id))
        case = db.get(TestingSuiteRunCase, case_id)
        run = db.get(TestingSuiteRun, case.run_id) if case else None
        if case is None or run is None:
            return "error"
        case.status, case.error_summary, case.ended_at = (
            "error",
            "Unexpected error while running this case.",
            now(),
        )
    _finish_if_done(db, run)
    db.commit()
    return case.status


def _last_llm_code(db: Session, sess: TestingSession) -> str | None:
    from app.db.models_testing import TestingEvent

    e = db.scalar(select(TestingEvent).where(TestingEvent.session_id == sess.id, TestingEvent.tenant_id == sess.tenant_id,
                                             TestingEvent.event_type == "llm.failed").order_by(TestingEvent.seq.desc()).limit(1))  # fmt: skip
    return (e.safe_metadata or {}).get("code") if e else None


def run_once(db_factory: Any, **kwargs: Any) -> str | None:
    db = db_factory()
    try:
        claimed = claim(db)
        if claimed is None:
            return None
        return process_case(db, claimed[0], claimed[1], **kwargs)
    finally:
        db.close()


# ------------------------------------------------------------------ comparison & reports


def compare(ctx: TenantContext, run_a: uuid.UUID, run_b: uuid.UUID) -> dict[str, Any]:
    a, b = get_run(ctx, run_a), get_run(ctx, run_b)
    fa, fb = a.run_config.get("fingerprint", {}), b.run_config.get("fingerprint", {})
    warnings = []
    labels = {
        "llm_model": "model",
        "voice": "voice profile version",
        "kb": "knowledge collections",
        "language": "language",
    }
    for k, label in labels.items():
        if fa.get(k) != fb.get(k):
            warnings.append(
                f"The {label} differs between the runs; results are not directly comparable."
            )
    if a.suite_id != b.suite_id:
        warnings.append("Different suites: only shared scenarios are compared.")
    ca = {c.scenario_id: c for c in run_cases(ctx.db, a)}
    cb = {c.scenario_id: c for c in run_cases(ctx.db, b)}
    rows = []
    rank = {"passed": 3, "needs_review": 2, "failed": 1, "error": 0}
    for sid in [s for s in ca if s in cb]:
        x, y = ca[sid], cb[sid]
        if x.scenario_version_id != y.scenario_version_id:
            warnings.append("A scenario changed between the runs (different scenario versions).")
        rx, ry = rank.get(x.status), rank.get(y.status)
        change = (
            "unchanged"
            if x.status == y.status
            else ("n/a" if rx is None or ry is None else ("improved" if ry > rx else "regressed"))
        )
        sc = ctx.db.get(TestingScenario, sid)
        rows.append({"scenario_id": str(sid), "scenario": sc.name if sc else "?", "baseline": x.status, "candidate": y.status,
                     "baseline_score": (x.result_summary or {}).get("score"), "candidate_score": (y.result_summary or {}).get("score"),
                     "baseline_critical": len((x.result_summary or {}).get("critical_failures", [])),
                     "candidate_critical": len((y.result_summary or {}).get("critical_failures", [])), "change": change})  # fmt: skip
    n = len(rows)
    return {"baseline": {"id": str(a.id), "agent_version": a.run_config.get("agent_version_number"), "summary": a.summary},
            "candidate": {"id": str(b.id), "agent_version": b.run_config.get("agent_version_number"), "summary": b.summary},
            "rows": rows, "warnings": sorted(set(warnings)),
            "sample_note": f"{n} shared scenario(s). Small differences across few runs are not statistically meaningful."}  # fmt: skip


def run_csv(ctx: TenantContext, run: TestingSuiteRun) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# SIMULATION / TEST RESULTS - not real customer calls"])
    w.writerow(
        [
            "scenario",
            "scenario_version",
            "status",
            "score",
            "critical_failures",
            "turns",
            "attempt",
            "error",
        ]
    )
    for c in run_cases(ctx.db, run):
        v = ctx.db.get(TestingScenarioVersion, c.scenario_version_id)
        rs = c.result_summary or {}
        w.writerow([v.snapshot["name"] if v else "?", v.version_number if v else "", c.status, rs.get("score", ""),
                    ";".join(rs.get("critical_failures", [])), rs.get("turns", ""), c.attempt, c.error_summary or ""])  # fmt: skip
    return buf.getvalue()
