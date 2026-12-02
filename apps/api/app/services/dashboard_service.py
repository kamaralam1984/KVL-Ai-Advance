"""Control Center aggregation (Phase 4). Every number here comes from a real,
tenant-scoped source; anything without a source yet is reported as
`unavailable` with the phase that delivers it — never a placeholder value.

Definitions live in docs/dashboard/metric-definitions.md (keep in sync).
"""

from __future__ import annotations

import smtplib
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.tenancy import TenantContext
from app.db.models import TenantAuditEvent, TenantInvitation, TenantMembership, User
from app.db.models_telephony import TelephonyCall, TelephonyProvider
from app.db.session import check_database
from app.services.telephony import circuit
from app.services.telephony.lifecycle import ACTIVE

RangeKey = Literal["today", "7d", "30d"]
RANGE_DAYS: Final[dict[str, int]] = {"today": 1, "7d": 7, "30d": 30}
METRIC_DEFINITIONS_VERSION: Final = "2026-11-30.1"
DB_DEGRADED_MS: Final = 250.0


# ---------------------------------------------------------------------------- periods


@dataclass(frozen=True)
class Period:
    range: str
    timezone: str
    start: datetime  # UTC, inclusive
    end: datetime  # UTC, exclusive ("now")
    previous_start: datetime
    previous_end: datetime
    granularity: Literal["hour", "day"]


