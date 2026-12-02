# ruff: noqa: E501
"""Metric registry and query engine (spec §5, §6, §16). ADR-1801.

One central definition per metric: id, label, description, formula (plain words),
source, unit, aggregation, null behaviour, permission, version. Queries are composed
only from these definitions and the allowlisted dimensions/filters below — no user SQL.
Ratios return null (shown as "—") when the denominator is zero; nothing is extrapolated.

Counting rules (spec §6):
* calls = telephony_calls rows (one logical call each; a transfer does not create a new
  row), excluding provider test messages; "connected" = the provider confirmed an answer
  (answered_at set), following the Phase 6 lifecycle.
* campaign attempts = Phase 14 call_attempts (retries are separate attempts, by design).
* intelligence analyses = latest job per call is not assumed: every job is counted in
  "analysis runs"; reviews count submitted human reviews only, AI drafts separately.
* workflow executions exclude test runs; steps are not executions.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError

VERSION: Final = 1
MAX_ROWS: Final = 500
MAX_DAYS: Final = 366


@dataclass(frozen=True)
class Domain:
    key: str
    label: str
    base: str
    time_col: str
    tenant_col: str
    where: str = "TRUE"
    dims: dict[str, tuple[str, str]] = field(default_factory=dict)  # key → (sql, label kind)
    filters: dict[str, str] = field(default_factory=dict)  # key → sql column for equality


@dataclass(frozen=True)
class Metric:
    key: str
    domain: str
    label: str
    sql: str
    unit: str
    description: str
    formula: str
    nulls: str = "0 when there is no data"
    permission: str = "analytics.view"


def _day(col: str) -> str:
    return f"to_char(({col} AT TIME ZONE :tz)::date, 'YYYY-MM-DD')"


DOMAINS: Final[dict[str, Domain]] = {
    "calls": Domain("calls", "Calls", "telephony_calls c LEFT JOIN call_dispositions d ON d.tenant_id = c.tenant_id AND d.call_id = c.id",
                    "c.created_at", "c.tenant_id", "c.channel <> 'provider_message'",
                    {"day": (_day("c.created_at"), "date"), "hour": ("extract(hour FROM c.created_at AT TIME ZONE :tz)::int::text", "hour"),
                     "direction": ("c.direction", "text"), "channel": ("c.channel", "text"), "status": ("c.normalized_status", "text"),
                     "disposition": ("coalesce(d.code, 'none')", "text"), "agent": ("c.initiated_by_user_id::text", "user"),
                     "provider": ("c.provider_id::text", "provider")},
                    {"direction": "c.direction", "channel": "c.channel", "agent": "c.initiated_by_user_id::text", "provider": "c.provider_id::text",
                     "disposition": "coalesce(d.code, 'none')"}),
    "ai": Domain("ai", "AI calls", "voice_sessions v", "v.created_at", "v.tenant_id", "v.environment <> 'test'",
                 {"day": (_day("v.created_at"), "date"), "agent_version": ("v.agent_version_id::text", "agent_version"),
                  "end_reason": ("coalesce(v.termination_reason, 'unknown')", "text"), "state": ("v.state", "text")},
                 {"agent_version": "v.agent_version_id::text"}),
    "campaigns": Domain("campaigns", "Campaign attempts", "call_attempts a", "a.created_at", "a.tenant_id", "TRUE",
                        {"day": (_day("a.created_at"), "date"), "campaign": ("a.campaign_id::text", "campaign"), "outcome": ("coalesce(a.outcome, 'pending')", "text"),
                         "status": ("a.status", "text")},
                        {"campaign": "a.campaign_id::text"}),
    "callcenter": Domain("callcenter", "Call-center queues", "callcenter_queue_entries e", "e.entered_at", "e.tenant_id", "TRUE",
                         {"day": (_day("e.entered_at"), "date"), "queue": ("e.queue_id::text", "queue"), "status": ("e.status", "text"),
                          "agent": ("e.assigned_to::text", "user")},
                         {"queue": "e.queue_id::text", "agent": "e.assigned_to::text"}),
    "followups": Domain("followups", "Follow-ups", "call_follow_ups f", "f.created_at", "f.tenant_id", "TRUE",
                        {"day": (_day("f.created_at"), "date"), "status": ("f.status", "text"), "agent": ("f.assigned_user_id::text", "user")},
                        {"agent": "f.assigned_user_id::text"}),
    "crm": Domain("crm", "CRM leads", "leads l", "l.created_at", "l.tenant_id", "TRUE",
                  {"day": (_day("l.created_at"), "date"), "source": ("l.source", "text"), "status": ("l.status", "text"),
                   "agent": ("l.assigned_user_id::text", "user")},
                  {"source": "l.source", "status": "l.status", "agent": "l.assigned_user_id::text"}),
    "intelligence": Domain("intelligence", "Call analysis", "call_intelligence_jobs j", "j.created_at", "j.tenant_id", "TRUE",
                           {"day": (_day("j.created_at"), "date"), "status": ("j.status", "text"), "job_type": ("j.job_type", "text")}, {}),
    "reviews": Domain("reviews", "Quality reviews", "call_quality_reviews r", "r.created_at", "r.tenant_id", "TRUE",
                      {"day": (_day("r.created_at"), "date"), "status": ("r.status", "text"), "agent": ("r.agent_user_id::text", "user"),
                       "scorecard": ("r.scorecard_id::text", "scorecard")},
                      {"agent": "r.agent_user_id::text"}),
    "workflows": Domain("workflows", "Workflow executions", "workflow_executions x", "x.created_at", "x.tenant_id", "NOT x.is_test",
                        {"day": (_day("x.created_at"), "date"), "workflow": ("x.workflow_id::text", "workflow"), "status": ("x.status", "text"),
                         "source": ("x.source", "text")},
                        {"workflow": "x.workflow_id::text"}),
}  # fmt: skip

_ANS = "c.answered_at IS NOT NULL"
METRICS: Final[dict[str, Metric]] = {m.key: m for m in [
    Metric("calls_total", "calls", "Calls", "count(*)", "calls", "All calls placed or received.", "count of call records (test messages excluded)"),
    Metric("calls_connected", "calls", "Connected calls", f"count(*) FILTER (WHERE {_ANS})", "calls", "Calls the provider confirmed as answered.", "calls with an answer time"),
    Metric("calls_not_connected", "calls", "Not connected", f"count(*) FILTER (WHERE NOT ({_ANS}))", "calls", "Calls never answered (busy, no answer, failed, cancelled, still ringing).", "calls without an answer time"),
    Metric("connection_rate", "calls", "Connection rate", f"round(100.0 * count(*) FILTER (WHERE {_ANS}) / NULLIF(count(*), 0), 1)", "%", "Share of calls that were answered.", "connected ÷ all calls x 100", "— when there are no calls"),
    Metric("calls_inbound", "calls", "Inbound calls", "count(*) FILTER (WHERE c.direction = 'inbound')", "calls", "Calls received.", "calls with direction inbound"),
    Metric("calls_outbound", "calls", "Outbound calls", "count(*) FILTER (WHERE c.direction = 'outbound')", "calls", "Calls placed.", "calls with direction outbound"),
    Metric("calls_ai", "calls", "AI calls", "count(*) FILTER (WHERE c.channel = 'ai_voice')", "calls", "Calls handled by the AI voice agent.", "calls on the ai_voice channel"),
    Metric("calls_human", "calls", "Human calls", "count(*) FILTER (WHERE c.channel <> 'ai_voice')", "calls", "Calls handled by people (dialer, call center).", "calls on any other channel"),
    Metric("unique_leads", "calls", "Unique leads called", "count(DISTINCT c.contact_id)", "leads", "Distinct CRM leads linked to calls in the window.", "distinct lead ids on calls"),
    Metric("avg_connected_s", "calls", "Avg connected duration", f"round(avg(c.duration_seconds) FILTER (WHERE {_ANS}))", "s", "Average talk time of connected calls.", "mean duration of connected calls", "— when no call connected"),
    Metric("talk_time_min", "calls", "Total talk time", f"round(coalesce(sum(c.duration_seconds) FILTER (WHERE {_ANS}), 0) / 60.0, 1)", "min", "Sum of connected durations.", "Σ duration of connected calls ÷ 60"),
    Metric("ai_sessions", "ai", "AI sessions", "count(*)", "sessions", "AI voice sessions (test environment excluded).", "count of voice sessions"),
    Metric("ai_failed", "ai", "AI sessions failed", "count(*) FILTER (WHERE v.state = 'failed')", "sessions", "Sessions that ended in the failed state.", "sessions with state failed"),
    Metric("ai_error_rate", "ai", "AI error rate", "round(100.0 * count(*) FILTER (WHERE v.state = 'failed') / NULLIF(count(*), 0), 1)", "%", "Share of AI sessions that failed.", "failed ÷ sessions x 100", "— when there are no sessions"),
    Metric("ai_avg_duration_s", "ai", "Avg AI session", "round(avg(extract(epoch FROM v.ended_at - v.started_at)) FILTER (WHERE v.started_at IS NOT NULL AND v.ended_at IS NOT NULL))", "s", "Average length of AI sessions that started and ended.", "mean(ended - started)", "— when none ended"),
    Metric("attempts", "campaigns", "Campaign attempts", "count(*)", "attempts", "Auto-dialer attempts (each retry counts).", "count of call attempts"),
    Metric("attempt_leads", "campaigns", "Leads attempted", "count(DISTINCT a.lead_id)", "leads", "Distinct leads with at least one attempt.", "distinct lead ids"),
    Metric("attempts_connected", "campaigns", "Attempts connected", "count(*) FILTER (WHERE a.answered_at IS NOT NULL)", "attempts", "Attempts that were answered.", "attempts with an answer time"),
    Metric("attempts_per_lead", "campaigns", "Attempts per lead", "round(count(*)::numeric / NULLIF(count(DISTINCT a.lead_id), 0), 2)", "ratio", "Average attempts for each attempted lead.", "attempts ÷ leads attempted", "— when nothing was attempted"),
    Metric("queued_calls", "callcenter", "Queued callers", "count(*)", "callers", "Queue entries (a transfer to another queue is a new entry).", "count of queue entries"),
    Metric("handled_calls", "callcenter", "Answered by an agent", "count(*) FILTER (WHERE e.status = 'assigned')", "callers", "Queue entries an agent accepted.", "entries with status assigned"),
    Metric("abandoned_calls", "callcenter", "Abandoned", "count(*) FILTER (WHERE e.status = 'abandoned')", "callers", "Callers who hung up while waiting.", "entries with status abandoned"),
    Metric("expired_calls", "callcenter", "Max wait / overflow", "count(*) FILTER (WHERE e.status IN ('expired', 'overflowed'))", "callers", "Callers released after max wait or moved to an overflow queue.", "entries expired or overflowed"),
    Metric("avg_wait_s", "callcenter", "Avg wait to answer", "round(avg(extract(epoch FROM e.assigned_at - e.entered_at)) FILTER (WHERE e.assigned_at IS NOT NULL))", "s", "Wait from entering the queue to an agent accepting.", "mean(assigned - entered) of answered entries", "— when nobody was answered"),
    Metric("answer_rate", "callcenter", "Answer rate", "round(100.0 * count(*) FILTER (WHERE e.status = 'assigned') / NULLIF(count(*) FILTER (WHERE e.status NOT IN ('waiting', 'offered')), 0), 1)", "%", "Share of finished queue entries answered by an agent.", "answered ÷ finished entries x 100 (waiting excluded)", "— when no entry finished"),
    Metric("followups_created", "followups", "Follow-ups created", "count(*)", "follow-ups", "Call follow-ups created.", "count of follow-ups"),
    Metric("followups_done", "followups", "Follow-ups done", "count(*) FILTER (WHERE f.status = 'done')", "follow-ups", "Follow-ups marked done.", "follow-ups with status done"),
    Metric("followups_overdue", "followups", "Follow-ups overdue", "count(*) FILTER (WHERE f.status = 'pending' AND f.follow_up_at < now())", "follow-ups", "Pending follow-ups past their time (as of now).", "pending with time in the past"),
    Metric("leads_created", "crm", "Leads created", "count(*)", "leads", "Leads created in the window.", "count of leads by creation time"),
    Metric("leads_converted", "crm", "Converted", "count(*) FILTER (WHERE l.status = 'converted')", "leads", "Leads created in the window that are now converted.", "leads with status converted"),
    Metric("conversion_rate", "crm", "Conversion rate", "round(100.0 * count(*) FILTER (WHERE l.status = 'converted') / NULLIF(count(*), 0), 1)", "%", "Share of leads created in the window that are converted now (cohort view).", "converted ÷ created x 100", "— when no lead was created"),
    Metric("leads_dnc", "crm", "Do not contact", "count(*) FILTER (WHERE l.do_not_contact)", "leads", "Leads created in the window marked do-not-contact.", "leads with do_not_contact"),
    Metric("analysis_runs", "intelligence", "Analysis runs", "count(*)", "jobs", "Call-analysis jobs (re-runs counted separately).", "count of jobs"),
    Metric("analysis_completed", "intelligence", "Analyses finished", "count(*) FILTER (WHERE j.status IN ('completed', 'review_required'))", "jobs", "Jobs that finished fully.", "jobs completed or awaiting review"),
    Metric("analysis_partial", "intelligence", "Partial analyses", "count(*) FILTER (WHERE j.status = 'partial')", "jobs", "Jobs that skipped a step (reason stored).", "jobs with status partial"),
    Metric("analysis_failed", "intelligence", "Failed analyses", "count(*) FILTER (WHERE j.status = 'failed')", "jobs", "Jobs that failed after retries.", "jobs with status failed"),
    Metric("reviews_submitted", "reviews", "Human reviews", "count(*) FILTER (WHERE r.status = 'submitted')", "reviews", "Submitted human quality reviews.", "reviews with status submitted"),
    Metric("avg_human_score", "reviews", "Avg human score", "round(avg(r.overall_score) FILTER (WHERE r.status = 'submitted'), 1)", "points", "Average final score of submitted reviews.", "mean of human scores", "— without submitted reviews"),
    Metric("avg_ai_draft", "reviews", "Avg AI draft (not final)", "round(avg(r.ai_overall), 1)", "points", "Average AI draft score; shown separately and never merged with human scores.", "mean of AI drafts", "— without AI drafts"),
    Metric("executions", "workflows", "Executions", "count(*)", "runs", "Workflow executions (test runs excluded).", "count of executions"),
    Metric("executions_completed", "workflows", "Completed", "count(*) FILTER (WHERE x.status = 'completed')", "runs", "Executions that reached an End step.", "executions completed"),
    Metric("executions_failed", "workflows", "Failed", "count(*) FILTER (WHERE x.status IN ('failed', 'dead_letter', 'timed_out'))", "runs", "Executions that failed, were dead-lettered or timed out.", "failed + dead_letter + timed_out"),
    Metric("executions_waiting", "workflows", "Waiting", "count(*) FILTER (WHERE x.status IN ('waiting', 'needs_approval', 'retrying', 'needs_attention'))", "runs", "Executions waiting (delay, approval, retry, attention).", "waiting statuses"),
    Metric("workflow_success_rate", "workflows", "Success rate", "round(100.0 * count(*) FILTER (WHERE x.status = 'completed') / NULLIF(count(*) FILTER (WHERE x.status IN ('completed', 'failed', 'dead_letter', 'timed_out', 'cancelled')), 0), 1)", "%", "Completed ÷ finished executions.", "completed ÷ finished x 100", "— when nothing finished"),
]}  # fmt: skip


def catalog(can_agent: bool) -> list[dict[str, Any]]:
    out = []
    for d in DOMAINS.values():
        out.append({"key": d.key, "label": d.label, "dimensions": [k for k in d.dims if can_agent or d.dims[k][1] != "user"],
                    "filters": [k for k in d.filters if can_agent or k != "agent"],
                    "metrics": [{k: getattr(m, k) for k in ("key", "label", "unit", "description", "formula", "nulls")} | {"version": VERSION}
                                for m in METRICS.values() if m.domain == d.key]})  # fmt: skip
    return out


@dataclass
class Window:
    start: datetime
    end: datetime
    tz: str

    @property
    def days(self) -> int:
        return max(1, round((self.end - self.start).total_seconds() / 86400))

    def previous(self) -> Window:
        span = self.end - self.start
        return Window(self.start - span, self.start, self.tz)


def window(days: int | None, date_from: date | None, date_to: date | None, tz: str) -> Window:
    try:
        z = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise AppError("Choose a valid time zone.", code="invalid_timezone") from None
    if date_from and date_to:
        if date_to < date_from or (date_to - date_from).days > MAX_DAYS:
            raise AppError(f"Choose a range of at most {MAX_DAYS} days.", code="invalid_range")
        start = datetime.combine(date_from, datetime.min.time(), z)
        end = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), z)
        return Window(start.astimezone(UTC), end.astimezone(UTC), tz)
    n = max(1, min(days or 30, MAX_DAYS))
    today = datetime.now(z).date()
    start = datetime.combine(today - timedelta(days=n - 1), datetime.min.time(), z)
    end = datetime.combine(today + timedelta(days=1), datetime.min.time(), z)
    return Window(start.astimezone(UTC), end.astimezone(UTC), tz)


def run(db: Session, tenant_id: uuid.UUID, domain: str, metric_keys: list[str], *, w: Window, dimension: str | None = None,
        filters: dict[str, str] | None = None, can_agent: bool = False, sort: str = "dim") -> list[dict[str, Any]]:  # fmt: skip
    d = DOMAINS.get(domain)
    if d is None:
        raise AppError("Unknown data domain.", code="invalid_report")
    ms = [METRICS[k] for k in metric_keys if k in METRICS and METRICS[k].domain == domain]
    if not ms or len(ms) != len(metric_keys):
        raise AppError("Choose metrics from this domain.", code="invalid_report")
    if len(ms) > 8:
        raise AppError("At most 8 metrics per report.", code="invalid_report")
    dim_sql = "'all'"
    if dimension:
        if dimension not in d.dims:
            raise AppError(
                "This breakdown is not available for this domain.", code="invalid_report"
            )
        if d.dims[dimension][1] == "user" and not can_agent:
            raise AppError(
                "Per-agent breakdowns need the analytics agent permission.",
                code="forbidden_dimension",
            )
        dim_sql = d.dims[dimension][0]
    params: dict[str, Any] = {"t": tenant_id, "s": w.start, "e": w.end, "tz": w.tz}
    where = [f"{d.tenant_col} = :t", f"{d.time_col} >= :s", f"{d.time_col} < :e", d.where]
    for i, (k, v) in enumerate((filters or {}).items()):
        col = d.filters.get(k)
        if col is None:
            raise AppError(f"Unknown filter {k!r} for this domain.", code="invalid_report")
        if k == "agent" and not can_agent:
            raise AppError(
                "Filtering by agent needs the analytics agent permission.",
                code="forbidden_dimension",
            )
        where.append(f"{col} = :f{i}")
        params[f"f{i}"] = str(v)[:80]
    cols = ", ".join(f"{m.sql} AS m{i}" for i, m in enumerate(ms))
    order = "1" if sort == "dim" else "2 DESC NULLS LAST"
    group = (
        f" GROUP BY 1 ORDER BY {order} LIMIT {MAX_ROWS}" if dimension else ""
    )  # totals: always exactly one row (0, not "no rows")
    sql = f"SELECT {dim_sql} AS dim, {cols} FROM {d.base} WHERE {' AND '.join(where)}{group}"  # noqa: S608 - allowlisted fragments only
    rows = db.execute(text(sql), params).all()
    return [
        {
            "dim": r[0],
            **{
                ms[i].key: (float(r[i + 1]) if r[i + 1] is not None else None)
                for i in range(len(ms))
            },
        }
        for r in rows
    ]


def labels(
    db: Session, tenant_id: uuid.UUID, domain: str, dimension: str | None, values: list[Any]
) -> dict[str, str]:
    """Readable names for id dimensions (users, campaigns, queues, …)."""
    if not dimension:
        return {}
    kind = DOMAINS[domain].dims[dimension][1]
    ids = [v for v in values if v and v != "none"]
    q = {"user": "SELECT id::text, full_name FROM users WHERE id::text = ANY(:i)",
         "campaign": "SELECT id::text, name FROM campaigns WHERE tenant_id = :t AND id::text = ANY(:i)",
         "queue": "SELECT id::text, name FROM callcenter_queues WHERE tenant_id = :t AND id::text = ANY(:i)",
         "workflow": "SELECT id::text, name FROM workflows WHERE tenant_id = :t AND id::text = ANY(:i)",
         "scorecard": "SELECT id::text, name FROM quality_scorecards WHERE tenant_id = :t AND id::text = ANY(:i)",
         "provider": "SELECT id::text, display_name FROM telephony_providers WHERE tenant_id = :t AND id::text = ANY(:i)",
         "agent_version": "SELECT v.id::text, a.name || ' v' || v.version_number FROM ai_agent_versions v JOIN ai_agents a ON a.id = v.agent_id WHERE v.tenant_id = :t AND v.id::text = ANY(:i)"}.get(kind)  # fmt: skip
    if not q or not ids:
        return {}
    try:
        return {r[0]: r[1] for r in db.execute(text(q), {"t": tenant_id, "i": ids}).all()}
    except Exception:  # a renamed source table must not break a report
        db.rollback()
        return {}
