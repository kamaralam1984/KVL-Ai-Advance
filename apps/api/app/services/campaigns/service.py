# ruff: noqa: E501, RUF001
"""Campaign lifecycle, readiness, approvals and templates (Phase 13.1-13.8), ADR-1301.

State changes happen only through `transition()` (never a generic PATCH). Validation
freezes the configuration + agent binding + audience snapshot into an immutable version.
Approval applies to that exact version; any material change afterwards invalidates it
(recorded) and sends the campaign back to draft. `active`/`completed` are reserved for the
Phase 14 execution engine: nothing in Phase 13 starts calls.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_agents import AiAgent, AiAgentVersion
from app.db.models_campaigns import (
    Campaign,
    CampaignActivity,
    CampaignApproval,
    CampaignAudienceSnapshot,
    CampaignSettings,
    CampaignTemplate,
    CampaignVersion,
)
from app.db.models_execution import ExecutionRun
from app.db.models_kb import KbCollection
from app.db.models_testing import TestingEvaluation, TestingSession, TestingSuiteRun
from app.services.agents import compile as comp
from app.services.agents.compile import Report
from app.services.campaigns import audience as aud
from app.services.campaigns.schema import (
    DAYS,
    FIXED_SAFETY,
    NEVER_RETRY,
    PLATFORM_EARLIEST,
    PLATFORM_LATEST,
    CampaignConfig,
    Policy,
    parse,
)
from app.services.tenant_audit import record_tenant_event

AI_TYPES: Final = ("ai_outbound", "hybrid", "follow_up", "survey", "reminder")
EDITABLE: Final = (
    "draft",
    "needs_changes",
    "ready",
    "pending_approval",
    "approved",
    "scheduled",
    "paused",
)
INVALIDATES: Final = ("pending_approval", "approved", "scheduled", "paused")
TRANSITIONS: Final[dict[str, dict[str, str]]] = {
    # action: {from_status: to_status}
    "submit": {"ready": "pending_approval"},
    "approve": {"pending_approval": "approved"},
    "reject": {"pending_approval": "needs_changes"},
    "schedule": {"approved": "scheduled"},
    "pause": {"approved": "paused", "scheduled": "paused", "active": "paused"},
    "resume": {"paused": "approved"},  # → scheduled when a start date is set (see transition)
    "cancel": {
        s: "cancelled"
        for s in (
            "draft",
            "needs_changes",
            "ready",
            "pending_approval",
            "approved",
            "scheduled",
            "paused",
            "active",
        )
    },
    "archive": {
        "completed": "archived",
        "cancelled": "archived",
        "draft": "archived",
        "needs_changes": "archived",
    },
}
ACTION_PERMISSION: Final = {"submit": "campaigns.manage", "approve": "campaigns.approve", "reject": "campaigns.approve",
                            "schedule": "campaigns.operate", "pause": "campaigns.operate", "resume": "campaigns.operate",
                            "cancel": "campaigns.operate", "archive": "campaigns.operate"}  # fmt: skip
EXECUTION_STATUS: Final = {
    "available": True,
    "phase": 14,
    "reason": "Approved campaigns are executed from the execution console (Phase 14 auto dialer). Approval alone places no calls.",
}
LIVE_RUN: Final = (
    "starting",
    "running",
    "pausing",
    "paused",
    "draining",
    "stopping",
    "needs_attention",
)


def now() -> datetime:
    return datetime.now(UTC)


class ConflictError(AppError):
    status_code = 409


# ------------------------------------------------------------------ policy


def policy(ctx: TenantContext) -> tuple[Policy, int]:
    row = ctx.db.get(CampaignSettings, ctx.tenant_id)
    return (Policy.model_validate(row.policy or {}), row.policy_version) if row else (Policy(), 1)


def save_policy(ctx: TenantContext, raw: dict[str, Any]) -> tuple[Policy, int]:
    ctx.require("campaigns.settings")
    try:
        p = Policy.model_validate(raw)
    except ValidationError as exc:
        raise AppError(exc.errors()[0]["msg"], code="invalid_campaign_policy") from None
    if not PLATFORM_EARLIEST <= p.earliest < p.latest <= PLATFORM_LATEST:
        raise AppError(
            f"Contact hours must be within {PLATFORM_EARLIEST}–{PLATFORM_LATEST} (platform limit).",
            code="invalid_campaign_policy",
        )
    row = ctx.db.get(CampaignSettings, ctx.tenant_id)
    before = row.policy if row else {}
    if row is None:
        row = CampaignSettings(
            tenant_id=ctx.tenant_id, policy=p.model_dump(), policy_version=1, updated_by=ctx.user_id
        )
        ctx.db.add(row)
    else:
        row.policy, row.policy_version, row.updated_by = (
            p.model_dump(),
            row.policy_version + 1,
            ctx.user_id,
        )
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.settings_updated", actor_user_id=ctx.user_id, resource_type="campaign_settings",
                        details={"before": before, "after": p.model_dump()})  # fmt: skip
    ctx.db.commit()
    return p, row.policy_version


# ------------------------------------------------------------------ basics


def _activity(
    ctx: TenantContext,
    c: Campaign,
    action: str,
    *,
    frm: str | None = None,
    to: str | None = None,
    **meta: Any,
) -> None:
    ctx.db.add(CampaignActivity(tenant_id=ctx.tenant_id, campaign_id=c.id, actor_id=ctx.user_id, action=action,
                                from_status=frm, to_status=to, safe_metadata=meta))  # fmt: skip


def get(ctx: TenantContext, campaign_id: uuid.UUID) -> Campaign:
    c: Campaign | None = ctx.db.scalar(
        select(Campaign).where(Campaign.id == campaign_id, Campaign.tenant_id == ctx.tenant_id)
    )
    if c is None:
        raise NotFoundError("Campaign not found.", code="campaign_not_found")
    return c


def _parse(raw: dict[str, Any]) -> CampaignConfig:
    try:
        return parse(raw)
    except ValidationError as exc:
        err = exc.errors()[0]
        raise AppError(
            f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}", code="invalid_campaign_config"
        ) from None


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 3 <= len(name) <= 120:
        raise AppError("Campaign names must be 3 to 120 characters.", code="invalid_campaign")
    return name


def _flush(ctx: TenantContext) -> None:
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError(
            "A campaign with this name already exists.", code="campaign_exists"
        ) from None


def create(ctx: TenantContext, *, name: str, campaign_type: str, description: str | None = None, objective: str = "",
           tags: list[str] | None = None, external_ref: str | None = None, configuration: dict[str, Any] | None = None,
           template_id: uuid.UUID | None = None) -> Campaign:  # fmt: skip
    ctx.require("campaigns.manage")
    cfg = _parse(configuration or {})
    c = Campaign(tenant_id=ctx.tenant_id, name=_clean_name(name), description=(description or "").strip()[:1000] or None,
                 campaign_type=campaign_type, objective=objective.strip()[:500], tags=_tags(tags or []), status="draft",
                 owner_id=ctx.user_id, external_ref=(external_ref or "").strip()[:120] or None, configuration=cfg.model_dump(mode="json"),
                 revision=1, template_id=template_id, created_by=ctx.user_id, updated_by=ctx.user_id)  # fmt: skip
    ctx.db.add(c)
    _flush(ctx)
    _activity(
        ctx,
        c,
        "created",
        to="draft",
        type=campaign_type,
        template=str(template_id) if template_id else None,
    )
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "campaign.created",
        actor_user_id=ctx.user_id,
        resource_type="campaign",
        resource_id=c.id,
    )
    ctx.db.commit()
    return c


def _tags(tags: list[str]) -> list[str]:
    return sorted({t.strip().lower()[:30] for t in tags if t.strip()})[:10]


def live_run_id(ctx: TenantContext, c: Campaign) -> uuid.UUID | None:
    """Phase 14: while an execution run is live, the run owns the campaign's status."""
    return ctx.db.scalar(select(ExecutionRun.id).where(ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.campaign_id == c.id,
                                                       ExecutionRun.status.in_(LIVE_RUN)))  # fmt: skip


