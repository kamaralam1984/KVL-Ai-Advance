# ruff: noqa: E501
"""Phase 14 execution service (14.1 / 14.7 / 14.8), ADR-1401: dry-run preview, start
authorization, live controls and the operational read model.

Reads campaigns ONLY through the approved, immutable Phase 13 version + its audience
snapshot. A preview never contacts a provider. Start is idempotent, audited and refused
unless every blocking check passes; the run, its execution snapshot and its queue are
created in one transaction. Controls are audited control requests; the worker applies
the slow parts (draining active calls), the request applies the urgent parts (hang-ups
for cancel / emergency stop).
"""

from __future__ import annotations

import uuid
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_agents import AiAgent, AiAgentVersion
from app.db.models_campaigns import (
    Campaign,
    CampaignAudienceRecord,
    CampaignAudienceSnapshot,
    CampaignVersion,
)
from app.db.models_crm import Lead
from app.db.models_execution import (
    CallAttempt,
    ExecutionControlRequest,
    ExecutionEvent,
    ExecutionJob,
    ExecutionRun,
)
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.services.agents import service as agent_svc
from app.services.campaigns import service as camp
from app.services.campaigns.schema import Policy, parse
from app.services.crm.normalize import mask_phone
from app.services.execution import engine
from app.services.execution import limits as lim
from app.services.execution import policy as pol
from app.services.telephony import circuit
from app.services.telephony import service as tel
from app.services.tenant_audit import record_tenant_event
from app.services.voice import runtime as rt

AI_TYPES: Final = ("ai_outbound", "hybrid", "follow_up", "survey", "reminder")
STARTABLE: Final = ("approved", "scheduled")
MODES: Final = {
    "sequential": "Controlled sequential — one call at a time.",
    "parallel": "Limited parallel — a bounded number of calls at once (within workspace and provider limits).",
    "sandbox": "Test sandbox — sandbox provider credentials, approved test destinations only.",
}
REQUIRED_CAPS: Final = ("outbound_calls", "media_streams", "status_callbacks", "hangup")
MAX_DURATION_HOURS: Final = 72


class ConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


# ------------------------------------------------------------------ lookups


def get_run(
    ctx: TenantContext, campaign_id: uuid.UUID, run_id: uuid.UUID | None = None
) -> ExecutionRun:
    stmt = select(ExecutionRun).where(
        ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.campaign_id == campaign_id
    )
    stmt = (
        stmt.where(ExecutionRun.id == run_id)
        if run_id
        else stmt.order_by(ExecutionRun.created_at.desc()).limit(1)
    )
    run = ctx.db.scalar(stmt)
    if run is None:
        raise NotFoundError("This campaign has not been executed yet.", code="execution_not_found")
    return run


def latest_run(ctx: TenantContext, campaign_id: uuid.UUID) -> ExecutionRun | None:
    return ctx.db.scalar(select(ExecutionRun).where(ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.campaign_id == campaign_id)
                         .order_by(ExecutionRun.created_at.desc()).limit(1))  # fmt: skip


def live_run(ctx: TenantContext, campaign_id: uuid.UUID) -> ExecutionRun | None:
    return ctx.db.scalar(select(ExecutionRun).where(ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.campaign_id == campaign_id,
                                                    ExecutionRun.status.in_(pol.RUN_LIVE)))  # fmt: skip


def _control(
    ctx: TenantContext,
    run: ExecutionRun | None,
    action: str,
    reason: str | None,
    status: str = "completed",
    **details: Any,
) -> None:
    ctx.db.add(ExecutionControlRequest(tenant_id=ctx.tenant_id, run_id=run.id if run else None, action=action, requested_by=ctx.user_id,
                                       reason=(reason or "")[:300] or None, status=status, details=details,
                                       completed_at=now() if status != "accepted" else None))  # fmt: skip
    record_tenant_event(ctx.db, ctx.tenant_id, "execution.control" if status == "rejected" or action not in ("start", "workspace_emergency_stop", "workspace_emergency_clear", "emergency_stop") else
                        {"start": "execution.started", "emergency_stop": "execution.emergency_stop", "workspace_emergency_stop": "execution.emergency_stop",
                         "workspace_emergency_clear": "execution.emergency_cleared"}[action],
                        actor_user_id=ctx.user_id, resource_type="campaign", resource_id=run.campaign_id if run else None,
                        details={"action": action, "run_id": str(run.id) if run else None, "reason": (reason or "")[:300] or None, **details})  # fmt: skip


# ------------------------------------------------------------------ routes (providers)


def provider_route(p: TelephonyProvider, mode: str | None = None) -> dict[str, Any]:
    caps = p.capabilities or {}
    missing = [c for c in REQUIRED_CAPS if not caps.get(c)]
    problems = []
    if p.deleted_at is not None:
        problems.append("Removed.")
    if not p.enabled or p.status not in ("connected", "degraded"):
        problems.append("Not active (test and activate it on the Telephony page).")
    if missing:
        problems.append(
            f"Missing capabilities: {', '.join(missing)} (re-test the provider to refresh)."
        )
    if mode == "sandbox" and p.environment != "sandbox":
        problems.append("Sandbox mode needs a provider configured with sandbox (test) credentials.")
    if mode in ("sequential", "parallel") and p.environment != "production":
        problems.append(
            "Live modes need a production provider; use sandbox mode with test credentials."
        )
    return {"id": str(p.id), "name": p.display_name, "provider_key": p.provider_key, "environment": p.environment, "status": p.status,
            "enabled": p.enabled, "circuit": circuit.state(p.id), "capabilities": {c: bool(caps.get(c)) for c in REQUIRED_CAPS},
            "last_test_at": p.last_test_at.isoformat() if p.last_test_at else None,
            "last_event_at": p.last_event_at.isoformat() if p.last_event_at else None,
            "usable": not problems, "problems": problems}  # fmt: skip


