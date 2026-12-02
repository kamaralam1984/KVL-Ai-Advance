# ruff: noqa: E501
"""Phase 14 execution policy (ADR-1401): state machines, contact windows, live
eligibility revalidation, outcome mapping and the retry decision. Pure functions — no
database access — so every rule is unit-testable and the worker cannot bypass them.

Fail closed: unknown consent, unknown time zone, an unknown provider state or an
unexpected status never dispatches and never retries automatically.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.campaigns.schema import (
    DAYS,
    NEVER_RETRY,
    PLATFORM_EARLIEST,
    PLATFORM_LATEST,
    AttemptPolicy,
    Policy,
    Schedule,
)

# ------------------------------------------------------------------ state machines (14.1)

RUN_LIVE: Final = (
    "starting",
    "running",
    "pausing",
    "paused",
    "draining",
    "stopping",
    "needs_attention",
)
RUN_TERMINAL: Final = ("completed", "cancelled", "failed")
# action → {from: to}. Workers move pausing→paused, draining→completed, stopping→cancelled
# once active attempts are handled (see engine).
RUN_ACTIONS: Final[dict[str, dict[str, str]]] = {
    "pause": {"starting": "pausing", "running": "pausing"},
    "resume": {"paused": "running", "needs_attention": "running"},
    "drain": {"starting": "draining", "running": "draining", "paused": "draining", "pausing": "draining",
              "needs_attention": "draining"},
    "cancel": {s: "stopping" for s in ("starting", "running", "pausing", "paused", "draining", "needs_attention")},
    "emergency_stop": {s: "paused" for s in ("starting", "running", "pausing", "paused", "draining", "needs_attention")},
}  # fmt: skip
WORKER_MOVES: Final = {("starting", "running"), ("starting", "needs_attention"), ("running", "needs_attention"),
                       ("pausing", "paused"), ("draining", "completed"), ("stopping", "cancelled"),
                       ("running", "completed"), ("running", "draining"), ("starting", "failed")}  # fmt: skip

JOB_OPEN: Final = ("queued", "retry_pending")  # waiting to be dispatched
JOB_ACTIVE: Final = (
    "reserved",
    "dispatching",
    "provider_pending",
    "ringing",
    "connected",
    "runtime_starting",
    "in_call",
)
JOB_FINAL: Final = ("completed", "excluded", "failed", "cancelled", "expired")
ATTEMPT_ACTIVE: Final = ("created", "dispatching", "provider_pending", "ringing", "answered", "runtime_connecting",
                         "in_call", "terminating")  # fmt: skip
ATTEMPT_FINAL: Final = ("completed", "failed", "cancelled")
JOB_FOR_ATTEMPT: Final = {"created": "dispatching", "dispatching": "dispatching", "provider_pending": "provider_pending",
                          "ringing": "ringing", "answered": "connected", "runtime_connecting": "runtime_starting",
                          "in_call": "in_call", "terminating": "in_call", "unknown": "provider_pending"}  # fmt: skip


def run_transition(action: str, current: str) -> str | None:
    return RUN_ACTIONS.get(action, {}).get(current)


# ------------------------------------------------------------------ exclusion codes (spec §7)

REASONS: Final = {
    "NO_VALID_CONSENT": "Consent is not recorded as granted (never assumed)",
    "OPTED_OUT": "Consent denied or withdrawn",
    "DNC_SUPPRESSED": "Do-not-contact",
    "INVALID_CONTACT": "Lead archived, removed or without a phone number",
    "UNKNOWN_TIMEZONE": "Time zone unknown: contact hours cannot be checked",
    "OUTSIDE_CONTACT_WINDOW": "Outside the contact window",
    "MAX_ATTEMPTS_REACHED": "Maximum attempts reached",
    "COOLDOWN_ACTIVE": "Waiting for the minimum interval between attempts",
    "DAILY_LIMIT": "Daily attempt limit for this contact reached",
    "DUPLICATE_ACTIVE_ATTEMPT": "Another call to this number is in progress",
    "CAMPAIGN_NOT_APPROVED": "The campaign is no longer approved (or changed)",
    "CAMPAIGN_PAUSED": "Execution is paused",
    "PROVIDER_LIMIT": "Provider concurrency limit reached",
    "PROVIDER_UNAVAILABLE": "Provider is not healthy",
    "TENANT_LIMIT": "Workspace concurrency limit reached",
    "RATE_LIMIT": "Workspace dispatch rate limit reached",
    "CAMPAIGN_LIMIT": "Campaign concurrency limit reached",
    "CAMPAIGN_DAILY_CAP": "Campaign daily attempt cap reached",
    "GLOBAL_LIMIT": "Platform concurrency ceiling reached",
    "EMERGENCY_STOP": "Emergency stop is active",
    "RUNTIME_UNAVAILABLE": "The AI voice engine is not ready",
    "AGENT_UNAVAILABLE": "The approved agent version cannot be used",
    "POLICY_BLOCK": "Blocked by policy (sandbox destinations only)",
    "CONTACT_NOT_ELIGIBLE": "Contact changed since the audience snapshot (phone or eligibility)",
    "SCHEDULE_ENDED": "The campaign schedule or execution window has ended",
}
# Codes that defer a job (it stays queued); every other code excludes it for this run.
DEFERRING: Final = frozenset(
    {"OUTSIDE_CONTACT_WINDOW", "COOLDOWN_ACTIVE", "DAILY_LIMIT", "DUPLICATE_ACTIVE_ATTEMPT"}
)


def lead_problem(lead: Any, job_phone: str | None) -> str | None:
    """Live CRM check immediately before queueing and before every dispatch."""
    if lead is None or lead.archived_at is not None or not lead.phone_e164 or not job_phone:
        return "INVALID_CONTACT"
    if lead.do_not_contact:
        return "DNC_SUPPRESSED"
    if lead.consent_status in ("denied", "withdrawn"):
        return "OPTED_OUT"
    if lead.consent_status != "granted":
        return "NO_VALID_CONSENT"
    if lead.phone_e164 != job_phone or lead.contact_eligibility != "eligible":
        return "CONTACT_NOT_ELIGIBLE"
    return None


# ------------------------------------------------------------------ contact windows (14.3)


def _mins(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def effective_windows(schedule: Schedule, pol: Policy) -> list[tuple[int, int]]:
    """Schedule windows narrowed to the workspace policy and the platform bounds (minutes)."""
    lo = max(_mins(pol.earliest), _mins(PLATFORM_EARLIEST))
    hi = min(_mins(pol.latest), _mins(PLATFORM_LATEST))
    out = []
    for w in schedule.windows:
        a, b = max(_mins(w.start), lo), min(_mins(w.end), hi)
        if a < b:
            out.append((a, b))
    return sorted(out)


def zone_for(schedule: Schedule, contact_tz: str | None) -> ZoneInfo | None:
    name = schedule.timezone if schedule.tz_strategy == "campaign" else contact_tz
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


@dataclass(frozen=True)
class WindowState:
    open: bool
    reason: str | None  # None when open
    next_open: datetime | None  # UTC; None = no further window (schedule over)
    local_date: date | None = None


def _day_allowed(d: date, schedule: Schedule) -> bool:
    if schedule.start_date and d < schedule.start_date:
        return False
    if schedule.end_date and d > schedule.end_date:
        return False
    return DAYS[d.weekday()] in schedule.days and d not in schedule.blackout_dates


def window_state(
    now: datetime,
    schedule: Schedule,
    pol: Policy,
    contact_tz: str | None,
    *,
    horizon_days: int = 21,
) -> WindowState:
    zone = zone_for(schedule, contact_tz)
    if zone is None:
        return WindowState(False, "UNKNOWN_TIMEZONE", None)
    windows = effective_windows(schedule, pol)
    local = now.astimezone(zone)
    if not windows:
        return WindowState(False, "OUTSIDE_CONTACT_WINDOW", None, local.date())
    for k in range(horizon_days + 1):
        d = local.date() + timedelta(days=k)
        if not _day_allowed(d, schedule):
            continue
        for a, b in windows:
            start = datetime.combine(d, time(a // 60, a % 60), zone)
            end = (
                datetime.combine(d, time(b // 60, b % 60), zone)
                if b < 24 * 60
                else datetime.combine(d + timedelta(days=1), time(0), zone)
            )
            if k == 0 and start <= local < end:
                return WindowState(True, None, None, d)
            if start > local:
                return WindowState(
                    False, "OUTSIDE_CONTACT_WINDOW", start.astimezone(UTC), local.date()
                )
    if schedule.end_date and local.date() > schedule.end_date:
        return WindowState(False, "SCHEDULE_ENDED", None, local.date())
    return WindowState(False, "OUTSIDE_CONTACT_WINDOW", None, local.date())


def local_day_start(now: datetime, schedule: Schedule, contact_tz: str | None) -> datetime | None:
    zone = zone_for(schedule, contact_tz)
    if zone is None:
        return None
    d = now.astimezone(zone).date()
    return datetime.combine(d, time(0), zone).astimezone(UTC)


# ------------------------------------------------------------------ outcomes (14.5 / 14.6)

RETRYABLE_OUTCOMES: Final = {"no_answer": "no_answer", "busy": "busy", "provider_failure": "failed"}
OUTCOMES: Final = {
    "no_answer": "No answer (provider-confirmed)",
    "busy": "Busy (provider-confirmed)",
    "provider_failure": "Provider could not place the call",
    "invalid_number": "Invalid number",
    "answered": "Answered — conversation completed",
    "completed_goal": "Goal completed (disposition)",
    "not_interested": "Not interested (disposition)",
    "follow_up": "Follow-up requested (disposition)",
    "wrong_contact": "Wrong contact (disposition)",
    "opt_out": "Caller opted out (do-not-contact set)",
    "handoff": "Caller asked for a person",
    "technical_failure": "Technical failure (AI runtime)",
    "cancelled": "Cancelled before connecting",
    "terminated": "Ended by an operator",
    "unknown": "Unknown — provider state could not be confirmed",
}
DISPOSITION_OUTCOME: Final = {"qualified": "completed_goal", "not_interested": "not_interested",
                              "callback_requested": "follow_up", "wrong_number": "wrong_contact"}  # fmt: skip
RUNTIME_FAILURES: Final = frozenset({"failures", "stt_failure", "stt_unavailable"})


@dataclass(frozen=True)
class Mapped:
    status: str
    outcome: str | None = None
    disposition: str | None = None
    error_code: str | None = None


def map_call(
    call_status: str, provider_error: str | None, session: Any, manual_disposition: str | None
) -> Mapped:
    """Canonical attempt state from the provider-confirmed call + the runtime session.
    Only provider-confirmed statuses are mapped; `unknown` stays unknown."""
    started = session is not None and session.started_at is not None
    if call_status in ("created", "queued", "initiating"):
        return Mapped("provider_pending")
    if call_status == "ringing":
        return Mapped("ringing")
    if call_status in ("answered", "in_progress"):
        return Mapped("in_call" if started else "runtime_connecting")
    if call_status == "unknown":
        return Mapped("unknown")
    if call_status == "busy":
        return Mapped("completed", "busy", "busy")
    if call_status == "no_answer":
        return Mapped("completed", "no_answer", "no_answer")
    if call_status == "cancelled":
        return Mapped("cancelled", "cancelled")
    if call_status in ("failed", "rejected"):
        if provider_error == "invalid_destination":
            return Mapped("failed", "invalid_number", "wrong_number", provider_error)
        return Mapped("failed", "provider_failure", "failed", provider_error or "provider_failed")
    if call_status == "completed":
        reason = session.termination_reason if session is not None else None
        if not started:
            return Mapped("failed", "technical_failure", "failed", "runtime_not_connected")
        if reason == "opt_out":
            return Mapped("completed", "opt_out", "not_interested")
        if reason == "handoff_requested":
            return Mapped("completed", "handoff", "callback_requested")
        if reason in RUNTIME_FAILURES or session.state == "failed":
            return Mapped("completed", "technical_failure", "failed", reason or "runtime_failed")
        if manual_disposition in DISPOSITION_OUTCOME:
            return Mapped("completed", DISPOSITION_OUTCOME[manual_disposition], manual_disposition)
        return Mapped("completed", "answered", manual_disposition or "connected")
    return Mapped("unknown")


def decide_retry(
    outcome: str | None, attempts_made: int, ap: AttemptPolicy, ended_at: datetime
) -> dict[str, Any]:
    """Bounded, explainable retry decision (persisted on the attempt; revalidated at the
    next dispatch). Opt-out, answered, technical and unknown outcomes are never retried."""
    if outcome not in RETRYABLE_OUTCOMES:
        return {"retry": False, "reason": f"Outcome '{outcome}' is never retried automatically."}
    disposition = RETRYABLE_OUTCOMES[outcome]
    if (
        disposition in NEVER_RETRY
        or disposition in ap.non_retryable
        or disposition not in ap.retryable
    ):
        return {
            "retry": False,
            "reason": f"'{disposition}' is not a retryable outcome in this campaign's policy.",
        }
    if attempts_made >= ap.max_attempts:
        return {
            "retry": False,
            "reason": f"Maximum attempts reached ({ap.max_attempts}).",
            "code": "MAX_ATTEMPTS_REACHED",
        }
    nxt = ended_at + timedelta(hours=ap.min_interval_hours)
    return {"retry": True, "reason": f"'{disposition}' is retryable; next attempt after the {ap.min_interval_hours} h interval.",
            "next_eligible_at": nxt.isoformat(), "attempt": attempts_made + 1, "of": ap.max_attempts}  # fmt: skip


def priority_rank(strategy: str, crm_priority: str | None) -> int:
    if strategy != "crm_priority":
        return 1
    return {"high": 0, "normal": 1, "low": 2}.get(crm_priority or "normal", 1)
