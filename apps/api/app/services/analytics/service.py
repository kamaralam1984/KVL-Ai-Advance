# ruff: noqa: E501, N812
"""Analytics & reports services (spec §7-§21). ADR-1801."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext, tenant_role_permissions
from app.db.models import TenantMembership, User
from app.db.models_analytics import (
    AnalyticsDataQualityIssue,
    AnalyticsExport,
    AnalyticsReportSchedule,
    AnalyticsSavedReport,
)
from app.db.session import set_rls_context
from app.services.analytics import metrics as M
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.analytics")
EXPORT_TTL: Final = timedelta(hours=24)
EXPORT_MAX_BYTES: Final = 5 * 1024 * 1024

TEMPLATES: Final[list[dict[str, Any]]] = [
    {"key": "daily_calls", "name": "Daily Call Summary", "domain": "calls", "metrics": ["calls_total", "calls_connected", "connection_rate", "avg_connected_s"], "dimension": "day"},
    {"key": "campaign_performance", "name": "Campaign Performance", "domain": "campaigns", "metrics": ["attempts", "attempt_leads", "attempts_connected", "attempts_per_lead"], "dimension": "campaign"},
    {"key": "ai_agent", "name": "AI Agent Performance", "domain": "ai", "metrics": ["ai_sessions", "ai_failed", "ai_error_rate", "ai_avg_duration_s"], "dimension": "agent_version"},
    {"key": "callcenter", "name": "Human Call Center Summary", "domain": "callcenter", "metrics": ["queued_calls", "handled_calls", "abandoned_calls", "avg_wait_s", "answer_rate"], "dimension": "queue"},
    {"key": "crm_funnel", "name": "CRM Funnel", "domain": "crm", "metrics": ["leads_created"], "dimension": "status"},
    {"key": "followups", "name": "Follow-up Tasks", "domain": "followups", "metrics": ["followups_created", "followups_done", "followups_overdue"], "dimension": "day"},
    {"key": "intelligence_review", "name": "Call Intelligence Review", "domain": "reviews", "metrics": ["reviews_submitted", "avg_human_score", "avg_ai_draft"], "dimension": "scorecard"},
    {"key": "workflow_health", "name": "Workflow Execution Health", "domain": "workflows", "metrics": ["executions", "executions_completed", "executions_failed", "workflow_success_rate"], "dimension": "workflow"},
    {"key": "provider_health", "name": "Provider/Telephony Health", "domain": "calls", "metrics": ["calls_total", "calls_connected", "connection_rate"], "dimension": "provider"},
    {"key": "operational", "name": "Operational Summary", "domain": "calls", "metrics": ["calls_total", "calls_ai", "calls_human", "talk_time_min"], "dimension": "day"},
]  # fmt: skip


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="analytics",
        details=details,
    )


def _tz(ctx: TenantContext, tz: str | None) -> str:
    return tz or (ctx.tenant.settings or {}).get("timezone") or "UTC"


def catalog(ctx: TenantContext) -> dict[str, Any]:
    ctx.require("analytics.view")
    return {
        "domains": M.catalog(ctx.can("analytics.view_agent")),
        "templates": TEMPLATES,
        "version": M.VERSION,
    }


# ------------------------------------------------------------------ reports


def run_report(
    ctx: TenantContext, definition: dict[str, Any], *, compare: bool = False
) -> dict[str, Any]:
    ctx.require("analytics.view")
    started = now()
    rng = definition.get("range") or {}
    w = M.window(
        rng.get("days"),
        _d(rng.get("from")),
        _d(rng.get("to")),
        _tz(ctx, definition.get("timezone")),
    )
    can_agent = ctx.can("analytics.view_agent")
    dim, flt, sort = (
        definition.get("dimension"),
        definition.get("filters") or {},
        definition.get("sort") or "dim",
    )
    domain, keys = definition["domain"], definition["metrics"]
    rows = M.run(
        ctx.db,
        ctx.tenant_id,
        domain,
        keys,
        w=w,
        dimension=dim,
        filters=flt,
        can_agent=can_agent,
        sort=sort,
    )
    prev = None
    if compare:
        prev_rows = M.run(
            ctx.db, ctx.tenant_id, domain, keys, w=w.previous(), filters=flt, can_agent=can_agent
        )
        prev = prev_rows[0] if prev_rows else None
    names = M.labels(
        ctx.db,
        ctx.tenant_id,
        definition["domain"],
        definition.get("dimension"),
        [r["dim"] for r in rows],
    )
    for r in rows:
        r["label"] = names.get(str(r["dim"]), r["dim"] if r["dim"] is not None else "—")
    defs = [
        {
            k: getattr(M.METRICS[m], k)
            for k in ("key", "label", "unit", "description", "formula", "nulls")
        }
        for m in definition["metrics"]
    ]
    return {"rows": rows, "previous": prev, "metrics": defs, "window": {"from": w.start, "to": w.end, "timezone": w.tz, "days": w.days},
            "computed_at": now(), "query_ms": int((now() - started).total_seconds() * 1000), "freshness": "live (computed from source tables at request time)",
            "metric_version": M.VERSION}  # fmt: skip


def _d(v: Any) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise AppError("Dates must be YYYY-MM-DD.", code="invalid_range") from None


def dashboard(
    ctx: TenantContext, days: int, tz: str | None, filters: dict[str, str]
) -> dict[str, Any]:
    ctx.require("analytics.view")
    base = {"range": {"days": days}, "timezone": tz}

    def rep(
        domain: str,
        ms: list[str],
        dim: str | None = None,
        compare: bool = False,
        flt: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return run_report(
            ctx,
            {**base, "domain": domain, "metrics": ms, "dimension": dim, "filters": flt or {}},
            compare=compare,
        )

    call_f = {k: v for k, v in filters.items() if k in ("direction", "channel", "provider")}
    kpi = rep(
        "calls",
        [
            "calls_total",
            "calls_connected",
            "connection_rate",
            "avg_connected_s",
            "talk_time_min",
            "unique_leads",
        ],
        compare=True,
        flt=call_f,
    )
    last_call = ctx.db.scalar(
        text("SELECT max(created_at) FROM telephony_calls WHERE tenant_id = :t"),
        {"t": ctx.tenant_id},
    )
    dq = int(ctx.db.scalar(select(func.count()).select_from(AnalyticsDataQualityIssue).where(AnalyticsDataQualityIssue.tenant_id == ctx.tenant_id,
                                                                                            AnalyticsDataQualityIssue.status == "open")) or 0)  # fmt: skip
    return {
        "kpis": kpi,
        "trend": rep("calls", ["calls_total", "calls_connected"], "day", flt=call_f),
        "outcomes": rep("calls", ["calls_total"], "disposition", flt=call_f),
        "ai_vs_human": rep("calls", ["calls_ai", "calls_human"], flt=call_f),
        "funnel": rep("crm", ["leads_created"], "status"),
        "crm": rep("crm", ["leads_created", "leads_converted", "conversion_rate"], compare=True),
        "callcenter": rep(
            "callcenter",
            ["queued_calls", "handled_calls", "abandoned_calls", "avg_wait_s", "answer_rate"],
            compare=True,
        ),
        "campaigns": rep(
            "campaigns", ["attempts", "attempt_leads", "attempts_connected"], compare=True
        ),
        "workflows": rep(
            "workflows",
            ["executions", "executions_completed", "executions_failed", "workflow_success_rate"],
            compare=True,
        ),
        "intelligence": rep(
            "intelligence",
            ["analysis_runs", "analysis_completed", "analysis_partial", "analysis_failed"],
        ),
        "reviews": rep("reviews", ["reviews_submitted", "avg_human_score", "avg_ai_draft"]),
        "freshness": {"last_call_at": last_call, "computed_at": now(), "mode": "live"},
        "data_quality_open": dq,
    }


# ------------------------------------------------------------------ saved reports


def _validate_def(ctx: TenantContext, d: dict[str, Any]) -> dict[str, Any]:
    clean = {"domain": d["domain"], "metrics": list(d["metrics"]), "dimension": d.get("dimension"), "filters": dict(d.get("filters") or {}),
             "range": dict(d.get("range") or {"days": 30}), "timezone": d.get("timezone"), "sort": d.get("sort") or "dim",
             "chart": d.get("chart") or "table"}  # fmt: skip
    run_report(ctx, clean)  # validates the combination (and permissions) against the registry
    return clean


def report_out(db: Session, r: AnalyticsSavedReport) -> dict[str, Any]:
    owner = (
        db.scalar(select(User.full_name).where(User.id == r.owner_user_id))
        if r.owner_user_id
        else None
    )
    return {"id": r.id, "name": r.name, "description": r.description, "folder": r.folder, "definition": r.definition, "visibility": r.visibility,
            "version": r.version, "owner": owner, "owner_user_id": r.owner_user_id, "updated_at": r.updated_at}  # fmt: skip


def _visible_reports(ctx: TenantContext) -> Any:
    return select(AnalyticsSavedReport).where(AnalyticsSavedReport.tenant_id == ctx.tenant_id, AnalyticsSavedReport.archived_at.is_(None),
                                              (AnalyticsSavedReport.visibility == "workspace") | (AnalyticsSavedReport.owner_user_id == ctx.user_id))  # fmt: skip


def list_reports(ctx: TenantContext) -> list[dict[str, Any]]:
    ctx.require("analytics.view")
    return [
        report_out(ctx.db, r)
        for r in ctx.db.scalars(
            _visible_reports(ctx).order_by(
                AnalyticsSavedReport.folder.nulls_last(), AnalyticsSavedReport.name
            )
        )
    ]


def _report(ctx: TenantContext, rid: uuid.UUID, *, edit: bool = False) -> AnalyticsSavedReport:
    r: AnalyticsSavedReport | None = ctx.db.scalar(
        _visible_reports(ctx).where(AnalyticsSavedReport.id == rid)
    )
    if r is None:
        raise NotFoundError("Report not found.", code="report_not_found")
    if edit and r.owner_user_id != ctx.user_id and not ctx.can("tenant.settings.manage"):
        raise ForbiddenError("Only the owner can change this report.", code="forbidden")
    return r


def save_report(ctx: TenantContext, rid: uuid.UUID | None, data: dict[str, Any]) -> dict[str, Any]:
    ctx.require("analytics.reports.manage")
    d = _validate_def(ctx, data["definition"])
    if rid:
        r = _report(ctx, rid, edit=True)
        r.version += 1
    else:
        r = AnalyticsSavedReport(
            tenant_id=ctx.tenant_id,
            owner_user_id=ctx.user_id,
            version=1,
            definition=d,
            name=data["name"],
        )
        ctx.db.add(r)
    r.name, r.description, r.folder = (
        data["name"].strip(),
        (data.get("description") or "").strip() or None,
        (data.get("folder") or "").strip() or None,
    )
    r.definition, r.visibility = d, data.get("visibility", "private")
    ctx.db.flush()
    _audit(
        ctx,
        "analytics.report_saved",
        report_id=str(r.id),
        version=r.version,
        visibility=r.visibility,
    )
    ctx.db.commit()
    return report_out(ctx.db, r)


def archive_report(ctx: TenantContext, rid: uuid.UUID) -> None:
    ctx.require("analytics.reports.manage")
    r = _report(ctx, rid, edit=True)
    r.archived_at = now()
    for s in ctx.db.scalars(
        select(AnalyticsReportSchedule).where(
            AnalyticsReportSchedule.tenant_id == ctx.tenant_id,
            AnalyticsReportSchedule.report_id == r.id,
        )
    ):
        s.enabled = False
    _audit(ctx, "analytics.report_archived", report_id=str(r.id))
    ctx.db.commit()


def run_saved(ctx: TenantContext, rid: uuid.UUID) -> dict[str, Any]:
    r = _report(ctx, rid)
    _audit(ctx, "analytics.report_viewed", report_id=str(r.id))
    ctx.db.commit()
    return {"report": report_out(ctx.db, r), "result": run_report(ctx, r.definition, compare=True)}


# ------------------------------------------------------------------ exports


def _rows_csv(res: dict[str, Any]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    keys = [m["key"] for m in res["metrics"]]
    w.writerow(["group", *[f"{m['label']} ({m['unit']})" for m in res["metrics"]]])
    for r in res["rows"]:
        label = str(r.get("label") or "")
        w.writerow(
            [
                ("'" + label) if label[:1] in "=+-@" else label,
                *["" if r[k] is None else r[k] for k in keys],
            ]
        )
    w.writerow([])
    w.writerow(
        [
            f"Window {res['window']['from']} to {res['window']['to']} ({res['window']['timezone']}); computed {res['computed_at']}"
        ]
    )
    return out.getvalue().encode()


def create_export(
    ctx: TenantContext, definition: dict[str, Any], fmt: str, report_id: uuid.UUID | None = None
) -> dict[str, Any]:
    ctx.require("analytics.export")
    from app.services.billing import entitlements as billing

    billing.require_feature(ctx.db, ctx.tenant_id, "analytics_export")
    d = _validate_def(ctx, definition)
    res = run_report(ctx, d)
    content = _rows_csv(res) if fmt == "csv" else json.dumps(res, default=str).encode()
    if len(content) > EXPORT_MAX_BYTES:
        raise AppError(
            "This export is too large; narrow the range or breakdown.", code="export_too_large"
        )
    token = secrets.token_urlsafe(24)
    ex = AnalyticsExport(tenant_id=ctx.tenant_id, requested_by=ctx.user_id, report_id=report_id, definition=d, format=fmt, status="ready",
                         row_count=len(res["rows"]), content=content, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=now() + EXPORT_TTL)  # fmt: skip
    ctx.db.add(ex)
    ctx.db.flush()
    _audit(
        ctx,
        "analytics.exported",
        export_id=str(ex.id),
        format=fmt,
        rows=ex.row_count,
        domain=d["domain"],
    )
    ctx.db.commit()
    return {
        "id": ex.id,
        "rows": ex.row_count,
        "expires_at": ex.expires_at,
        "url": f"/api/v1/tenants/{ctx.tenant_id}/analytics/exports/{ex.id}/download?token={token}",
    }


def download(ctx: TenantContext, export_id: uuid.UUID, token: str) -> tuple[bytes, str]:
    ctx.require("analytics.view")
    ex = ctx.db.scalar(
        select(AnalyticsExport).where(
            AnalyticsExport.tenant_id == ctx.tenant_id, AnalyticsExport.id == export_id
        )
    )
    if ex is None or ex.status != "ready" or ex.expires_at <= now() or ex.content is None:
        raise NotFoundError("This export expired or does not exist.", code="export_not_found")
    if not secrets.compare_digest(ex.token_hash, hashlib.sha256(token.encode()).hexdigest()):
        raise ForbiddenError("Invalid export link.", code="forbidden")
    if ex.requested_by != ctx.user_id and not ctx.can("analytics.export"):
        raise ForbiddenError("This export belongs to someone else.", code="forbidden")
    _audit(ctx, "analytics.export_downloaded", export_id=str(ex.id))
    ctx.db.commit()
    return ex.content, ("text/csv" if ex.format == "csv" else "application/json")


# ------------------------------------------------------------------ schedules


def save_schedule(ctx: TenantContext, rid: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
    from app.services.workflows import schedule as sched

    ctx.require("analytics.schedule")
    r = _report(ctx, rid)
    errs = sched.validate(data["schedule"])
    if errs:
        raise AppError(" ".join(errs), code="invalid_schedule")
    members = {
        str(u)
        for u in ctx.db.scalars(
            select(TenantMembership.user_id).where(
                TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.status == "active"
            )
        )
    }
    rec = [str(x) for x in data["recipients"]]
    if not rec or any(x not in members for x in rec):
        raise AppError(
            "Recipients must be active members of this workspace (external recipients are not allowed).",
            code="invalid_recipients",
        )
    if r.visibility == "private" and any(x != str(ctx.user_id) for x in rec):
        raise AppError(
            "Share the report with the workspace before sending it to others.",
            code="invalid_recipients",
        )
    from app.services.billing import entitlements as billing

    billing.require_feature(ctx.db, ctx.tenant_id, "analytics_export")
    s = AnalyticsReportSchedule(tenant_id=ctx.tenant_id, report_id=r.id, schedule=data["schedule"], recipients=rec, channel=data.get("channel", "in_app"),
                                next_run_at=sched.next_run(data["schedule"], now()), expires_at=data.get("expires_at"), enabled=True, created_by=ctx.user_id)  # fmt: skip
    ctx.db.add(s)
    ctx.db.flush()
    _audit(
        ctx,
        "analytics.schedule_created",
        schedule_id=str(s.id),
        report_id=str(r.id),
        recipients=len(rec),
    )
    ctx.db.commit()
    return schedule_out(s)


def schedule_out(s: AnalyticsReportSchedule) -> dict[str, Any]:
    return {"id": s.id, "report_id": s.report_id, "schedule": s.schedule, "recipients": s.recipients, "channel": s.channel, "next_run_at": s.next_run_at,
            "last_run_at": s.last_run_at, "last_status": s.last_status, "enabled": s.enabled}  # fmt: skip


def schedules(ctx: TenantContext) -> list[dict[str, Any]]:
    ctx.require("analytics.view")
    return [schedule_out(s) for s in ctx.db.scalars(select(AnalyticsReportSchedule).where(AnalyticsReportSchedule.tenant_id == ctx.tenant_id)
                                                     .order_by(AnalyticsReportSchedule.created_at.desc()))]  # fmt: skip


def disable_schedule(ctx: TenantContext, sid: uuid.UUID) -> None:
    ctx.require("analytics.schedule")
    s = ctx.db.scalar(
        select(AnalyticsReportSchedule).where(
            AnalyticsReportSchedule.tenant_id == ctx.tenant_id, AnalyticsReportSchedule.id == sid
        )
    )
    if s is None:
        raise NotFoundError("Schedule not found.", code="schedule_not_found")
    s.enabled = False
    _audit(ctx, "analytics.schedule_disabled", schedule_id=str(sid))
    ctx.db.commit()


# ------------------------------------------------------------------ data quality


CHECKS: Final = (
    ("duplicate_provider_call", "Duplicate provider call ids", "critical", "telephony", "calls_total",
     "SELECT count(*) FROM (SELECT provider_id, provider_call_id FROM telephony_calls WHERE tenant_id = :t AND provider_call_id IS NOT NULL GROUP BY 1, 2 HAVING count(*) > 1) x"),
    ("terminal_without_end", "Finished calls without an end time", "warning", "telephony", "avg_connected_s",
     "SELECT count(*) FROM telephony_calls WHERE tenant_id = :t AND normalized_status IN ('completed','busy','no_answer','failed','cancelled','rejected') AND ended_at IS NULL"),
    ("answered_without_duration", "Completed answered calls without a duration", "warning", "telephony", "talk_time_min",
     "SELECT count(*) FROM telephony_calls WHERE tenant_id = :t AND normalized_status = 'completed' AND answered_at IS NOT NULL AND duration_seconds IS NULL"),
    ("unknown_status", "Calls stuck in unknown state for over an hour", "warning", "telephony", "calls_total",
     "SELECT count(*) FROM telephony_calls WHERE tenant_id = :t AND normalized_status = 'unknown' AND created_at < now() - interval '1 hour'"),
    ("attempt_without_call", "Finished campaign attempts without a call record", "warning", "campaigns", "attempts",
     "SELECT count(*) FROM call_attempts WHERE tenant_id = :t AND telephony_call_id IS NULL AND status IN ('completed','no_answer','busy','failed') "),
    ("stuck_analysis", "Call analyses stuck past their lease", "warning", "intelligence", "analysis_runs",
     "SELECT count(*) FROM call_intelligence_jobs WHERE tenant_id = :t AND status IN ('processing','transcribing','analyzing') AND lease_expires_at < now() - interval '30 minutes'"),
    ("unprocessed_events", "Workflow events waiting over 10 minutes", "critical", "workflows", "executions",
     "SELECT count(*) FROM workflow_events WHERE tenant_id = :t AND status = 'received' AND received_at < now() - interval '10 minutes'"),
    ("unknown_disposition", "Outcomes with an unknown code", "info", "dialer", "calls_total",
     "SELECT count(*) FROM call_dispositions WHERE tenant_id = :t AND code NOT IN ('connected','no_answer','busy','failed','callback_requested','not_interested','qualified','unqualified','wrong_number','other')"),
)  # fmt: skip


def run_checks(db: Session, tenant_id: uuid.UUID) -> int:
    found = 0
    for key, title, sev, mod, metric, sql in CHECKS:
        try:
            with db.begin_nested():
                n = int(db.scalar(text(sql), {"t": tenant_id}) or 0)
        except Exception:
            logger.warning("dq_check_failed", extra={"check": key}, exc_info=True)
            continue
        issue = db.scalar(
            select(AnalyticsDataQualityIssue).where(
                AnalyticsDataQualityIssue.tenant_id == tenant_id,
                AnalyticsDataQualityIssue.check_key == key,
            )
        )
        if n:
            found += 1
            if issue is None:
                issue = AnalyticsDataQualityIssue(
                    tenant_id=tenant_id,
                    check_key=key,
                    title=title,
                    severity=sev,
                    source_module=mod,
                    affected_metric=metric,
                )
                db.add(issue)
            if issue.status == "resolved":
                issue.detected_at = now()
            issue.count, issue.status, issue.resolved_at = n, "open", None
            issue.details = {"last_checked_at": now().isoformat()}
        elif issue is not None and issue.status == "open":
            issue.status, issue.resolved_at, issue.count = "resolved", now(), 0
    return found


def data_quality(ctx: TenantContext, refresh: bool) -> dict[str, Any]:
    ctx.require("analytics.data_quality")
    if refresh:
        run_checks(ctx.db, ctx.tenant_id)
        _audit(ctx, "analytics.data_quality_checked")
        ctx.db.commit()
    rows = ctx.db.scalars(select(AnalyticsDataQualityIssue).where(AnalyticsDataQualityIssue.tenant_id == ctx.tenant_id)
                          .order_by(AnalyticsDataQualityIssue.status, AnalyticsDataQualityIssue.severity))  # fmt: skip
    return {"checks": [c[0] for c in CHECKS], "items": [{"id": i.id, "check": i.check_key, "title": i.title, "severity": i.severity, "source_module": i.source_module,
                                                        "affected_metric": i.affected_metric, "count": i.count, "status": i.status, "detected_at": i.detected_at,
                                                        "resolved_at": i.resolved_at} for i in rows]}  # fmt: skip


# ------------------------------------------------------------------ worker


def run_once(db_factory: Any) -> str | None:
    db = db_factory()
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_analytics_due_tenants()")).all()]
        db.commit()
        did = None
        for tid in tenants:
            try:
                set_rls_context(db, tenant_id=str(tid))
                n = deliver_due(db, tid)
                for ex in db.scalars(
                    select(AnalyticsExport).where(
                        AnalyticsExport.tenant_id == tid,
                        AnalyticsExport.status == "ready",
                        AnalyticsExport.expires_at <= now(),
                    )
                ):
                    ex.status, ex.content = "expired", None
                    n += 1
                db.commit()
                did = did or ("analytics" if n else None)
            except Exception:
                logger.exception("analytics_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
        return did
    finally:
        db.close()


def deliver_due(db: Session, tenant_id: uuid.UUID) -> int:
    """Re-check every recipient's access at delivery time; never send restricted content."""
    from app.db.models_workflows import UserNotification
    from app.services.workflows import schedule as sched

    n = 0
    for s in list(db.scalars(select(AnalyticsReportSchedule).where(AnalyticsReportSchedule.tenant_id == tenant_id, AnalyticsReportSchedule.enabled.is_(True),
                                                                   AnalyticsReportSchedule.next_run_at <= now()).with_for_update(skip_locked=True))):  # fmt: skip
        r = db.get(AnalyticsSavedReport, s.report_id)
        s.last_run_at = now()
        s.next_run_at = (
            None if s.schedule.get("kind") == "once" else sched.next_run(s.schedule, now())
        )
        if s.next_run_at is None or (s.expires_at and s.expires_at <= now()):
            s.enabled = False
        if r is None or r.archived_at is not None:
            s.enabled, s.last_status = False, "Report archived: schedule disabled."
            continue
        needs_agent = (r.definition.get("dimension") == "agent") or "agent" in (
            r.definition.get("filters") or {}
        )
        sent, skipped = 0, 0
        for uid in s.recipients:
            m = db.scalar(
                select(TenantMembership).where(
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.user_id == uuid.UUID(uid),
                    TenantMembership.status == "active",
                )
            )
            perms = tenant_role_permissions(db, m.role_id) if m else frozenset()
            if (
                "analytics.view" not in perms
                or (needs_agent and "analytics.view_agent" not in perms)
                or (r.visibility == "private" and m and m.user_id != r.owner_user_id)
            ):
                skipped += 1
                continue
            db.add(UserNotification(tenant_id=tenant_id, user_id=uuid.UUID(uid), title=f"Report ready: {r.name}",
                                    body=f"Scheduled delivery ({s.schedule.get('kind')}). Open it for the latest numbers.", link=f"/analytics?report={r.id}", source="analytics"))  # fmt: skip
            if s.channel == "email":
                from app.services.email import OutgoingEmail, send_email

                user = db.get(User, uuid.UUID(uid))
                if user is not None:
                    send_email(OutgoingEmail(to=user.email, subject=f"[KVL] Report ready: {r.name}", text="Your scheduled report is ready in KVL (Analytics).",
                                             html="<p>Your scheduled report is ready in KVL (Analytics).</p>", template="analytics_report"), uid)  # fmt: skip
            sent += 1
        s.last_status = (
            f"Delivered to {sent}; skipped {skipped} without access."
            if skipped
            else f"Delivered to {sent}."
        )
        record_tenant_event(db, tenant_id, "analytics.report_delivered", actor_user_id=None, resource_type="analytics",
                            details={"schedule_id": str(s.id), "sent": sent, "skipped": skipped})  # fmt: skip
        n += 1
    return n
