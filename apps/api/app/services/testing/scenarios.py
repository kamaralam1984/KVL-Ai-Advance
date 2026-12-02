# ruff: noqa: E501
"""Scenario library (Phase 12.3), ADR-1201: CRUD, validation and immutable versions.

Every save creates a new immutable version (trigger-protected); sessions and suite runs
pin the version they used, so editing a scenario never changes past results.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any, Final

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_testing import TestingScenario, TestingScenarioVersion
from app.services.agents.compile import Report
from app.services.tenant_audit import record_tenant_event
from app.services.testing.schema import ScenarioConfig

MAX_SCENARIOS: Final = 500
_PHONE: Final = re.compile(r"(?:\+?\d[\s-]?){8,}\d")
_EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def now() -> datetime:
    return datetime.now(UTC)


def parse(raw: dict[str, Any]) -> ScenarioConfig:
    try:
        return ScenarioConfig.model_validate(raw or {})
    except ValidationError as exc:
        err = exc.errors()[0]
        raise AppError(
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}", code="invalid_scenario"
        ) from None


def validate(c: ScenarioConfig) -> Report:
    r = Report()
    texts = [c.persona.description, c.caller_objective, c.agent_objective, c.fixture.caller_first_name, *c.script,
             *(e.value for e in c.expectations)]  # fmt: skip
    if any(_PHONE.search(t) or _EMAIL.search(t) for t in texts):
        r.add("fixture.pii", "fixture", "blocked",
              "Scenario text contains a phone number or e-mail address. Use synthetic placeholders only.")  # fmt: skip
    if not c.script:
        r.add(
            "script.empty",
            "script",
            "warning",
            "No scripted caller turns: the scenario can only be run manually.",
        )
    if len(c.script) > c.max_turns:
        r.add(
            "script.turns",
            "script",
            "blocked",
            f"The script has {len(c.script)} turns but max turns is {c.max_turns}.",
        )
    for i, e in enumerate(c.expectations):
        if e.type in ("must_mention", "must_not_mention") and not e.value.strip():
            r.add(
                f"expect.value.{i}",
                "expectations",
                "blocked",
                f"Expectation {i + 1} ({e.type}) needs a phrase.",
            )
    if not c.expectations:
        r.add(
            "expect.none",
            "expectations",
            "info",
            "No expectations: only the platform checks will be evaluated.",
        )
    if c.caller_language == "multi":
        r.add(
            "language",
            "language",
            "info",
            "Hinglish/Hindi agent quality is unverified until live calls run.",
        )
    return r


def _audit(ctx: TenantContext, event: str, s: TestingScenario, **details: Any) -> None:
    record_tenant_event(ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id,
                        resource_type="testing_scenario", resource_id=s.id, details=details)  # fmt: skip


def get(ctx: TenantContext, scenario_id: uuid.UUID) -> TestingScenario:
    s: TestingScenario | None = ctx.db.scalar(
        select(TestingScenario).where(
            TestingScenario.id == scenario_id, TestingScenario.tenant_id == ctx.tenant_id
        )
    )
    if s is None:
        raise NotFoundError("Scenario not found.", code="scenario_not_found")
    return s


def listing(
    ctx: TenantContext, status: str | None, category: str | None, q: str | None
) -> list[TestingScenario]:
    stmt = select(TestingScenario).where(TestingScenario.tenant_id == ctx.tenant_id)
    stmt = (
        stmt.where(TestingScenario.status == status)
        if status
        else stmt.where(TestingScenario.status != "archived")
    )
    if category:
        stmt = stmt.where(TestingScenario.category == category)
    if q:
        stmt = stmt.where(TestingScenario.name.ilike(f"%{q.strip()[:80]}%"))
    return list(
        ctx.db.scalars(stmt.order_by(TestingScenario.updated_at.desc()).limit(MAX_SCENARIOS))
    )


def _snapshot(s: TestingScenario) -> dict[str, Any]:
    return {"name": s.name, "description": s.description, "category": s.category, "tags": list(s.tags),
            "severity": s.severity, "config": s.config}  # fmt: skip


def _new_version(ctx: TenantContext, s: TestingScenario) -> TestingScenarioVersion:
    v = TestingScenarioVersion(tenant_id=ctx.tenant_id, scenario_id=s.id, version_number=s.version_number,
                               snapshot=_snapshot(s), created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(v)
    ctx.db.flush()
    s.current_version_id = v.id
    return v


def _clean(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 120:
        raise AppError("Name must be 2 to 120 characters.", code="invalid_scenario")
    return name


def create(ctx: TenantContext, *, name: str, description: str | None, category: str, tags: list[str],
           severity: str, config: dict[str, Any]) -> TestingScenario:  # fmt: skip
    ctx.require("testing.scenarios.manage")
    cfg = parse(config)
    count = len(listing(ctx, None, None, None))
    if count >= MAX_SCENARIOS:
        raise AppError(
            f"A workspace can have at most {MAX_SCENARIOS} scenarios.", code="scenario_limit"
        )
    s = TestingScenario(
        tenant_id=ctx.tenant_id, name=_clean(name), description=(description or "").strip()[:500] or None,
        category=category, tags=sorted({t.strip().lower()[:30] for t in tags if t.strip()})[:10], severity=severity,
        status="draft", config=cfg.model_dump(), version_number=1, created_by=ctx.user_id, updated_by=ctx.user_id,
    )  # fmt: skip
    ctx.db.add(s)
    ctx.db.flush()
    _new_version(ctx, s)
    _audit(ctx, "testing.scenario_created", s, category=category)
    ctx.db.commit()
    return s


def update(ctx: TenantContext, scenario_id: uuid.UUID, *, version: int, name: str | None, description: str | None,
           category: str | None, tags: list[str] | None, severity: str | None, config: dict[str, Any] | None) -> TestingScenario:  # fmt: skip
    ctx.require("testing.scenarios.manage")
    s = get(ctx, scenario_id)
    if s.status == "archived":
        raise AppError("Archived scenarios are read-only.", code="scenario_archived")
    if version != s.version_number:
        exc = AppError("Someone else saved this scenario. Reload to see their changes.", code="scenario_version_conflict",
                       details={"current_version": s.version_number})  # fmt: skip
        exc.status_code = 409
        raise exc
    if name is not None:
        s.name = _clean(name)
    if description is not None:
        s.description = description.strip()[:500] or None
    if category is not None:
        s.category = category
    if tags is not None:
        s.tags = sorted({t.strip().lower()[:30] for t in tags if t.strip()})[:10]
    if severity is not None:
        s.severity = severity
    if config is not None:
        s.config = parse(config).model_dump()
    s.version_number += 1
    s.updated_by = ctx.user_id
    _new_version(ctx, s)
    _audit(ctx, "testing.scenario_updated", s, version=s.version_number)
    ctx.db.commit()
    return s


def set_status(ctx: TenantContext, scenario_id: uuid.UUID, status: str) -> TestingScenario:
    ctx.require("testing.scenarios.manage")
    s = get(ctx, scenario_id)
    if status == "active":
        report = validate(ScenarioConfig.model_validate(s.config))
        if report.status == "blocked":
            raise AppError(
                "Fix the blocked checks before activating this scenario.", code="scenario_invalid"
            )
        s.status = "active"
    elif status == "archived":
        s.status, s.archived_at = "archived", now()
        _audit(ctx, "testing.scenario_archived", s)
    elif status == "draft":
        s.status, s.archived_at = "draft", None
    ctx.db.commit()
    return s


def duplicate(ctx: TenantContext, scenario_id: uuid.UUID, name: str) -> TestingScenario:
    s = get(ctx, scenario_id)
    return create(ctx, name=name, description=s.description, category=s.category, tags=list(s.tags),
                  severity=s.severity, config=dict(s.config))  # fmt: skip


def versions(ctx: TenantContext, scenario_id: uuid.UUID) -> list[TestingScenarioVersion]:
    get(ctx, scenario_id)
    return list(ctx.db.scalars(
        select(TestingScenarioVersion)
        .where(TestingScenarioVersion.tenant_id == ctx.tenant_id, TestingScenarioVersion.scenario_id == scenario_id)
        .order_by(TestingScenarioVersion.version_number.desc())
    ))  # fmt: skip


def current_version(ctx: TenantContext, s: TestingScenario) -> TestingScenarioVersion:
    v = ctx.db.get(TestingScenarioVersion, s.current_version_id) if s.current_version_id else None
    if v is None or v.tenant_id != ctx.tenant_id:
        raise NotFoundError("Scenario version not found.", code="scenario_not_found")
    return v