def _no_live_run(ctx: TenantContext, c: Campaign, what: str) -> None:
    if live_run_id(ctx, c) is not None:
        raise ConflictError(f"This campaign is being executed. Use the execution console to {what} (cancel or finish the run first to change it).",
                            code="execution_live")  # fmt: skip


def _invalidate(ctx: TenantContext, c: Campaign, reason: str, confirm: bool) -> None:
    """A material change after validation/approval sends the campaign back to draft."""
    _no_live_run(ctx, c, "control it")
    if c.status in INVALIDATES:
        if not confirm:
            raise ConflictError(f"This campaign is {c.status.replace('_', ' ')}. Changing it withdraws the approval and needs re-validation. Confirm to continue.",
                                code="campaign_change_needs_confirmation")  # fmt: skip
        if c.approved_version_id or c.status == "pending_approval":
            ctx.db.add(CampaignApproval(tenant_id=ctx.tenant_id, campaign_id=c.id, version_id=c.approved_version_id or c.current_version_id,
                                        decision="invalidated", actor_id=ctx.user_id, comment=reason))  # fmt: skip
            record_tenant_event(ctx.db, ctx.tenant_id, "campaign.approval_invalidated", actor_user_id=ctx.user_id, resource_type="campaign",
                                resource_id=c.id, details={"reason": reason})  # fmt: skip
        _activity(ctx, c, "approval_invalidated", frm=c.status, to="draft", reason=reason)
        c.status, c.approved_version_id = "draft", None
    elif c.status == "ready":
        _activity(ctx, c, "validation_stale", frm="ready", to="draft", reason=reason)
        c.status = "draft"