def tenant_zone(ctx: TenantContext) -> ZoneInfo:
    try:
        return ZoneInfo(str(ctx.tenant.settings.get("timezone") or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def period_for(zone: ZoneInfo, range_key: str, now: datetime | None = None) -> Period:
    """Calendar-aligned window in the workspace time zone.

    `today` = local midnight → now; `7d`/`30d` = local midnight N-1 days ago → now.
    The previous window has the same length, immediately before (so "today" compares
    with yesterday up to the same time of day).
    """
    days = RANGE_DAYS[range_key]
    now_utc = (now or datetime.now(UTC)).astimezone(UTC)
    local_now = now_utc.astimezone(zone)
    local_start = (local_now - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start = local_start.astimezone(UTC)
    span = now_utc - start
    return Period(
        range=range_key,
        timezone=zone.key,
        start=start,
        end=now_utc,
        previous_start=start - span,
        previous_end=start,
        granularity="hour" if range_key == "today" else "day",
    )


# ---------------------------------------------------------------------------- KPIs

MetricStatus = Literal["ok", "unavailable", "restricted"]


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    status: MetricStatus
    definition: str
    source: str
    value: int | None = None
    previous_value: int | None = None
    unit: str = "count"
    available_in_phase: int | None = None


# Not tracked by any module yet: shown as unavailable with the reason, never estimated.
UNAVAILABLE: Final[tuple[tuple[str, str, str, int | None], ...]] = (
    (
        "appointments_booked",
        "Demos booked",
        "Not tracked yet: no module records booked appointments (CRM status 'appointment pending' "
        "is a plan, not a booking).",
        None,
    ),
    (
        "call_cost",
        "Call cost",
        "Not tracked yet: provider call prices are not imported (needs a Twilio price sync).",
        None,
    ),
)


def _count(db: Session, stmt: Any) -> int:
    return int(db.scalar(stmt) or 0)


CALLS_SRC: Final = "telephony_calls"


def _call_metrics(ctx: TenantContext, period: Period) -> list[Metric]:
    """Real call counts from telephony_calls (Phase 6). Blocked attempts never create rows."""
    d_init = "Outbound call attempts sent to a provider in the period (excludes blocked attempts)."
    d_conn = "Calls in the period that the provider reported as answered."
    if not ctx.can("telephony.calls.view"):
        return [
            Metric(
                "calls_initiated",
                "Calls",
                "restricted",
                "Requires permission to view calls.",
                CALLS_SRC,
            ),
            Metric(
                "calls_connected",
                "Connected",
                "restricted",
                "Requires permission to view calls.",
                CALLS_SRC,
            ),
        ]
    db, tid = ctx.db, ctx.tenant_id

    def initiated(start: datetime, end: datetime) -> int:
        return _count(
            db,
            select(func.count())
            .select_from(TelephonyCall)
            .where(
                TelephonyCall.tenant_id == tid,
                TelephonyCall.created_at >= start,
                TelephonyCall.created_at < end,
            ),
        )

    def connected(start: datetime, end: datetime) -> int:
        return _count(
            db,
            select(func.count())
            .select_from(TelephonyCall)
            .where(
                TelephonyCall.tenant_id == tid,
                TelephonyCall.created_at >= start,
                TelephonyCall.created_at < end,
                TelephonyCall.answered_at.is_not(None),
            ),
        )

    return [
        Metric(
            "calls_initiated",
            "Calls",
            "ok",
            d_init,
            CALLS_SRC,
            value=initiated(period.start, period.end),
            previous_value=initiated(period.previous_start, period.previous_end),
        ),
        Metric(
            "calls_connected",
            "Connected",
            "ok",
            d_conn,
            CALLS_SRC,
            value=connected(period.start, period.end),
            previous_value=connected(period.previous_start, period.previous_end),
        ),
    ]


def _interested_metric(ctx: TenantContext, period: Period) -> Metric:
    """Phase 15/20: call-center wrap-ups whose disposition category is 'interested'."""
    d = "Calls wrapped up by an agent with a disposition in the 'interested' category."
    src = "callcenter_wrapups"
    if not ctx.can("telephony.calls.view"):
        return Metric(
            "leads_interested",
            "Interested",
            "restricted",
            "Requires permission to view calls.",
            src,
        )

    def count(start: datetime, end: datetime) -> int:
        return _count(
            ctx.db,
            text(
                "SELECT count(*) FROM callcenter_wrapups w JOIN callcenter_disposition_codes c "
                "ON c.id = w.disposition_code_id AND c.tenant_id = w.tenant_id "
                "WHERE w.tenant_id = :t AND c.category = 'interested' "
                "AND w.completed_at >= :s AND w.completed_at < :e"
            ).bindparams(t=ctx.tenant_id, s=start, e=end),
        )

    return Metric(
        "leads_interested",
        "Interested",
        "ok",
        d,
        src,
        value=count(period.start, period.end),
        previous_value=count(period.previous_start, period.previous_end),
    )


def kpis(ctx: TenantContext, period: Period) -> list[Metric]:
    db, tid = ctx.db, ctx.tenant_id
    out: list[Metric] = [
        Metric(
            key=k,
            label=label,
            status="unavailable",
            definition=d,
            source="Not connected yet",
            available_in_phase=phase,
            unit="currency" if k == "call_cost" else "count",
        )
        for k, label, d, phase in UNAVAILABLE
    ]
    out[:0] = [*_call_metrics(ctx, period), _interested_metric(ctx, period)]

    def members_joined(start: datetime, end: datetime) -> int:
        return _count(
            db,
            select(func.count())
            .select_from(TenantMembership)
            .where(
                TenantMembership.tenant_id == tid,
                TenantMembership.status != "removed",
                TenantMembership.joined_at >= start,
                TenantMembership.joined_at < end,
            ),
        )

    def activity(start: datetime, end: datetime) -> int:
        return _count(
            db,
            select(func.count())
            .select_from(TenantAuditEvent)
            .where(
                TenantAuditEvent.tenant_id == tid,
                TenantAuditEvent.created_at >= start,
                TenantAuditEvent.created_at < end,
            ),
        )

    members_src = "tenant_memberships"
    if ctx.can("tenant.members.read"):
        active = _count(
            db,
            select(func.count())
            .select_from(TenantMembership)
            .where(TenantMembership.tenant_id == tid, TenantMembership.status == "active"),
        )
        out.append(
            Metric(
                "members_active",
                "Active members",
                "ok",
                "Members whose membership is active right now (point in time, not period-based).",
                members_src,
                value=active,
            )
        )
        out.append(
            Metric(
                "members_joined",
                "New members",
                "ok",
                "Current members whose joined date falls in the period.",
                members_src,
                value=members_joined(period.start, period.end),
                previous_value=members_joined(period.previous_start, period.previous_end),
            )
        )
    else:
        for key, label in (("members_active", "Active members"), ("members_joined", "New members")):
            out.append(
                Metric(
                    key, label, "restricted", "Requires permission to view members.", members_src
                )
            )

    if ctx.can("tenant.members.invite"):
        pending = _count(
            db,
            select(func.count())
            .select_from(TenantInvitation)
            .where(
                TenantInvitation.tenant_id == tid,
                TenantInvitation.status == "pending",
                TenantInvitation.expires_at > period.end,
            ),
        )
        out.append(
            Metric(
                "invitations_pending",
                "Pending invitations",
                "ok",
                "Invitations not yet accepted, revoked or expired (point in time).",
                "tenant_invitations",
                value=pending,
            )
        )
    else:
        out.append(
            Metric(
                "invitations_pending",
                "Pending invitations",
                "restricted",
                "Requires permission to invite members.",
                "tenant_invitations",
            )
        )

    if ctx.can("crm.leads.read"):
        from app.db.models_crm import Lead

        def leads_created(start: datetime, end: datetime) -> int:
            return _count(
                db,
                select(func.count())
                .select_from(Lead)
                .where(Lead.tenant_id == tid, Lead.created_at >= start, Lead.created_at < end),
            )

        active_leads = _count(
            db,
            select(func.count())
            .select_from(Lead)
            .where(Lead.tenant_id == tid, Lead.archived_at.is_(None)),
        )
        out.append(
            Metric(
                "leads_active",
                "Active leads",
                "ok",
                "Leads not archived right now (point in time).",
                "leads",
                value=active_leads,
            )
        )
        out.append(
            Metric(
                "leads_new",
                "New leads",
                "ok",
                "Leads created in the period (manual or import), including since-archived ones.",
                "leads",
                value=leads_created(period.start, period.end),
                previous_value=leads_created(period.previous_start, period.previous_end),
            )
        )

    out.append(
        Metric(
            "workspace_activity",
            "Workspace activity",
            "ok",
            "Audited workspace events (settings, membership, invitations) in the period.",
            "tenant_audit_events",
            value=activity(period.start, period.end),
            previous_value=activity(period.previous_start, period.previous_end),
        )
    )
    return out


# ---------------------------------------------------------------------------- chart


def activity_chart(ctx: TenantContext, period: Period) -> list[tuple[datetime, int]]:
    """Events per local hour/day, zero-filled, bucketed in the workspace time zone."""
    return _bucketed(ctx, period, "tenant_audit_events")


def calls_chart(ctx: TenantContext, period: Period) -> list[tuple[datetime, int]]:
    """Call attempts per local hour/day (telephony_calls)."""
    return _bucketed(ctx, period, "telephony_calls")


def _bucketed(
    ctx: TenantContext, period: Period, table: Literal["tenant_audit_events", "telephony_calls"]
) -> list[tuple[datetime, int]]:
    unit = period.granularity
    rows = ctx.db.execute(
        text(
            f"""
            SELECT date_trunc('{unit}', created_at AT TIME ZONE :tz) AS bucket, count(*) AS n
            FROM {table}
            WHERE tenant_id = :tid AND created_at >= :start AND created_at < :end
            GROUP BY bucket
            """  # noqa: S608 - unit and table are fixed literals
        ),
        {"tz": period.timezone, "tid": ctx.tenant_id, "start": period.start, "end": period.end},
    ).all()
    counts = {row[0].replace(tzinfo=None): int(row[1]) for row in rows}
    zone = ZoneInfo(period.timezone)
    local = period.start.astimezone(zone).replace(tzinfo=None)
    step = timedelta(hours=1) if unit == "hour" else timedelta(days=1)
    local_end = period.end.astimezone(zone).replace(tzinfo=None)
    buckets: list[tuple[datetime, int]] = []
    while local <= local_end:
        buckets.append((local.replace(tzinfo=zone).astimezone(UTC), counts.get(local, 0)))
        local += step
    return buckets


# ---------------------------------------------------------------------------- activity feed

PUBLIC_EVENTS: Final = frozenset(
    {
        "tenant.created",
        "tenant.updated",
        "tenant.suspended",
        "tenant.reactivated",
        "invitation.accepted",
        "member.left",
        "ownership.transferred",
    }
)
MEMBER_EVENTS: Final = frozenset(
    {"member.role_changed", "member.removed", "member.suspended", "member.reactivated"}
)


@dataclass(frozen=True)
class FeedItem:
    id: uuid.UUID
    created_at: datetime
    event_type: str
    title: str
    detail: str | None
    actor_name: str | None


def _title(
    event: TenantAuditEvent, actor: str, names: dict[uuid.UUID, str]
) -> tuple[str, str | None]:
    d = event.details or {}
    target_id = _uuid(d.get("user_id") or d.get("to_user_id"))
    target = names.get(target_id, "A member") if target_id else "A member"
    match event.event_type:
        case "tenant.created":
            return "Workspace created", str(d.get("name") or "") or None
        case "tenant.updated":
            changed = d.get("changed")
            fields = ", ".join(sorted(changed)) if isinstance(changed, dict) else None
            return "Workspace settings updated", f"Changed: {fields}" if fields else None
        case "tenant.suspended":
            return "Workspace suspended by KVL AI CALL", None
        case "tenant.reactivated":
            return "Workspace reactivated by KVL AI CALL", None
        case "invitation.accepted":
            return f"{actor} joined the workspace", f"Role: {d.get('role')}" if d.get(
                "role"
            ) else None
        case "member.left":
            return f"{actor} left the workspace", None
        case "ownership.transferred":
            return f"Ownership transferred to {target}", None
        case "member.role_changed":
            return f"{target}'s role changed", f"{d.get('from')} → {d.get('to')}"
        case "member.removed":
            return f"{target} was removed", None
        case "member.suspended":
            return f"{target} was suspended", None
        case "member.reactivated":
            return f"{target} was reactivated", None
    return event.event_type, None  # pragma: no cover - filtered by type


def _uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


def activity_feed(
    ctx: TenantContext, *, limit: int, before: datetime | None
) -> tuple[list[FeedItem], datetime | None]:
    allowed = PUBLIC_EVENTS | (MEMBER_EVENTS if ctx.can("tenant.members.read") else frozenset())
    stmt = (
        select(TenantAuditEvent)
        .where(
            TenantAuditEvent.tenant_id == ctx.tenant_id, TenantAuditEvent.event_type.in_(allowed)
        )
        .order_by(TenantAuditEvent.created_at.desc(), TenantAuditEvent.id.desc())
        .limit(limit + 1)
    )
    if before is not None:
        stmt = stmt.where(TenantAuditEvent.created_at < before)
    rows = list(ctx.db.scalars(stmt))
    page, more = rows[:limit], len(rows) > limit
    ids = {e.actor_user_id for e in page if e.actor_user_id}
    for e in page:
        target = _uuid((e.details or {}).get("user_id") or (e.details or {}).get("to_user_id"))
        if target:
            ids.add(target)
    names: dict[uuid.UUID, str] = {}
    if ids:
        names = {
            r[0]: r[1]
            for r in ctx.db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()
        }
    items = []
    for e in page:
        actor = names.get(e.actor_user_id, "Someone") if e.actor_user_id else "KVL AI CALL"
        title, detail = _title(e, actor, names)
        items.append(
            FeedItem(
                e.id,
                e.created_at,
                e.event_type,
                title,
                detail,
                names.get(e.actor_user_id) if e.actor_user_id else None,
            )
        )
    return items, (page[-1].created_at if more and page else None)


# ---------------------------------------------------------------------------- system health

HealthStatus = Literal["operational", "degraded", "offline", "not_configured", "unknown"]


@dataclass(frozen=True)
class HealthItem:
    key: str
    label: str
    status: HealthStatus
    detail: str
    source: str
    checked_at: datetime | None
    available_in_phase: int | None = None


WORKER_STALE: Final = timedelta(minutes=5)


def _provider_item(
    key: str, label: str, comp: dict[str, Any], what: str, now: datetime
) -> HealthItem:
    """One AI-engine component from the server's provider configuration (never assumed)."""
    source = "Server provider configuration and live checks"
    name = f"{comp['provider']} · {comp['model']}"
    if not comp["configured"]:
        return HealthItem(
            key,
            label,
            "not_configured",
            f"{what} provider key is not set on the server.",
            source,
            None,
        )
    if comp["verified"]:
        return HealthItem(
            key, label, "operational", f"{name} — verified by a recent live check.", source, now
        )
    return HealthItem(
        key,
        label,
        "unknown",
        f"{name} — key set, not verified yet. Run the live check on AI Call Machine.",
        source,
        now,
    )


def _worker_item(now: datetime) -> HealthItem:
    """Call queue & workers: the background worker's last heartbeat."""
    label, source = "Call queue & workers", "Background worker heartbeat"
    try:
        from app.db.session import get_engine

        with get_engine().connect() as conn:
            last = conn.execute(
                text("SELECT last_seen_at FROM ops_heartbeats WHERE component = 'worker'")
            ).scalar()
    except Exception:
        return HealthItem(
            "call_queue", label, "unknown", "Heartbeat could not be read.", source, now
        )
    if last is None:
        return HealthItem(
            "call_queue", label, "unknown", "No worker heartbeat recorded yet.", source, now
        )
    age = now - last
    if age > WORKER_STALE:
        return HealthItem(
            "call_queue",
            label,
            "offline",
            f"Worker silent for {int(age.total_seconds() // 60)} min.",
            source,
            now,
        )
    return HealthItem(
        "call_queue",
        label,
        "operational",
        f"Worker ticked {int(age.total_seconds())} s ago.",
        source,
        now,
    )


def engine_health(now: datetime) -> list[HealthItem]:
    """AI calling engine readiness from real configuration, live checks and the worker heartbeat."""
    from app.services.voice.runtime import engine_status, local_tts

    eleven = engine_status("elevenlabs")["components"]
    local = engine_status("kvl_local")["components"]["tts"]
    tts = eleven["tts"] if eleven["tts"]["configured"] or local_tts() is None else local
    stt_item = _provider_item(
        "speech_to_text", "Speech-to-text", eleven["stt"], "Speech-to-text", now
    )
    tts_item = _provider_item("text_to_speech", "Text-to-speech", tts, "Voice", now)
    llm_item = _provider_item(
        "ai_brain", "AI Brain (LLM + knowledge)", eleven["llm"], "AI model", now
    )
    parts = (stt_item, tts_item, llm_item)
    source = "Speech-to-text, AI model and voice readiness"
    if any(p.status == "not_configured" for p in parts):
        missing = ", ".join(p.label for p in parts if p.status == "not_configured")
        engine = HealthItem(
            "voice_engine", "Voice engine", "not_configured", f"Needs: {missing}.", source, None
        )
    elif all(p.status == "operational" for p in parts):
        engine = HealthItem(
            "voice_engine", "Voice engine", "operational", "All components verified.", source, now
        )
    else:
        engine = HealthItem(
            "voice_engine",
            "Voice engine",
            "unknown",
            "Keys set; run the live check on AI Call Machine.",
            source,
            now,
        )
    return [engine, stt_item, tts_item, llm_item, _worker_item(now)]


_smtp_cache: dict[str, tuple[float, HealthStatus, datetime]] = {}
_smtp_lock = threading.Lock()
SMTP_CACHE_S: Final = 60.0


def _email_health() -> HealthItem:
    settings = get_settings()
    now = datetime.now(UTC)
    label, source = "Email delivery", "SMTP connection check (cached 60 s)"
    if settings.email_backend == "disabled":
        return HealthItem(
            "email", label, "not_configured", "Email sending is disabled.", source, now
        )
    if settings.email_backend == "memory":
        return HealthItem(
            "email", label, "operational", "Test delivery backend.", "In-process", now
        )
    with _smtp_lock:
        cached = _smtp_cache.get("smtp")
        if cached and time.monotonic() - cached[0] < SMTP_CACHE_S:
            status, checked = cached[1], cached[2]
        else:
            status = "operational"
            try:
                cls = smtplib.SMTP_SSL if settings.smtp_security == "ssl" else smtplib.SMTP
                with cls(settings.smtp_host, settings.smtp_port, timeout=2) as smtp:
                    smtp.noop()
            except (OSError, smtplib.SMTPException):
                status = "offline"
            checked = now
            _smtp_cache["smtp"] = (time.monotonic(), status, checked)
    # Never expose host names or ports to tenants.
    detail = (
        "Verification and invitation emails can be sent."
        if status == "operational"
        else "Email server unreachable; emails may be delayed."
    )
    return HealthItem("email", label, status, detail, source, checked)


def system_health() -> list[HealthItem]:
    now = datetime.now(UTC)
    db = check_database()
    items = [
        HealthItem(
            "api",
            "Platform API",
            "operational",
            "Responding to requests.",
            "This API instance",
            now,
        )
    ]
    if not db.ok:
        items.append(
            HealthItem("database", "Database", "offline", "Unavailable.", "Connectivity check", now)
        )
        items.append(
            HealthItem(
                "data_isolation",
                "Workspace data isolation",
                "unknown",
                "Cannot verify while the database is unavailable.",
                "Database role check",
                now,
            )
        )
    else:
        latency = db.latency_ms or 0.0
        items.append(
            HealthItem(
                "database",
                "Database",
                "degraded" if latency > DB_DEGRADED_MS else "operational",
                f"Responding in {latency:.0f} ms.",
                "Connectivity check",
                now,
            )
        )
        items.append(
            HealthItem(
                "data_isolation",
                "Workspace data isolation",
                "operational" if db.rls_enforced else "degraded",
                "Row-level security enforced."
                if db.rls_enforced
                else "Database isolation is not enforced.",
                "Database role check",
                now,
            )
        )
    items.append(_email_health())
    items.extend(engine_health(now))
    return items


def telephony_health(ctx: TenantContext) -> HealthItem:
    """This workspace's provider state from stored test results (no live carrier call)."""
    label, source = "Telephony provider", "Provider connection tests and webhooks"
    providers = ctx.db.scalars(
        select(TelephonyProvider).where(
            TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.deleted_at.is_(None)
        )
    ).all()
    if not providers:
        return HealthItem(
            "telephony",
            label,
            "not_configured",
            "No telephony provider connected yet.",
            source,
            None,
        )
    active = [p for p in providers if p.enabled and p.status in ("connected", "degraded")]
    checked = max((p.last_test_at for p in providers if p.last_test_at), default=None)
    if not active:
        failing = any(p.status in ("error", "disconnected") for p in providers)
        return HealthItem(
            "telephony",
            label,
            "offline" if failing else "not_configured",
            "Provider connection failing; calls are blocked."
            if failing
            else "A provider is configured but not activated.",
            source,
            checked,
        )
    if any(p.status == "degraded" or circuit.is_open(p.id) for p in active):
        return HealthItem(
            "telephony",
            label,
            "degraded",
            "Provider errors detected; calls may fail.",
            source,
            checked,
        )
    return HealthItem(
        "telephony",
        label,
        "operational",
        f"{len(active)} active provider{'s' if len(active) != 1 else ''}.",
        source,
        checked,
    )


def live_calls(ctx: TenantContext, limit: int = 20) -> list[TelephonyCall]:
    """Non-terminal calls (real rows only), newest first."""
    return list(
        ctx.db.scalars(
            select(TelephonyCall)
            .where(
                TelephonyCall.tenant_id == ctx.tenant_id,
                TelephonyCall.normalized_status.in_(sorted(ACTIVE | {"unknown"})),
                TelephonyCall.created_at > datetime.now(UTC) - timedelta(hours=6),
            )
            .order_by(TelephonyCall.created_at.desc())
            .limit(limit)
        ).all()
    )


def overall_status(items: list[HealthItem]) -> HealthStatus:
    live = [i.status for i in items if i.status != "not_configured"]
    for status in ("offline", "degraded", "unknown"):
        if status in live:
            return status
    return "operational"