def providers(ctx: TenantContext) -> list[dict[str, Any]]:
    out = []
    for p in ctx.db.scalars(select(TelephonyProvider).where(TelephonyProvider.tenant_id == ctx.tenant_id,
                                                           TelephonyProvider.deleted_at.is_(None)).order_by(TelephonyProvider.created_at)):  # fmt: skip
        row = provider_route(p)
        nums = ctx.db.scalars(select(TelephonyNumber).where(TelephonyNumber.tenant_id == ctx.tenant_id, TelephonyNumber.provider_id == p.id,
                                                            TelephonyNumber.status == "active", TelephonyNumber.enabled.is_(True)))  # fmt: skip
        row["numbers"] = [
            {"id": str(n.id), "number": n.number_e164, "label": n.display_label}
            for n in nums
            if n.capabilities.get("outbound")
        ]
        out.append(row)
    return out


# ------------------------------------------------------------------ readiness + preview (14.1 step 1-2)


def _check(checks: list[dict[str, Any]], key: str, status: str, message: str) -> None:
    checks.append({"key": key, "status": status, "message": message})


def _approved(ctx: TenantContext, c: Campaign) -> CampaignVersion | None:
    return ctx.db.get(CampaignVersion, c.approved_version_id) if c.approved_version_id else None


def _deadline(t: datetime, hours: int, cfg: Any) -> datetime:
    d = t + timedelta(hours=hours)
    if cfg.schedule.end_date:
        z = ZoneInfo(cfg.schedule.timezone)
        end = datetime.combine(cfg.schedule.end_date + timedelta(days=1), time(0), z).astimezone(
            UTC
        )
        d = min(d, end)
    return d


def _route_checks(ctx: TenantContext, checks: list[dict[str, Any]], info: dict[str, Any], *, provider_id: uuid.UUID | None,
                  from_number_id: uuid.UUID | None, mode: str | None, tts_provider: str = "elevenlabs") -> None:  # fmt: skip
    """Provider route, runtime keys and stops: evaluated even when the campaign itself is
    not startable, so a dry run lists every blocker at once."""
    # Provider route
    if mode and mode not in MODES:
        _check(checks, "mode", "blocked", "Unknown execution mode.")
    if provider_id is None:
        _check(checks, "provider", "blocked", "Choose a telephony provider route.")
    else:
        p = ctx.db.scalar(select(TelephonyProvider).where(TelephonyProvider.id == provider_id, TelephonyProvider.tenant_id == ctx.tenant_id,
                                                         TelephonyProvider.deleted_at.is_(None)))  # fmt: skip
        if p is None:
            _check(checks, "provider", "blocked", "Provider not found.")
        else:
            route = provider_route(p, mode)
            info["route"] = route
            if route["problems"]:
                for i, prob in enumerate(route["problems"]):
                    _check(checks, f"provider.{i}", "blocked", prob)
            else:
                _check(
                    checks,
                    "provider",
                    "ok",
                    f"{p.display_name} ({p.environment}) is active with outbound AI-call capabilities.",
                )
            if route["circuit"] != "closed":
                _check(
                    checks,
                    "provider.health",
                    "warning" if route["circuit"] == "degraded" else "blocked",
                    f"Provider circuit is {route['circuit']} (recent failures).",
                )
            n = ctx.db.scalar(select(TelephonyNumber).where(TelephonyNumber.id == from_number_id, TelephonyNumber.tenant_id == ctx.tenant_id,
                                                            TelephonyNumber.provider_id == p.id)) if from_number_id else None  # fmt: skip
            if (
                n is None
                or not n.enabled
                or n.status != "active"
                or not n.capabilities.get("outbound")
            ):
                _check(
                    checks,
                    "number",
                    "blocked",
                    "Choose an active caller number with outbound voice from this provider.",
                )
            else:
                _check(checks, "number", "ok", f"Caller ID {n.number_e164}.")
    base = get_settings().public_api_base_url
    if not base.startswith("https://"):
        _check(
            checks,
            "callbacks",
            "warning",
            "PUBLIC_API_BASE_URL is not https: the provider cannot reach status callbacks or the media stream from the internet.",
        )
    # Runtime (STT + LLM, and the TTS of the agent's voice: ElevenLabs or self-hosted)
    status = rt.engine_status(tts_provider)
    _check(
        checks,
        "runtime",
        "ok" if status["ready"] else "blocked",
        "AI voice engine keys are configured."
        if status["ready"]
        else f"AI voice engine: {status['reason']}",
    )
    # Limits + stops
    limits = lim.effective(ctx.db, ctx.tenant_id)
    info["limits"] = limits
    block = lim.platform_block()
    if block:
        _check(checks, "platform.stop", "blocked", block)
    if limits["emergency_stop"]:
        _check(
            checks,
            "workspace.stop",
            "blocked",
            "The workspace emergency stop is active. An admin must clear it first.",
        )
    if mode == "sandbox" and not limits["sandbox_destinations"]:
        _check(
            checks,
            "sandbox.destinations",
            "blocked",
            "Add approved sandbox test destinations in dialing limits first.",
        )
    _check(
        checks,
        "safety",
        "info",
        "Consent, do-not-contact, phone and contact hours are re-checked for every contact right before each call.",
    )


def licence_gate(mode: str | None, tts_provider: str, commercial: bool | None) -> str | None:
    """Self-hosted voices without a commercial licence: blocked on live modes, a warning
    in sandbox (test destinations only). Provider-catalog voices are licensed by the provider."""
    if tts_provider != "kvl_local" or commercial is True:
        return None
    return "blocked" if mode in ("sequential", "parallel") else "warning"


def _voice_of(ctx: TenantContext, v: CampaignVersion | None) -> tuple[str, bool | None]:
    """(TTS provider of the approved agent version's voice, commercial-use allowed?)."""
    if v is None or not v.agent_version_id:
        return "elevenlabs", None
    cfg = parse(v.snapshot["configuration"])
    if not cfg.agent.agent_id:
        return "elevenlabs", None
    try:
        pinned = agent_svc.resolve(
            ctx.db, ctx.tenant_id, uuid.UUID(cfg.agent.agent_id), v.agent_version_id
        )
    except AppError:
        return "elevenlabs", None
    if pinned.voice is None:
        return "elevenlabs", None
    c = pinned.voice.config
    if c.provider != "kvl_local":
        return c.provider, None
    from app.services.voice_studio import catalog as vcat

    e = vcat.entry(ctx.db, c.voice_id, "kvl_local", ctx.tenant_id)
    return "kvl_local", bool(e and e.data.get("commercial") is True)