def update(
    ctx: TenantContext,
    campaign_id: uuid.UUID,
    *,
    revision: int,
    confirm_invalidate: bool = False,
    **fields: Any,
) -> Campaign:
    ctx.require("campaigns.manage")
    c = get(ctx, campaign_id)
    if c.status not in EDITABLE:
        raise AppError(f"A {c.status} campaign cannot be edited.", code="campaign_not_editable")
    if revision != c.revision:
        raise ConflictError("Someone else saved this campaign. Reload to see their changes.", code="campaign_revision_conflict",
                            details={"current_revision": c.revision})  # fmt: skip
    changed: list[str] = []
    if fields.get("name") is not None:
        c.name = _clean_name(fields["name"])
        changed.append("name")
    if fields.get("description") is not None:
        c.description = fields["description"].strip()[:1000] or None
        changed.append("description")
    if fields.get("objective") is not None:
        c.objective = fields["objective"].strip()[:500]
        changed.append("objective")
    if fields.get("campaign_type") is not None and fields["campaign_type"] != c.campaign_type:
        c.campaign_type = fields["campaign_type"]
        changed.append("campaign_type")
    if fields.get("tags") is not None:
        c.tags = _tags(fields["tags"])
    if fields.get("external_ref") is not None:
        c.external_ref = fields["external_ref"].strip()[:120] or None
    if fields.get("configuration") is not None:
        cfg = _parse(fields["configuration"]).model_dump(mode="json")
        diff = comp.diff(c.configuration, cfg)
        if diff["count"]:
            changed.append("configuration")
            if cfg.get("audience") != c.configuration.get("audience"):
                changed.append("audience_source")
        c.configuration = cfg
    material = [x for x in changed if x != "description"]
    if material:
        _invalidate(ctx, c, f"Changed: {', '.join(material)}", confirm_invalidate)
    c.revision += 1
    c.updated_by = ctx.user_id
    _flush(ctx)
    _activity(ctx, c, "updated", fields=changed, revision=c.revision)
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.updated", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=c.id, details={"fields": changed})  # fmt: skip
    ctx.db.commit()
    return c


def duplicate(ctx: TenantContext, campaign_id: uuid.UUID, name: str) -> Campaign:
    src = get(ctx, campaign_id)
    return create(ctx, name=name, campaign_type=src.campaign_type, description=src.description, objective=src.objective,
                  tags=list(src.tags), configuration=dict(src.configuration))  # fmt: skip


# ------------------------------------------------------------------ audience


def snapshot_audience(ctx: TenantContext, campaign_id: uuid.UUID, *, confirm_invalidate: bool, imported: Any = None,
                      file_info: dict[str, Any] | None = None) -> CampaignAudienceSnapshot:  # fmt: skip
    ctx.require("campaigns.manage")
    c = get(ctx, campaign_id)
    if c.status not in EDITABLE:
        raise AppError(
            f"A {c.status} campaign cannot change its audience.", code="campaign_not_editable"
        )
    cfg = _parse(c.configuration)
    src = cfg.audience
    if imported is not None:
        src = src.model_copy(update={"type": "import", "lead_ids": []})
        cfg.audience = src
        c.configuration = cfg.model_dump(mode="json")
    elif src.type in ("none", "import"):
        raise AppError(
            "Choose CRM filters or leads first (or upload a file).", code="audience_source_missing"
        )
    if c.audience_snapshot_id is not None:
        _invalidate(ctx, c, "Audience refreshed", confirm_invalidate)
    pol, _ = policy(ctx)
    snap = aud.build_snapshot(ctx, c, src, pol, imported=imported, file_info=file_info)
    previous = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    c.audience_snapshot_id = snap.id
    c.revision += 1
    change = None
    if previous is not None:
        change = {
            k: snap.summary.get(k, 0) - previous.summary.get(k, 0)
            for k in ("total", "eligible", "excluded", "review")
        }
    _activity(ctx, c, "audience_snapshot", version=snap.version_number, summary={k: snap.summary[k] for k in ("total", "eligible", "excluded", "review")},
              change=change)  # fmt: skip
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.audience_snapshot", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=c.id, details={"version": snap.version_number, "eligible": snap.summary["eligible"]})  # fmt: skip
    ctx.db.commit()
    return snap


# ------------------------------------------------------------------ readiness (13.3, 13.5, 13.6)


