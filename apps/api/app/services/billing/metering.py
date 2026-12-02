# ruff: noqa: E501
"""Usage metering (ADR-1901 §Metering).

Every meter is derived from an authoritative module record (a finished call, an ended AI
voice session, a completed analysis, a finished workflow run). ``reconcile`` copies those
records into the append-only ``billing_usage_events`` ledger with a deterministic
``event_key`` (meter + source id), so re-running it never double-counts. Invoices are
rated only from the ledger, after a final reconcile of the period.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.orm import Session

METERS: Final[dict[str, dict[str, Any]]] = {
    "call_minutes": {"label": "Call minutes", "unit": "minute",
                     "definition": "Each finished call with talk time, rounded up to the next whole minute (per call)."},
    "connected_calls": {"label": "Connected calls", "unit": "call", "definition": "Answered calls, counted when they finish (same period rule as call minutes)."},
    "ai_minutes": {"label": "AI voice minutes", "unit": "minute",
                   "definition": "Each ended AI voice session (live or test), rounded up to the next whole minute."},
    "ai_analyses": {"label": "AI call analyses", "unit": "analysis",
                    "definition": "Call-intelligence results produced by an AI model (rule-only results are free)."},
    "transcription_minutes": {"label": "Transcription minutes", "unit": "minute",
                              "definition": "Recordings transcribed by the speech-to-text provider, by call length, rounded up per call."},
    "workflow_executions": {"label": "Workflow runs", "unit": "execution",
                            "definition": "Finished live workflow runs (test runs are free)."},
}  # fmt: skip

# One SELECT per meter: (source_record_id, quantity, occurred_at, dimensions) for [start, end).
_SOURCES: Final[dict[str, tuple[str, str]]] = {
    "call_minutes": ("telephony", """
        SELECT id::text, CEIL(duration_seconds / 60.0), ended_at, jsonb_build_object('direction', direction, 'channel', channel)
          FROM telephony_calls WHERE tenant_id = :t AND ended_at >= :s AND ended_at < :e AND duration_seconds > 0"""),
    "connected_calls": ("telephony", """
        SELECT id::text, 1, ended_at, jsonb_build_object('direction', direction)
          FROM telephony_calls WHERE tenant_id = :t AND answered_at IS NOT NULL AND ended_at >= :s AND ended_at < :e"""),
    "ai_minutes": ("voice", """
        SELECT id::text, CEIL(EXTRACT(EPOCH FROM (ended_at - started_at)) / 60.0), ended_at, jsonb_build_object('environment', environment)
          FROM voice_sessions WHERE tenant_id = :t AND started_at IS NOT NULL AND ended_at >= :s AND ended_at < :e
           AND ended_at > started_at"""),
    "ai_analyses": ("intelligence", """
        SELECT id::text, 1, created_at, jsonb_build_object('result_type', result_type)
          FROM call_intelligence_results WHERE tenant_id = :t AND created_at >= :s AND created_at < :e
           AND model_provider IS NOT NULL AND status <> 'failed'"""),
    "transcription_minutes": ("intelligence", """
        SELECT tr.id::text, CEIL(COALESCE(c.duration_seconds, 0) / 60.0), tr.created_at, '{}'::jsonb
          FROM call_transcripts tr JOIN telephony_calls c ON c.id = tr.call_id AND c.tenant_id = tr.tenant_id
         WHERE tr.tenant_id = :t AND tr.source = 'recording_stt' AND tr.status <> 'failed'
           AND tr.created_at >= :s AND tr.created_at < :e AND c.duration_seconds > 0"""),
    "workflow_executions": ("workflows", """
        SELECT id::text, 1, finished_at, jsonb_build_object('status', status)
          FROM workflow_executions WHERE tenant_id = :t AND NOT is_test AND finished_at >= :s AND finished_at < :e"""),
}  # fmt: skip


def measure(db: Session, tenant_id: uuid.UUID, meter: str, start: datetime, end: datetime) -> float:
    """Authoritative live total straight from the source module (used for limit checks)."""
    _, sql = _SOURCES[meter]
    row = db.execute(
        text(f"SELECT COALESCE(SUM(q), 0) FROM ({sql}) AS u(id, q, at, dims)"),  # noqa: S608 (constant SQL)
        {"t": tenant_id, "s": start, "e": end},
    ).scalar()
    return float(row or 0)


def reconcile(
    db: Session,
    tenant_id: uuid.UUID,
    start: datetime,
    end: datetime,
    meters: list[str] | None = None,
) -> int:
    """Copy source records into the ledger idempotently. Returns new events written."""
    written = 0
    for meter in meters or list(_SOURCES):
        module, sql = _SOURCES[meter]
        res = db.execute(
            text(
                f"""INSERT INTO billing_usage_events (id, tenant_id, event_key, meter_key, source_module, source_record_id,
                        quantity, unit, dimensions, occurred_at)
                    SELECT gen_random_uuid(), :t, :m || ':' || u.id, :m, :mod, u.id, u.q, :unit, u.dims, u.at
                      FROM ({sql}) AS u(id, q, at, dims)
                    ON CONFLICT (tenant_id, event_key) DO NOTHING"""  # noqa: S608 (constant per-meter SQL)
            ),
            {
                "t": tenant_id,
                "s": start,
                "e": end,
                "m": meter,
                "mod": module,
                "unit": METERS[meter]["unit"],
            },
        )
        written += int(getattr(res, "rowcount", 0) or 0)
    return written


def ledger_totals(
    db: Session, tenant_id: uuid.UUID, start: datetime, end: datetime
) -> dict[str, float]:
    rows = db.execute(
        text("""SELECT meter_key, COALESCE(SUM(quantity), 0) FROM billing_usage_events
                 WHERE tenant_id = :t AND occurred_at >= :s AND occurred_at < :e GROUP BY meter_key"""),
        {"t": tenant_id, "s": start, "e": end},
    ).all()
    return {k: float(v) for k, v in rows}


def daily_trend(
    db: Session, tenant_id: uuid.UUID, meter: str, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    rows = db.execute(
        text("""SELECT date_trunc('day', occurred_at)::date, SUM(quantity) FROM billing_usage_events
                 WHERE tenant_id = :t AND meter_key = :m AND occurred_at >= :s AND occurred_at < :e GROUP BY 1 ORDER BY 1"""),
        {"t": tenant_id, "m": meter, "s": start, "e": end},
    ).all()
    return [{"day": d.isoformat(), "quantity": float(q)} for d, q in rows]


def recent_events(
    db: Session, tenant_id: uuid.UUID, meter: str, start: datetime, end: datetime, limit: int = 50
) -> list[dict[str, Any]]:
    rows = db.execute(
        text("""SELECT source_module, source_record_id, quantity, unit, dimensions, occurred_at, recorded_at FROM billing_usage_events
                 WHERE tenant_id = :t AND meter_key = :m AND occurred_at >= :s AND occurred_at < :e
                 ORDER BY occurred_at DESC LIMIT :l"""),
        {"t": tenant_id, "m": meter, "s": start, "e": end, "l": limit},
    ).all()
    return [{"source_module": r[0], "source_record_id": r[1], "quantity": float(r[2]), "unit": r[3], "dimensions": r[4],
             "occurred_at": r[5].isoformat(), "recorded_at": r[6].isoformat()} for r in rows]  # fmt: skip