def readiness(ctx: TenantContext, c: Campaign, *, provider_id: uuid.UUID | None, from_number_id: uuid.UUID | None,
              mode: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    """Every blocking check of spec §5 step 1, evaluated live. No provider is contacted."""
    checks: list[dict[str, Any]] = []
    info: dict[str, Any] = {}
    v = _approved(ctx, c)
    if c.status not in STARTABLE or v is None:
        _check(
            checks,
            "campaign.approved",
            "blocked",
            f"The campaign must be approved (it is {c.status.replace('_', ' ')}).",
        )
    elif v.config_hash != camp._config_hash(c):
        _check(
            checks,
            "campaign.changed",
            "blocked",
            "The campaign changed after approval; re-validate and re-approve it.",
        )
    else:
        _check(checks, "campaign.approved", "ok", f"Approved version v{v.version_number}.")
    if c.campaign_type not in AI_TYPES:
        _check(
            checks,
            "campaign.type",
            "blocked",
            "Human-assisted campaigns are not auto-dialed by the AI engine.",
        )
    if live_run(ctx, c.id) is not None:
        _check(checks, "run.live", "blocked", "This campaign already has a live execution run.")
    voice = _voice_of(ctx, v)
    info["tts_provider"] = voice[0]
    _route_checks(ctx, checks, info, provider_id=provider_id, from_number_id=from_number_id, mode=mode,
                  tts_provider=voice[0])  # fmt: skip
    gate = licence_gate(mode, *voice)
    if gate:
        _check(checks, "voice.licence", gate,
               "The agent's self-hosted voice is evaluation-only (non-commercial dataset licence). "
               "Use sandbox mode to test, or bind your own trained voice for real calls.")  # fmt: skip
    if v is None:
        return checks, info
    cfg = parse(v.snapshot["configuration"])
    wpol = Policy.model_validate(v.snapshot.get("policy") or {})
    info.update(cfg=cfg, wpol=wpol, version=v)
    # Audience snapshot
    snap = (
        ctx.db.get(CampaignAudienceSnapshot, v.audience_snapshot_id)
        if v.audience_snapshot_id
        else None
    )
    if snap is None:
        _check(
            checks, "audience.snapshot", "blocked", "The approved version has no audience snapshot."
        )
    else:
        info["snapshot"] = snap
        elig = int((snap.summary or {}).get("eligible", 0))
        _check(checks, "audience.snapshot", "ok" if elig else "blocked",
               f"Audience snapshot v{snap.version_number}: {elig} eligible of {snap.summary.get('total', 0)}." if elig else "The audience snapshot has no eligible contacts.")  # fmt: skip
    # Agent version (immutable, published agent, voice bound)
    if not v.agent_version_id or not cfg.agent.agent_id:
        _check(checks, "agent.version", "blocked", "No approved agent version is pinned.")
    else:
        try:
            pinned = agent_svc.resolve(
                ctx.db, ctx.tenant_id, uuid.UUID(cfg.agent.agent_id), v.agent_version_id
            )
            info["pinned"] = pinned
            if pinned.voice is None:
                _check(
                    checks,
                    "agent.voice",
                    "blocked",
                    "The agent version has no voice profile bound (Voice tab in the agent builder).",
                )
            else:
                _check(
                    checks,
                    "agent.version",
                    "ok",
                    f"Agent v{pinned.version_number} with voice '{pinned.voice.profile_name}' v{pinned.voice.version_number}.",
                )
            if pinned.dropped_collections:
                _check(
                    checks,
                    "agent.knowledge",
                    "warning",
                    f"{pinned.dropped_collections} knowledge collection(s) are no longer active and will not be used.",
                )
        except AppError as exc:
            _check(checks, "agent.version", "blocked", f"Agent: {exc.message}")
    # Test evidence (applied by the campaign policy at validation/approval time)
    tests = [x for x in (v.validation.get("checks") or []) if x.get("section") == "tests"]
    for x in tests:  # Testing Lab evidence, judged by the workspace policy at approval time
        _check(
            checks,
            f"evidence.{x.get('id')}",
            "warning" if x.get("severity") in ("warning", "blocked") else "info",
            f"{x.get('message')} (recorded when the campaign was approved)",
        )
    if not tests:
        _check(
            checks,
            "evidence",
            "ok",
            "Testing Lab evidence met the workspace policy at approval time.",
        )
    # Schedule + contact windows
    windows = pol.effective_windows(cfg.schedule, wpol)
    if not windows:
        _check(
            checks,
            "schedule.windows",
            "blocked",
            "No contact window remains after workspace/platform hours.",
        )
    elif (
        cfg.schedule.end_date
        and cfg.schedule.end_date < datetime.now(ZoneInfo(cfg.schedule.timezone)).date()
    ):
        _check(checks, "schedule.ended", "blocked", "The campaign schedule has ended.")
    else:
        w = pol.window_state(
            now(), cfg.schedule.model_copy(update={"tz_strategy": "campaign"}), wpol, None
        )
        msg = (
            "A contact window is open now (campaign time zone)."
            if w.open
            else (
                f"Next contact window opens {w.next_open.astimezone(ZoneInfo(cfg.schedule.timezone)):%a %d %b %H:%M} ({cfg.schedule.timezone})."
                if w.next_open
                else "No contact window in the next 3 weeks."
            )
        )
        _check(
            checks,
            "schedule.windows",
            "ok" if (w.open or w.next_open) else "warning",
            msg + " Each contact is checked in their own local time.",
        )
        info["windows"] = [
            f"{a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}" for a, b in windows
        ]
    ap = cfg.attempt_policy
    _check(
        checks,
        "attempts",
        "ok",
        f"Up to {ap.max_attempts} attempt(s) per contact, {ap.attempts_per_day}/day, ≥{ap.min_interval_hours} h apart; retry only: {', '.join(ap.retryable) or 'none'}.",
    )
    return checks, info


def _live_eligibility(
    ctx: TenantContext, snap: CampaignAudienceSnapshot, mode: str | None, sandbox: list[str]
) -> dict[str, Any]:
    recs = list(ctx.db.scalars(select(CampaignAudienceRecord).where(CampaignAudienceRecord.tenant_id == ctx.tenant_id,
                                                                    CampaignAudienceRecord.snapshot_id == snap.id,
                                                                    CampaignAudienceRecord.eligibility == "eligible")))  # fmt: skip
    leads = {
        x.id: x
        for x in ctx.db.scalars(
            select(Lead).where(
                Lead.tenant_id == ctx.tenant_id, Lead.id.in_([r.lead_id for r in recs if r.lead_id])
            )
        )
    }
    reasons: Counter[str] = Counter()
    ok = 0
    for r in recs:
        code = pol.lead_problem(leads.get(r.lead_id) if r.lead_id else None, r.phone_e164)
        if code is None and mode == "sandbox" and r.phone_e164 not in sandbox:
            code = "POLICY_BLOCK"
        if code:
            reasons[code] += 1
        else:
            ok += 1
    return {"snapshot_eligible": len(recs), "eligible_now": ok, "excluded_now": dict(reasons),
            "excluded_now_text": {k: pol.REASONS[k] for k in reasons}}  # fmt: skip


def preview(ctx: TenantContext, campaign_id: uuid.UUID, *, provider_id: uuid.UUID | None, from_number_id: uuid.UUID | None,
            mode: str | None, max_concurrency: int | None = None) -> dict[str, Any]:  # fmt: skip
    """Dry run (spec §5 step 2): never initiates a telephony call."""
    c = camp.get(ctx, campaign_id)
    checks, info = readiness(
        ctx, c, provider_id=provider_id, from_number_id=from_number_id, mode=mode
    )
    out: dict[str, Any] = {"campaign": {"id": str(c.id), "name": c.name, "status": c.status, "type": c.campaign_type},
                           "checks": checks, "blocked": any(x["status"] == "blocked" for x in checks),
                           "modes": MODES, "dry_run": True, "calls_placed": 0}  # fmt: skip
    v: CampaignVersion | None = info.get("version")
    if v is not None:
        cfg = info["cfg"]
        out["version"] = {"id": str(v.id), "number": v.version_number, "config_hash": v.config_hash}
        out["schedule"] = {"timezone": cfg.schedule.timezone, "strategy": cfg.schedule.tz_strategy, "days": cfg.schedule.days,
                           "windows": info.get("windows", []), "start_date": cfg.schedule.start_date.isoformat() if cfg.schedule.start_date else None,
                           "end_date": cfg.schedule.end_date.isoformat() if cfg.schedule.end_date else None}  # fmt: skip
        out["attempt_policy"] = cfg.attempt_policy.model_dump(mode="json")
    snap: CampaignAudienceSnapshot | None = info.get("snapshot")
    if snap is not None:
        s = snap.summary or {}
        out["audience"] = {"snapshot_id": str(snap.id), "version": snap.version_number, "total": s.get("total", 0), "eligible": s.get("eligible", 0),
                           "excluded": s.get("excluded", 0), "review": s.get("review", 0), "reasons": s.get("reasons", {}),
                           "by_timezone": s.get("by_timezone", {}),
                           **_live_eligibility(ctx, snap, mode, info.get("limits", {}).get("sandbox_destinations", []))}  # fmt: skip
    pinned = info.get("pinned")
    if pinned is not None:
        a = ctx.db.get(AiAgent, pinned.agent_id)
        out["agent"] = {"id": str(pinned.agent_id), "name": a.name if a else None, "version_id": str(pinned.version_id),
                        "version": pinned.version_number, "voice": pinned.voice.profile_name if pinned.voice else None,
                        "voice_version": pinned.voice.version_number if pinned.voice else None}  # fmt: skip
    out["route"] = info.get("route")
    out["limits"] = info.get("limits")
    out["runtime"] = rt.engine_status(info.get("tts_provider") or "elevenlabs")
    if mode:
        out["mode"] = {
            "key": mode,
            "label": MODES.get(mode),
            "max_concurrency": 1 if mode == "sequential" else max_concurrency,
        }
    out["estimate"] = None
    out["estimate_note"] = (
        "No duration or cost estimate: answer rates, call lengths and provider pricing are unknown before real calls."
    )
    return out


# ------------------------------------------------------------------ start (14.1 step 3-4)


def start(ctx: TenantContext, campaign_id: uuid.UUID, *, provider_id: uuid.UUID, from_number_id: uuid.UUID, mode: str,
          max_concurrency: int, max_duration_hours: int, idempotency_key: str, acknowledge_warnings: bool) -> tuple[ExecutionRun, bool]:  # fmt: skip
    ctx.require("campaigns.execute")
    existing = ctx.db.scalar(
        select(ExecutionRun).where(
            ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if existing.campaign_id != campaign_id:
            raise ConflictError(
                "This idempotency key was used for another campaign.", code="idempotency_conflict"
            )
        return existing, False
    c = camp.get(ctx, campaign_id)
    from app.services.billing import entitlements as billing

    billing.require_feature(ctx.db, ctx.tenant_id, "auto_dialer")
    billing.require_meter(ctx.db, ctx.tenant_id, "call_minutes")
    if mode not in MODES:
        raise AppError("Unknown execution mode.", code="invalid_execution_mode")
    if not 1 <= max_duration_hours <= MAX_DURATION_HOURS:
        raise AppError(
            f"Maximum duration must be 1-{MAX_DURATION_HOURS} hours.",
            code="invalid_execution_config",
        )
    limits = lim.effective(ctx.db, ctx.tenant_id)
    concurrency = 1 if mode == "sequential" else max_concurrency
    cap = min(limits["max_concurrent_calls"], limits["provider_max_concurrency"])
    if not 1 <= concurrency <= cap:
        raise AppError(
            f"Concurrency must be between 1 and {cap} (workspace/provider limits).",
            code="invalid_execution_config",
        )
    checks, info = readiness(
        ctx, c, provider_id=provider_id, from_number_id=from_number_id, mode=mode
    )
    blocked = [x for x in checks if x["status"] == "blocked"]
    if blocked:
        _control(
            ctx,
            None,
            "start",
            None,
            status="rejected",
            campaign_id=str(c.id),
            blocked=[x["key"] for x in blocked],
        )
        ctx.db.commit()
        raise ConflictError(
            blocked[0]["message"], code="execution_blocked", details={"checks": blocked}
        )
    if any(x["status"] == "warning" for x in checks) and not acknowledge_warnings:
        raise AppError("Review and acknowledge the warnings first.", code="execution_warnings_unacknowledged",
                       details={"checks": [x for x in checks if x["status"] == "warning"]})  # fmt: skip
    v: CampaignVersion = info["version"]
    cfg = info["cfg"]
    snap: CampaignAudienceSnapshot = info["snapshot"]
    pinned = info["pinned"]
    t = now()
    run = ExecutionRun(
        tenant_id=ctx.tenant_id, campaign_id=c.id, campaign_version_id=v.id, config_hash=v.config_hash, audience_snapshot_id=snap.id,
        agent_id=pinned.agent_id, agent_version_id=pinned.version_id, provider_id=provider_id, from_number_id=from_number_id,
        execution_mode=mode, status="starting", max_concurrency=concurrency, idempotency_key=idempotency_key,
        deadline_at=_deadline(t, max_duration_hours, cfg), started_by=ctx.user_id,
        execution_config={"mode": mode, "max_concurrency": concurrency, "max_duration_hours": max_duration_hours,
                          "campaign_version": v.version_number, "agent_version": pinned.version_number,
                          "voice_profile_version_id": str(pinned.voice.version_id) if pinned.voice else None,
                          "tts_provider": info.get("tts_provider") or "elevenlabs",
                          "schedule": cfg.schedule.model_dump(mode="json"), "attempt_policy": cfg.attempt_policy.model_dump(mode="json"),
                          "policy": info["wpol"].model_dump(), "provider": info["route"]["name"], "provider_environment": info["route"]["environment"],
                          "warnings_acknowledged": [x["key"] for x in checks if x["status"] == "warning"]},
        limit_snapshot={k: limits[k] for k in ("max_concurrent_calls", "provider_max_concurrency", "dispatch_per_minute")}
        | {"platform_max_concurrency": get_settings().dialer_platform_max_concurrency, "sandbox_destinations": len(limits["sandbox_destinations"])},
    )  # fmt: skip
    ctx.db.add(run)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        dup = ctx.db.scalar(
            select(ExecutionRun).where(
                ExecutionRun.tenant_id == ctx.tenant_id,
                ExecutionRun.idempotency_key == idempotency_key,
            )
        )
        if dup is not None:
            return dup, False
        raise ConflictError(
            "This campaign already has a live execution run.", code="execution_already_live"
        ) from None
    queued, excluded = _build_queue(ctx, run, snap, cfg, mode, limits["sandbox_destinations"])
    if queued == 0:
        ctx.db.rollback()
        raise ConflictError(
            "No contact in the audience can be called right now (all excluded on revalidation).",
            code="execution_no_contacts",
        )
    engine.log(
        ctx.db,
        run,
        "run.created",
        actor=ctx.user_id,
        queued=queued,
        excluded=excluded,
        mode=mode,
        concurrency=concurrency,
    )
    engine._sync_campaign(ctx.db, run, ctx.user_id)
    _control(
        ctx,
        run,
        "start",
        None,
        mode=mode,
        queued=queued,
        excluded=excluded,
        campaign_version=v.version_number,
    )
    ctx.db.commit()
    return run, True


def _build_queue(
    ctx: TenantContext,
    run: ExecutionRun,
    snap: CampaignAudienceSnapshot,
    cfg: Any,
    mode: str,
    sandbox: list[str],
) -> tuple[int, int]:
    """Jobs from the eligible audience records, revalidated live; exclusions recorded."""
    recs = list(ctx.db.scalars(select(CampaignAudienceRecord).where(CampaignAudienceRecord.tenant_id == ctx.tenant_id,
                                                                    CampaignAudienceRecord.snapshot_id == snap.id,
                                                                    CampaignAudienceRecord.eligibility == "eligible")
                               .order_by(CampaignAudienceRecord.position)))  # fmt: skip
    leads = {
        x.id: x
        for x in ctx.db.scalars(
            select(Lead).where(
                Lead.tenant_id == ctx.tenant_id, Lead.id.in_([r.lead_id for r in recs if r.lead_id])
            )
        )
    }
    queued = excluded = 0
    seen: set[str] = set()
    for r in recs:
        code = pol.lead_problem(leads.get(r.lead_id) if r.lead_id else None, r.phone_e164)
        if code is None and r.phone_e164 in seen:
            code = "DUPLICATE_ACTIVE_ATTEMPT"
        if code is None and mode == "sandbox" and r.phone_e164 not in sandbox:
            code = "POLICY_BLOCK"
        if code is None and pol.zone_for(cfg.schedule, r.timezone) is None:
            code = "UNKNOWN_TIMEZONE"
        if r.phone_e164:
            seen.add(r.phone_e164)
        ctx.db.add(ExecutionJob(tenant_id=ctx.tenant_id, run_id=run.id, campaign_id=run.campaign_id, audience_record_id=r.id, lead_id=r.lead_id,
                                phone_e164=r.phone_e164, first_name=r.first_name, timezone=r.timezone,
                                status="excluded" if code else "queued", exclusion_reason=code,
                                priority=pol.priority_rank(cfg.attempt_policy.priority_strategy, r.priority), position=r.position,
                                idempotency_key=f"{run.id}:{r.id}"))  # fmt: skip
        if code:
            excluded += 1
        else:
            queued += 1
    ctx.db.flush()
    return queued, excluded


# ------------------------------------------------------------------ controls (14.7)


def _hang_up_active(ctx: TenantContext, runs: list[ExecutionRun], reason: str) -> dict[str, int]:
    res: Counter[str] = Counter()
    for run in runs:
        for a in ctx.db.scalars(select(CallAttempt).where(CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.run_id == run.id,
                                                          CallAttempt.status.in_(pol.ATTEMPT_ACTIVE))):  # fmt: skip
            call = ctx.db.get(TelephonyCall, a.telephony_call_id) if a.telephony_call_id else None
            r = (
                tel.system_hangup(ctx.db, call, actor_id=ctx.user_id, reason=reason)
                if call
                else "not_sent"
            )
            res[r] += 1
            if r in ("ok", "not_active"):
                a.status, a.safe_error_code = "terminating", "operator_terminated"
            engine.log(
                ctx.db,
                run,
                "attempt.hangup_requested",
                actor=ctx.user_id,
                attempt=a,
                result=r,
                reason=reason,
            )
    return dict(res)


def control(
    ctx: TenantContext,
    campaign_id: uuid.UUID,
    action: str,
    *,
    reason: str | None,
    active_calls: str = "let_finish",
) -> ExecutionRun:
    perm = "campaigns.emergency_stop" if action == "emergency_stop" else "campaigns.execute"
    ctx.require(perm)
    camp.get(ctx, campaign_id)
    run = live_run(ctx, campaign_id)
    if run is None:
        raise ConflictError(
            "There is no live execution run for this campaign.", code="execution_not_live"
        )
    to = pol.run_transition(action, run.status)
    if to is None:
        raise ConflictError(
            f"Cannot {action.replace('_', ' ')} a run that is {run.status.replace('_', ' ')}.",
            code="execution_invalid_transition",
        )
    if active_calls not in ("let_finish", "hang_up"):
        raise AppError(
            "active_calls must be let_finish or hang_up.", code="invalid_execution_control"
        )
    details: dict[str, Any] = {"from": run.status, "to": to}
    if action == "resume":
        problems = resume_problems(ctx, run)
        if problems:
            _control(ctx, run, action, reason, status="rejected", problems=problems)
            ctx.db.commit()
            raise ConflictError(
                problems[0], code="execution_resume_blocked", details={"problems": problems}
            )
    if action == "emergency_stop":
        reason = f"Emergency stop: {(reason or '').strip() or 'no reason given'}"
        active_calls = "hang_up"
    if action in ("pause", "cancel", "emergency_stop"):
        run.active_call_policy = active_calls
        if active_calls == "hang_up":
            details["hangups"] = _hang_up_active(ctx, [run], action)
    if action in ("pause", "emergency_stop"):
        run.pause_reason = (reason or "Paused by an operator.")[:300]
    if action == "cancel":
        run.end_reason = (reason or "Cancelled by an operator.")[:300]
    engine.set_run_status(
        ctx.db, run, to, actor=ctx.user_id, reason=run.pause_reason if to == "paused" else reason
    )
    if action == "resume":
        engine.set_waiting(ctx.db, run, None)
    _control(
        ctx,
        run,
        action,
        reason,
        active_calls=active_calls if action in ("pause", "cancel", "emergency_stop") else None,
        **details,
    )
    ctx.db.commit()
    return run


def resume_problems(ctx: TenantContext, run: ExecutionRun) -> list[str]:
    """Resume revalidates campaign, agent, provider, runtime and stops (spec §13)."""
    problems = []
    p = engine._campaign_problem(ctx.db, run)
    if p:
        problems.append(p)
    limits = lim.effective(ctx.db, ctx.tenant_id)
    if limits["emergency_stop"]:
        problems.append(
            "The workspace emergency stop is still active; an admin must clear it first."
        )
    if lim.platform_block():
        problems.append(lim.platform_block() or "")
    try:
        pinned = agent_svc.resolve(ctx.db, ctx.tenant_id, run.agent_id, run.agent_version_id)
        if pinned.voice is None:
            problems.append("The agent version has no voice profile.")
    except AppError as exc:
        problems.append(f"Agent: {exc.message}")
    prov = ctx.db.get(TelephonyProvider, run.provider_id)
    if prov is None or provider_route(prov, run.execution_mode)["problems"]:
        problems.append("The telephony provider is not usable for this run.")
    if not rt.engine_status(run.execution_config.get("tts_provider") or "elevenlabs")["ready"]:
        problems.append("The AI voice engine is not ready (provider keys).")
    return problems


def workspace_emergency(ctx: TenantContext, *, active: bool, reason: str | None) -> dict[str, Any]:
    if active:
        ctx.require("campaigns.emergency_stop")
        if not (reason or "").strip():
            raise AppError("Say why dialing is being stopped.", code="emergency_reason_required")
    else:
        ctx.require("campaigns.execution.limits")
    row = lim.set_emergency(ctx, active, reason)
    affected: list[str] = []
    hangups: dict[str, int] = {}
    if active:
        runs = list(
            ctx.db.scalars(
                select(ExecutionRun).where(
                    ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.status.in_(pol.RUN_LIVE)
                )
            )
        )
        hangups = _hang_up_active(ctx, runs, "workspace_emergency_stop")
        for r in runs:
            if r.status != "stopping":
                r.pause_reason = (
                    f"Workspace emergency stop: {reason.strip()[:250]}"
                    if reason
                    else "Workspace emergency stop"
                )
                r.active_call_policy = "hang_up"
                engine.set_run_status(ctx.db, r, "paused", actor=ctx.user_id, reason=r.pause_reason)
            affected.append(str(r.id))
    _control(
        ctx,
        None,
        "workspace_emergency_stop" if active else "workspace_emergency_clear",
        reason,
        runs=affected,
        hangups=hangups,
    )
    ctx.db.commit()
    return {"emergency_stop": row.emergency_stop, "runs_paused": len(affected), "hangups": hangups,
            "note": None if active else "Paused runs stay paused: resume each one deliberately."}  # fmt: skip


def cancel_job(
    ctx: TenantContext, campaign_id: uuid.UUID, job_id: uuid.UUID, reason: str | None
) -> ExecutionJob:
    ctx.require("campaigns.execute")
    job = get_job(ctx, campaign_id, job_id)
    if job.status not in pol.JOB_OPEN:
        raise ConflictError(
            "Only queued or retry-pending contacts can be cancelled (end an active call with terminate).",
            code="job_not_open",
        )
    job.status, job.exclusion_reason = "cancelled", "CANCELLED_BY_OPERATOR"
    run = ctx.db.get(ExecutionRun, job.run_id)
    if run is not None:
        engine.log(
            ctx.db,
            run,
            "job.cancelled",
            actor=ctx.user_id,
            job=job,
            reason=(reason or "")[:300] or None,
        )
        _control(ctx, run, "cancel_job", reason, job_id=str(job.id))
    record_tenant_event(ctx.db, ctx.tenant_id, "execution.job_cancelled", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=campaign_id, details={"job_id": str(job.id)})  # fmt: skip
    ctx.db.commit()
    return job


def terminate_attempt(ctx: TenantContext, attempt_id: uuid.UUID, reason: str | None) -> CallAttempt:
    ctx.require("campaigns.execute")
    a = get_attempt(ctx, attempt_id)
    if a.status not in pol.ATTEMPT_ACTIVE or a.status == "terminating":
        raise ConflictError("This attempt is not in progress.", code="attempt_not_active")
    call = ctx.db.get(TelephonyCall, a.telephony_call_id) if a.telephony_call_id else None
    if call is None:
        raise ConflictError(
            "The call has not been sent yet; try again in a moment.", code="attempt_not_sent"
        )
    prov = ctx.db.get(TelephonyProvider, call.provider_id)
    if prov is None or not prov.capabilities.get("hangup"):
        raise AppError("This provider does not support ending calls.", code="unsupported")
    r = tel.system_hangup(ctx.db, call, actor_id=ctx.user_id, reason="operator_terminated")
    if r == "provider_error":
        ctx.db.commit()
        raise AppError(
            "The provider did not confirm the hang-up. Try again.", code="provider_error"
        )
    a.status, a.safe_error_code = "terminating", "operator_terminated"
    run = ctx.db.get(ExecutionRun, a.run_id)
    if run is not None:
        engine.log(
            ctx.db,
            run,
            "attempt.terminated",
            actor=ctx.user_id,
            attempt=a,
            reason=(reason or "")[:300] or None,
            result=r,
        )
        _control(ctx, run, "terminate_attempt", reason, attempt_id=str(a.id))
    record_tenant_event(ctx.db, ctx.tenant_id, "execution.attempt_terminated", actor_user_id=ctx.user_id, resource_type="campaign",
                        resource_id=a.campaign_id, details={"attempt_id": str(a.id), "result": r})  # fmt: skip
    ctx.db.commit()
    return a


# ------------------------------------------------------------------ read model (14.7 / 14.8)


def get_job(ctx: TenantContext, campaign_id: uuid.UUID, job_id: uuid.UUID) -> ExecutionJob:
    job = ctx.db.scalar(select(ExecutionJob).where(ExecutionJob.tenant_id == ctx.tenant_id, ExecutionJob.campaign_id == campaign_id,
                                                   ExecutionJob.id == job_id))  # fmt: skip
    if job is None:
        raise NotFoundError("Contact job not found.", code="job_not_found")
    return job


def get_attempt(ctx: TenantContext, attempt_id: uuid.UUID) -> CallAttempt:
    a = ctx.db.scalar(
        select(CallAttempt).where(
            CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.id == attempt_id
        )
    )
    if a is None:
        raise NotFoundError("Attempt not found.", code="attempt_not_found")
    return a


def summary(ctx: TenantContext, run: ExecutionRun) -> dict[str, Any]:
    """Operational counts from real execution records. Contacts (jobs) and attempts are
    counted separately; callbacks never double count (one row per attempt)."""
    jobs = dict(ctx.db.execute(select(ExecutionJob.status, func.count()).where(ExecutionJob.tenant_id == ctx.tenant_id,
                                                                              ExecutionJob.run_id == run.id).group_by(ExecutionJob.status)).all())  # fmt: skip
    att = dict(ctx.db.execute(select(CallAttempt.status, func.count()).where(CallAttempt.tenant_id == ctx.tenant_id,
                                                                            CallAttempt.run_id == run.id).group_by(CallAttempt.status)).all())  # fmt: skip
    outcomes = dict(ctx.db.execute(select(CallAttempt.outcome, func.count()).where(CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.run_id == run.id,
                                                                                  CallAttempt.outcome.is_not(None)).group_by(CallAttempt.outcome)).all())  # fmt: skip
    dispatched = int(ctx.db.scalar(select(func.count()).select_from(CallAttempt).where(CallAttempt.tenant_id == ctx.tenant_id, CallAttempt.run_id == run.id,
                                                                                       CallAttempt.telephony_call_id.is_not(None))) or 0)  # fmt: skip
    limit_events = int(ctx.db.scalar(select(func.count()).select_from(ExecutionEvent).where(
        ExecutionEvent.tenant_id == ctx.tenant_id, ExecutionEvent.run_id == run.id, ExecutionEvent.event_type == "dispatch.waiting",
        ExecutionEvent.level == "warning")) or 0)  # fmt: skip
    active = sum(int(att.get(s, 0)) for s in pol.ATTEMPT_ACTIVE)
    end = run.ended_at or now()
    return {
        "contacts": {"total": sum(jobs.values()), "by_status": jobs,
                     "queued": sum(int(jobs.get(s, 0)) for s in pol.JOB_OPEN),
                     "active": sum(int(jobs.get(s, 0)) for s in pol.JOB_ACTIVE),
                     "excluded": int(jobs.get("excluded", 0)), "completed": int(jobs.get("completed", 0)),
                     "failed": int(jobs.get("failed", 0)), "retry_pending": int(jobs.get("retry_pending", 0)),
                     "cancelled": int(jobs.get("cancelled", 0)), "expired": int(jobs.get("expired", 0))},
        "attempts": {"created": sum(att.values()), "dispatched": dispatched, "by_status": att, "outcomes": outcomes, "active": active,
                     "unknown": int(att.get("unknown", 0)),
                     "provider_confirmed": sum(int(outcomes.get(k, 0)) for k in ("no_answer", "busy", "answered", "opt_out", "handoff",
                                                                                 "completed_goal", "not_interested", "follow_up", "wrong_contact")),
                     "opt_outs": int(outcomes.get("opt_out", 0)), "provider_errors": int(outcomes.get("provider_failure", 0)),
                     "runtime_errors": int(outcomes.get("technical_failure", 0))},
        "concurrency": {"active": active, "max": run.max_concurrency},
        "limit_events": limit_events,
        "elapsed_s": int((end - run.started_at).total_seconds()) if run.started_at else 0,
        "definitions": {"contacts": "People in this run's queue (one per eligible audience record).",
                        "attempts": "Calls attempted; a contact can have several attempts (retries).",
                        "dispatched": "Attempts sent to the provider.",
                        "provider_confirmed": "Attempts with an outcome confirmed by the provider/runtime."},
    }  # fmt: skip


def run_out(ctx: TenantContext, run: ExecutionRun) -> dict[str, Any]:
    v = ctx.db.get(CampaignVersion, run.campaign_version_id)
    av = ctx.db.get(AiAgentVersion, run.agent_version_id)
    a = ctx.db.get(AiAgent, run.agent_id)
    prov = ctx.db.get(TelephonyProvider, run.provider_id)
    num = ctx.db.get(TelephonyNumber, run.from_number_id)
    return {"id": str(run.id), "campaign_id": str(run.campaign_id), "status": run.status, "mode": run.execution_mode,
            "mode_label": MODES.get(run.execution_mode), "campaign_version": v.version_number if v else None,
            "agent": {"id": str(run.agent_id), "name": a.name if a else None, "version": av.version_number if av else None},
            "provider": provider_route(prov, run.execution_mode) if prov else None, "caller_id": num.number_e164 if num else None,
            "max_concurrency": run.max_concurrency, "active_call_policy": run.active_call_policy, "config": run.execution_config,
            "limit_snapshot": run.limit_snapshot, "deadline_at": _iso(run.deadline_at), "started_at": _iso(run.started_at),
            "paused_at": _iso(run.paused_at), "pause_reason": run.pause_reason, "ended_at": _iso(run.ended_at), "end_reason": run.end_reason,
            "waiting_reason": run.waiting_reason, "waiting_text": pol.REASONS.get(run.waiting_reason or ""), "waiting_detail": run.waiting_detail,
            "last_tick_at": _iso(run.last_tick_at), "created_at": _iso(run.created_at), "updated_at": _iso(run.updated_at),
            "controls": {act: pol.run_transition(act, run.status) is not None for act in pol.RUN_ACTIONS}}  # fmt: skip


def console(ctx: TenantContext, campaign_id: uuid.UUID) -> dict[str, Any]:
    c = camp.get(ctx, campaign_id)
    run = latest_run(ctx, campaign_id)
    limits = lim.effective(ctx.db, ctx.tenant_id)
    out: dict[str, Any] = {"campaign": {"id": str(c.id), "name": c.name, "status": c.status, "type": c.campaign_type,
                                        "approved": c.approved_version_id is not None},
                           "server_time": now().isoformat(), "runtime": rt.engine_status(((run.execution_config if run else {}) or {}).get("tts_provider") or "elevenlabs"), "limits": limits,
                           "worker": {"last_tick_at": run.last_tick_at.isoformat() if run and run.last_tick_at else None}}  # fmt: skip
    if run is not None:
        out["run"] = run_out(ctx, run)
        out["summary"] = summary(ctx, run)
        if run.status in pol.RUN_LIVE:
            counts = engine.active_counts(ctx.db, ctx.tenant_id, run)
            out["usage"] = {"campaign": [counts["run"], run.max_concurrency], "workspace": [counts["tenant"], limits["max_concurrent_calls"]],
                            "provider": [counts["provider"], limits["provider_max_concurrency"]],
                            "rate_per_minute": [counts["last_minute"], limits["dispatch_per_minute"]]}  # fmt: skip
    out["runs"] = [{"id": str(r.id), "status": r.status, "mode": r.execution_mode, "started_at": r.started_at.isoformat() if r.started_at else None,
                    "ended_at": r.ended_at.isoformat() if r.ended_at else None}
                   for r in ctx.db.scalars(select(ExecutionRun).where(ExecutionRun.tenant_id == ctx.tenant_id, ExecutionRun.campaign_id == campaign_id)
                                           .order_by(ExecutionRun.created_at.desc()).limit(10))]  # fmt: skip
    return out


def job_out(ctx: TenantContext, j: ExecutionJob) -> dict[str, Any]:
    return {"id": str(j.id), "lead_id": str(j.lead_id) if j.lead_id else None, "first_name": j.first_name,
            "phone": mask_phone(j.phone_e164), "timezone": j.timezone, "status": j.status, "priority": j.priority, "position": j.position,
            "attempt_count": j.attempt_count, "next_eligible_at": j.next_eligible_at.isoformat() if j.next_eligible_at else None,
            "exclusion_reason": j.exclusion_reason, "exclusion_text": pol.REASONS.get(j.exclusion_reason or ""),
            "waiting_reason": j.waiting_reason, "last_outcome": j.last_outcome, "last_outcome_text": pol.OUTCOMES.get(j.last_outcome or ""),
            "last_attempt_at": j.last_attempt_at.isoformat() if j.last_attempt_at else None, "updated_at": j.updated_at.isoformat()}  # fmt: skip


def attempt_out(
    ctx: TenantContext, a: CallAttempt, job: ExecutionJob | None = None
) -> dict[str, Any]:
    return {"id": str(a.id), "job_id": str(a.job_id), "campaign_id": str(a.campaign_id), "run_id": str(a.run_id), "attempt_number": a.attempt_number,
            "contact": {"first_name": job.first_name if job else None, "phone": mask_phone(job.phone_e164) if job else None,
                        "lead_id": str(a.lead_id) if a.lead_id else None},
            "status": a.status, "outcome": a.outcome, "outcome_text": pol.OUTCOMES.get(a.outcome or ""), "disposition": a.disposition,
            "safe_error_code": a.safe_error_code, "safe_error_message": a.safe_error_message,
            "call_id": str(a.telephony_call_id) if a.telephony_call_id and ctx.can("telephony.calls.view") else None,
            "provider_call_ref": (a.provider_call_id[:6] + "…") if a.provider_call_id else None,
            "voice_session_id": str(a.voice_session_id) if a.voice_session_id and ctx.can("voice.sessions.view") else None,
            "started_at": _iso(a.started_at), "answered_at": _iso(a.answered_at), "ended_at": _iso(a.ended_at), "duration_ms": a.duration_ms,
            "retry_decision": a.retry_decision, "eligibility": a.eligibility_snapshot, "correlation_id": a.correlation_id,
            "updated_at": _iso(a.updated_at)}  # fmt: skip