def _hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def readiness(ctx: TenantContext, c: Campaign) -> tuple[Report, dict[str, Any]]:
    r = Report()
    pol, pol_version = policy(ctx)
    try:
        cfg = parse(c.configuration)
    except ValidationError:
        r.add(
            "schema", "configuration", "blocked", "The saved configuration is invalid. Re-save it."
        )
        return r, {}
    binding: dict[str, Any] = {}
    # Basics & goals
    if not c.objective.strip():
        r.add("basics.objective", "basics", "blocked", "Describe the campaign objective.")
    if not cfg.goals.primary.strip():
        r.add("goals.primary", "goals", "blocked", "Set the primary goal.")
    keys = [o.key for o in cfg.goals.outcomes]
    if not keys:
        r.add(
            "goals.outcomes",
            "goals",
            "warning",
            "No outcome categories: results cannot be grouped later.",
        )
    elif len(keys) != len(set(keys)):
        r.add("goals.outcomes_dup", "goals", "blocked", "Two outcomes have the same key.")
    if c.campaign_type == "reminder":
        r.add(
            "type.reminder",
            "basics",
            "info",
            "Reminder campaigns must stay non-sensitive (no health, debt or legal details).",
        )

    # Agent (Phase 10/11/9/8)
    a = cfg.agent
    if c.campaign_type in AI_TYPES or a.agent_id:
        if not a.agent_id or not a.version_id:
            r.add(
                "agent.missing",
                "agent",
                "blocked",
                "Choose an agent and one of its published versions.",
            )
        else:
            agent = ctx.db.scalar(
                select(AiAgent).where(
                    AiAgent.id == uuid.UUID(a.agent_id), AiAgent.tenant_id == ctx.tenant_id
                )
            )
            v = ctx.db.scalar(select(AiAgentVersion).where(AiAgentVersion.id == uuid.UUID(a.version_id), AiAgentVersion.tenant_id == ctx.tenant_id,
                                                           AiAgentVersion.agent_id == uuid.UUID(a.agent_id))) if agent else None  # fmt: skip
            if agent is None or v is None:
                r.add("agent.unknown", "agent", "blocked", "The agent or version no longer exists.")
            else:
                binding = {
                    "agent_id": str(agent.id),
                    "agent_name": agent.name,
                    "version_id": str(v.id),
                    "version_number": v.version_number,
                }
                if agent.status in ("disabled", "archived"):
                    r.add(
                        "agent.status",
                        "agent",
                        "blocked",
                        f"Agent '{agent.name}' is {agent.status}.",
                    )
                if agent.published_version_id != v.id:
                    r.add(
                        "agent.not_live",
                        "agent",
                        "warning",
                        f"v{v.version_number} is not the agent's live version; the campaign stays pinned to it.",
                    )
                acfg = comp.parse(v.configuration)
                if acfg.voice.profile_id:
                    from app.services.voice_studio import runtime as voice_rt

                    try:
                        rv = voice_rt.resolve(ctx.db, ctx.tenant_id, uuid.UUID(acfg.voice.profile_id),
                                              uuid.UUID(acfg.voice.version_id) if acfg.voice.version_id else None)  # fmt: skip
                        binding["voice"] = {
                            "profile": rv.profile_name,
                            "version_number": rv.version_number,
                            "model": rv.config.model,
                            "provider": rv.config.provider,
                        }
                    except AppError as exc:
                        r.add("agent.voice", "agent", "blocked", f"Voice: {exc.message}")
                elif c.campaign_type in AI_TYPES:
                    r.add(
                        "agent.voice_missing",
                        "agent",
                        "blocked",
                        "AI campaigns need a voice profile bound to the agent version (Agent → Voice).",
                    )
                wanted = acfg.knowledge.collection_ids
                if wanted:
                    active = {str(x) for x in ctx.db.scalars(select(KbCollection.id).where(KbCollection.tenant_id == ctx.tenant_id,
                                                                                            KbCollection.status == "active"))}  # fmt: skip
                    missing = [x for x in wanted if x not in active]
                    binding["knowledge"] = {"collections": len(wanted), "unavailable": len(missing)}
                    if missing:
                        r.add(
                            "agent.kb",
                            "agent",
                            "warning",
                            f"{len(missing)} knowledge collection(s) of this version are archived or missing.",
                        )
                fields = {f.key for f in acfg.goals.fields}
                lacking = [k for k in cfg.goals.required_fields if k not in fields]
                if lacking:
                    r.add(
                        "goals.fields",
                        "goals",
                        "warning",
                        f"The agent version does not capture: {', '.join(lacking)}.",
                    )
                from app.services.voice import runtime as vrt

                tts_provider = ((binding.get("voice") or {}).get("provider")) or "elevenlabs"
                if not vrt.engine_status(tts_provider)["ready"]:
                    r.add(
                        "agent.engine",
                        "agent",
                        "warning",
                        "Voice engine provider keys are missing; Phase 14 execution will need them.",
                    )
                _test_evidence(ctx, r, v, pol, binding)
    else:
        r.add("agent.none", "agent", "info", "Human-assisted campaign: no AI agent is required.")

    # Audience
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    if snap is None:
        r.add("audience.none", "audience", "blocked", "Create an audience snapshot.")
    else:
        s = snap.summary
        if s.get("eligible", 0) == 0:
            r.add(
                "audience.empty",
                "audience",
                "blocked",
                "No eligible contacts in the audience snapshot.",
            )
        if s.get("review"):
            r.add(
                "audience.review",
                "audience",
                "warning",
                f"{s['review']} contact(s) need review (time zone could not be determined); they are not eligible.",
            )
        if s.get("consent_unknown"):
            r.add(
                "audience.consent",
                "audience",
                "info",
                f"{s['consent_unknown']} contact(s) excluded because consent is not recorded.",
            )
        if now() - snap.created_at > timedelta(days=7):
            r.add(
                "audience.stale",
                "audience",
                "warning",
                "The audience snapshot is more than 7 days old. Refresh it before approval.",
            )
        if s.get("policy") != pol.model_dump():
            r.add(
                "audience.policy",
                "audience",
                "warning",
                "Campaign policy changed after this snapshot. Refresh the audience.",
            )

    # Schedule
    sch = cfg.schedule
    try:
        ZoneInfo(sch.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        r.add("schedule.tz", "schedule", "blocked", f"Unknown time zone '{sch.timezone}'.")
    if not sch.days:
        r.add("schedule.days", "schedule", "blocked", "Allow at least one weekday.")
    if not sch.windows:
        r.add("schedule.windows", "schedule", "blocked", "Add at least one contact window.")
    for w in sch.windows:
        if _hhmm(w.start) >= _hhmm(w.end):
            r.add(
                "schedule.window_order",
                "schedule",
                "blocked",
                f"Window {w.start}–{w.end} ends before it starts.",
            )
        if _hhmm(w.start) < _hhmm(pol.earliest) or _hhmm(w.end) > _hhmm(pol.latest):
            r.add(
                "schedule.window_bounds",
                "schedule",
                "blocked",
                f"Window {w.start}–{w.end} is outside allowed contact hours {pol.earliest}–{pol.latest}.",
            )
    if sch.start_date is None:
        r.add(
            "schedule.start",
            "schedule",
            "warning",
            "No start date: the campaign can be approved but not scheduled.",
        )
    elif sch.start_date < date.today():
        r.add("schedule.past", "schedule", "warning", "The start date is in the past.")
    if sch.start_date and sch.end_date and sch.end_date < sch.start_date:
        r.add("schedule.end", "schedule", "blocked", "The end date is before the start date.")
    if sch.tz_strategy == "campaign":
        r.add(
            "schedule.strategy",
            "schedule",
            "warning",
            "Windows use the campaign time zone, not each contact's local time.",
        )

    # Attempt policy
    ap = cfg.attempt_policy
    both = set(ap.retryable) & set(ap.non_retryable)
    if both:
        r.add(
            "attempts.conflict",
            "attempts",
            "blocked",
            f"Outcomes cannot be both retryable and non-retryable: {', '.join(sorted(both))}.",
        )
    bad = set(ap.retryable) & set(NEVER_RETRY)
    if bad:
        r.add(
            "attempts.never",
            "attempts",
            "blocked",
            f"These outcomes are never retried: {', '.join(sorted(bad))}.",
        )
    if ap.attempts_per_day > ap.max_attempts:
        r.add(
            "attempts.per_day",
            "attempts",
            "blocked",
            "Attempts per day cannot exceed the maximum attempts.",
        )
    if ap.max_attempts > 3:
        r.add(
            "attempts.many",
            "attempts",
            "warning",
            "More than 3 attempts per contact: check local rules.",
        )

    for i, line in enumerate(FIXED_SAFETY):
        r.add(f"safety.{i}", "safety", "info", line)
    r.add(
        "execution",
        "execution",
        "info",
        "Approval does not place calls. Calls start only from the execution console (Phase 14), after its own checks.",
    )
    return r, {
        "binding": binding,
        "policy": pol.model_dump(),
        "policy_version": pol_version,
        "audience_summary": snap.summary if snap else None,
    }


def _test_evidence(
    ctx: TenantContext, r: Report, v: AiAgentVersion, pol: Policy, binding: dict[str, Any]
) -> None:
    if pol.test_evidence == "off":
        return
    since = now() - timedelta(days=pol.test_evidence_max_age_days)
    evals = list(ctx.db.execute(
        select(TestingEvaluation, TestingSession.created_at).join(TestingSession, TestingSession.id == TestingEvaluation.session_id)
        .where(TestingSession.tenant_id == ctx.tenant_id, TestingSession.agent_version_id == v.id)
        .order_by(TestingEvaluation.created_at.desc()).limit(50)))  # fmt: skip
    runs = list(ctx.db.scalars(select(TestingSuiteRun).where(TestingSuiteRun.tenant_id == ctx.tenant_id, TestingSuiteRun.agent_version_id == v.id,
                                                             TestingSuiteRun.status == "completed").order_by(TestingSuiteRun.ended_at.desc()).limit(5)))  # fmt: skip
    recent = [e for e, at in evals if at >= since]
    crit = [
        e for e in recent if e.critical_failures and (e.override_status or e.status) == "failed"
    ]
    passed = [e for e in recent if (e.override_status or e.status) == "passed"]
    last_run = runs[0] if runs else None
    binding["test_evidence"] = {"evaluations": len(recent), "passed": len(passed), "critical_failures": len(crit),
                                "last_suite_run": {"id": str(last_run.id), "summary": last_run.summary} if last_run else None,
                                "window_days": pol.test_evidence_max_age_days}  # fmt: skip
    sev: Literal["blocked", "warning"] = "blocked" if pol.test_evidence == "block" else "warning"
    if crit:
        r.add(
            "tests.critical",
            "tests",
            sev,
            f"{len(crit)} recent test session(s) of this version have critical failures (Testing Lab).",
        )
    if last_run and (last_run.summary or {}).get("critical_failures"):
        r.add(
            "tests.suite_critical",
            "tests",
            sev,
            "The latest suite run of this version has critical failures.",
        )
    if not passed and not (last_run and not (last_run.summary or {}).get("critical_failures")):
        r.add(
            "tests.missing",
            "tests",
            sev,
            f"No passing Testing Lab evidence for v{v.version_number} in the last {pol.test_evidence_max_age_days} days.",
        )


def _config_hash(c: Campaign) -> str:
    payload = {"name": c.name, "type": c.campaign_type, "objective": c.objective, "configuration": c.configuration,
               "audience_snapshot_id": str(c.audience_snapshot_id) if c.audience_snapshot_id else None}  # fmt: skip
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def validate(ctx: TenantContext, campaign_id: uuid.UUID) -> Campaign:
    ctx.require("campaigns.manage")
    c = get(ctx, campaign_id)
    if c.status not in ("draft", "needs_changes", "ready"):
        raise AppError(
            f"A {c.status} campaign cannot be re-validated; change it first.",
            code="campaign_invalid_transition",
        )
    frm = c.status
    c.status = "validating"
    report, extra = readiness(ctx, c)
    result = {**report.as_dict(), "at": now().isoformat(), "revision": c.revision, **extra}
    c.last_validation = result
    if report.status == "blocked":
        c.status = "needs_changes"
        _activity(ctx, c, "validated", frm=frm, to=c.status, status=report.status)
    else:
        last = ctx.db.scalar(select(func.max(CampaignVersion.version_number)).where(CampaignVersion.tenant_id == ctx.tenant_id,
                                                                                    CampaignVersion.campaign_id == c.id))  # fmt: skip
        cfg = parse(c.configuration)
        v = CampaignVersion(
            tenant_id=ctx.tenant_id, campaign_id=c.id, version_number=(last or 0) + 1,
            snapshot={"name": c.name, "campaign_type": c.campaign_type, "objective": c.objective, "tags": list(c.tags),
                      "configuration": c.configuration, "binding": extra.get("binding"), "policy": extra.get("policy"),
                      "policy_version": extra.get("policy_version"), "audience_summary": extra.get("audience_summary")},
            agent_version_id=uuid.UUID(cfg.agent.version_id) if cfg.agent.version_id else None,
            audience_snapshot_id=c.audience_snapshot_id, validation=result, config_hash=_config_hash(c), created_by=ctx.user_id,
        )  # fmt: skip
        ctx.db.add(v)
        ctx.db.flush()
        c.current_version_id, c.status = v.id, "ready"
        _activity(
            ctx, c, "validated", frm=frm, to="ready", status=report.status, version=v.version_number
        )
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.transition", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=c.id, details={"action": "validate", "from": frm, "to": c.status})  # fmt: skip
    ctx.db.commit()
    return c


# ------------------------------------------------------------------ lifecycle (13.7)


def _approval_required(ctx: TenantContext, c: Campaign) -> bool:
    pol, _ = policy(ctx)
    if not pol.require_approval:
        return False
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    eligible = (snap.summary or {}).get("eligible", 0) if snap else 0
    return pol.approval_min_audience == 0 or eligible >= pol.approval_min_audience


def _emit_status(db: Session, c: Campaign, frm: str, to: str, actor: uuid.UUID | None) -> None:
    from app.services.workflows.events import emit

    ev = {
        "active": "campaign.started",
        "paused": "campaign.paused",
        "completed": "campaign.completed",
    }.get(to)
    if ev:
        emit(
            db,
            c.tenant_id,
            ev,
            record_id=c.id,
            payload={"campaign_id": str(c.id), "from_status": frm, "to_status": to},
            actor=actor,
        )


def transition(
    ctx: TenantContext,
    campaign_id: uuid.UUID,
    action: str,
    *,
    comment: str | None = None,
    acknowledge_warnings: bool = False,
) -> Campaign:
    if action not in TRANSITIONS:
        raise AppError("Unknown action.", code="campaign_invalid_transition")
    ctx.require(ACTION_PERMISSION[action])
    c = get(ctx, campaign_id)
    if action in ("pause", "resume", "cancel"):
        _no_live_run(ctx, c, f"{action} it")
    frm = c.status
    if frm not in TRANSITIONS[action]:
        raise ConflictError(
            f"Cannot {action} a campaign that is {frm.replace('_', ' ')}.",
            code="campaign_invalid_transition",
        )
    to = TRANSITIONS[action][frm]
    v = ctx.db.get(CampaignVersion, c.current_version_id) if c.current_version_id else None
    if action == "submit":
        if v is None or v.config_hash != _config_hash(c):
            raise ConflictError(
                "Validate the current configuration first.", code="campaign_not_validated"
            )
        if v.validation.get("status") == "warnings" and not acknowledge_warnings:
            raise AppError(
                "Review and acknowledge the validation warnings first.",
                code="campaign_warnings_unacknowledged",
            )
        ctx.db.add(CampaignApproval(tenant_id=ctx.tenant_id, campaign_id=c.id, version_id=v.id, decision="submitted",
                                    actor_id=ctx.user_id, comment=comment))  # fmt: skip
        if not _approval_required(ctx, c):
            to = "approved"
            c.approved_version_id = v.id
            ctx.db.add(CampaignApproval(tenant_id=ctx.tenant_id, campaign_id=c.id, version_id=v.id, decision="auto_approved", actor_id=ctx.user_id,
                                        comment="Approval not required by workspace policy.", details={"policy": policy(ctx)[0].model_dump()}))  # fmt: skip
    elif action in ("approve", "reject"):
        if v is None or v.config_hash != _config_hash(c):
            raise ConflictError(
                "The campaign changed after it was submitted. It must be re-validated.",
                code="campaign_not_validated",
            )
        pol, pol_version = policy(ctx)
        submitted = ctx.db.scalar(select(CampaignApproval).where(CampaignApproval.campaign_id == c.id, CampaignApproval.tenant_id == ctx.tenant_id,
                                                                 CampaignApproval.decision == "submitted").order_by(CampaignApproval.created_at.desc()).limit(1))  # fmt: skip
        if (
            action == "approve"
            and not pol.allow_self_approval
            and submitted is not None
            and submitted.actor_id == ctx.user_id
        ):
            raise AppError(
                "You submitted this campaign; another approver must review it.",
                code="campaign_self_approval",
            )
        if action == "reject" and not (comment or "").strip():
            raise AppError("Say what needs to change.", code="campaign_reject_reason")
        if (
            action == "approve"
            and pol.test_evidence == "block"
            and v.validation.get("status") == "blocked"
        ):
            raise AppError("Validation is blocked.", code="campaign_not_validated")
        ctx.db.add(CampaignApproval(tenant_id=ctx.tenant_id, campaign_id=c.id, version_id=v.id, decision="approved" if action == "approve" else "rejected",
                                    actor_id=ctx.user_id, comment=(comment or "").strip()[:1000] or None,
                                    details={"version_number": v.version_number, "config_hash": v.config_hash, "audience_snapshot_id": str(v.audience_snapshot_id),
                                             "agent_version_id": str(v.agent_version_id) if v.agent_version_id else None, "policy_version": pol_version}))  # fmt: skip
        if action == "approve":
            c.approved_version_id = v.id
        record_tenant_event(ctx.db, ctx.tenant_id, "campaign.approved" if action == "approve" else "campaign.rejected", actor_user_id=ctx.user_id,
                            resource_type="campaign", resource_id=c.id, details={"version": v.version_number})  # fmt: skip
    elif action == "schedule":
        sch = parse(c.configuration).schedule
        if sch.start_date is None:
            raise AppError("Set a start date before scheduling.", code="campaign_schedule_missing")
        if sch.end_date and sch.end_date < date.today():
            raise AppError("The schedule has already ended.", code="campaign_schedule_past")
    elif action == "resume":
        to = "scheduled" if parse(c.configuration).schedule.start_date else "approved"
    c.status = to
    _emit_status(ctx.db, c, frm, to, ctx.user_id)
    if to == "archived":
        c.archived_at = now()
    _activity(ctx, c, action, frm=frm, to=to, comment=(comment or "")[:300] or None)
    record_tenant_event(ctx.db, ctx.tenant_id, "campaign.transition", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=c.id, details={"action": action, "from": frm, "to": to})  # fmt: skip
    ctx.db.commit()
    return c


def schedule_preview(ctx: TenantContext, c: Campaign) -> dict[str, Any]:
    cfg = parse(c.configuration)
    sch = cfg.schedule
    try:
        ctz = ZoneInfo(sch.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise AppError(
            f"Unknown time zone '{sch.timezone}'.", code="invalid_campaign_config"
        ) from None
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, c.audience_snapshot_id)
        if c.audience_snapshot_id
        else None
    )
    by_tz: dict[str, int] = dict((snap.summary or {}).get("by_timezone", {})) if snap else {}
    start = sch.start_date or date.today()
    end = sch.end_date or start + timedelta(days=13)
    days = []
    d = start
    while d <= min(end, start + timedelta(days=13)):
        allowed = DAYS[d.weekday()] in sch.days and d not in sch.blackout_dates
        days.append({"date": d.isoformat(), "weekday": DAYS[d.weekday()], "allowed": allowed,
                     "reason": None if allowed else ("blackout" if d in sch.blackout_dates else "day not allowed")})  # fmt: skip
        d += timedelta(days=1)
    buckets = []
    for tz, count in sorted(by_tz.items(), key=lambda kv: -kv[1]):
        zone = ZoneInfo(tz) if sch.tz_strategy == "contact_local" else ctz
        windows = []
        for w in sch.windows:
            h1, m1 = map(int, w.start.split(":"))
            h2, m2 = map(int, w.end.split(":"))
            a = datetime(start.year, start.month, start.day, h1, m1, tzinfo=zone).astimezone(ctz)
            b = datetime(start.year, start.month, start.day, h2, m2, tzinfo=zone).astimezone(ctz)
            windows.append(
                {
                    "local": f"{w.start}–{w.end}",
                    "in_campaign_tz": f"{a:%H:%M}–{b:%H:%M}{'' if a.date() == b.date() == start else ' (crosses day)'}",
                }
            )
        buckets.append({"timezone": tz, "eligible": count, "windows": windows})
    return {"campaign_timezone": sch.timezone, "strategy": sch.tz_strategy, "calendar": days, "buckets": buckets,
            "review": (snap.summary or {}).get("review", 0) if snap else 0,
            "note": "Configuration preview only: no call volumes or completion dates are estimated before Phase 14."}  # fmt: skip


def execution_contract(ctx: TenantContext, c: Campaign) -> dict[str, Any]:
    """The stable hand-off Phase 14 will read (only for approved configurations)."""
    if c.approved_version_id is None or c.status not in (
        "approved",
        "scheduled",
        "paused",
        "active",
    ):
        raise AppError(
            "Only approved campaigns have an execution contract.", code="campaign_not_approved"
        )
    v = ctx.db.get(CampaignVersion, c.approved_version_id)
    if v is None:
        raise NotFoundError("Approved version missing.", code="campaign_not_found")
    cfg = v.snapshot["configuration"]
    return {"campaign_id": str(c.id), "state": c.status, "approved_version_id": str(v.id), "version_number": v.version_number,
            "config_hash": v.config_hash, "agent_version_id": str(v.agent_version_id) if v.agent_version_id else None,
            "audience_snapshot_id": str(v.audience_snapshot_id) if v.audience_snapshot_id else None,
            "eligible_only": True, "schedule": cfg["schedule"], "attempt_policy": cfg["attempt_policy"], "rules": cfg["rules"],
            "outcomes": cfg["goals"]["outcomes"], "safety": list(FIXED_SAFETY), "execution": EXECUTION_STATUS}  # fmt: skip


# ------------------------------------------------------------------ templates (13.8)


def template_config(configuration: dict[str, Any]) -> dict[str, Any]:
    """Templates never carry contact data: explicit lead lists are dropped; filters stay."""
    cfg = _parse(configuration)
    cfg.audience = cfg.audience.model_copy(
        update={
            "lead_ids": [],
            "type": "crm_filter" if cfg.audience.type == "crm_filter" else "none",
        }
    )
    return cfg.model_dump(mode="json")


def template_from(ctx: TenantContext, *, name: str, description: str | None, campaign_type: str, configuration: dict[str, Any],
                  tags: list[str]) -> CampaignTemplate:  # fmt: skip
    ctx.require("campaigns.manage")
    cfg = _parse(configuration)
    # Templates never carry contact data: drop explicit lead lists; keep filters only.
    cfg.audience = cfg.audience.model_copy(
        update={
            "lead_ids": [],
            "type": "crm_filter" if cfg.audience.type == "crm_filter" else "none",
        }
    )
    t = CampaignTemplate(tenant_id=ctx.tenant_id, name=_clean_name(name), description=(description or "").strip()[:1000] or None,
                         campaign_type=campaign_type, configuration=template_config(configuration), tags=_tags(tags), created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(t)
    ctx.db.flush()
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "campaign.template_saved",
        actor_user_id=ctx.user_id,
        resource_type="campaign_template",
        resource_id=t.id,
    )
    ctx.db.commit()
    return t


def get_template(ctx: TenantContext, template_id: uuid.UUID) -> CampaignTemplate:
    t: CampaignTemplate | None = ctx.db.scalar(
        select(CampaignTemplate).where(
            CampaignTemplate.id == template_id, CampaignTemplate.tenant_id == ctx.tenant_id
        )
    )
    if t is None:
        raise NotFoundError("Template not found.", code="campaign_template_not_found")
    return t


def apply_template(ctx: TenantContext, template_id: uuid.UUID, name: str) -> Campaign:
    t = get_template(ctx, template_id)
    if t.status != "active":
        raise AppError("Archived templates cannot be applied.", code="campaign_template_archived")
    return create(ctx, name=name, campaign_type=t.campaign_type, description=t.description, tags=list(t.tags),
                  configuration=dict(t.configuration), template_id=t.id)  # fmt: skip
