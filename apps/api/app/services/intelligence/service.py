# ruff: noqa: E501
"""Call intelligence read model and actions (spec §5, §6, §12-15, §18). ADR-1601.

Visibility: `intelligence.view_all` sees every analysable call; everyone else only calls
they handled (`initiated_by_user_id`). Transcripts additionally need
`intelligence.transcript.view`; original (unredacted) text needs
`intelligence.transcript.unredacted`, is only present when the tenant keeps it, and every
read of it is audited. Every metric states its window and definition; nothing is
estimated or extrapolated.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import Select, and_, exists, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings as get_app_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models import User
from app.db.models_callcenter import (
    CallCenterQueue,
    CallCenterQueueEntry,
    CallCenterRecording,
    CallCenterTeamMember,
    CallCenterWrapup,
)
from app.db.models_campaigns import Campaign
from app.db.models_crm import Lead
from app.db.models_dialer import CallDisposition
from app.db.models_execution import CallAttempt
from app.db.models_intelligence import (
    CATEGORY_TYPES,
    CallIntelligenceCategory,
    CallIntelligenceFeedback,
    CallIntelligenceJob,
    CallIntelligenceLabel,
    CallIntelligenceResult,
    CallQualityReview,
    CallQualityReviewItem,
    CallTranscript,
    QualityScorecard,
    QualityScorecardCriterion,
    TranscriptSegment,
)
from app.db.models_telephony import TelephonyCall
from app.services.intelligence import ai, pipeline, quality, redaction, taxonomy, transcripts
from app.services.telephony.adapters.twilio import mask_e164
from app.services.tenant_audit import record_tenant_event

PAGE_MAX: Final = 100
SEARCH_MAX: Final = 50


class ConflictError(AppError):
    status_code = 409


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="intelligence",
        details=details,
    )


def _visible(ctx: TenantContext, stmt: Select[Any]) -> Select[Any]:
    stmt = stmt.where(
        TelephonyCall.tenant_id == ctx.tenant_id,
        TelephonyCall.channel.in_(pipeline.ANALYSABLE_CHANNELS),
    )
    if not ctx.can("intelligence.view_all"):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id == ctx.user_id)
    return stmt


def _call(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    ctx.require("intelligence.view")
    call: TelephonyCall | None = ctx.db.scalar(
        _visible(ctx, select(TelephonyCall)).where(TelephonyCall.id == call_id)
    )
    if call is None:
        raise NotFoundError("Call not found.", code="call_not_found")
    return call


def _names(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    return (
        {
            r[0]: r[1]
            for r in db.execute(select(User.id, User.full_name).where(User.id.in_(clean))).all()
        }
        if clean
        else {}
    )


def _lead_name(lead: Lead | None) -> str | None:
    if lead is None:
        return None
    return (
        lead.display_name
        or " ".join(x for x in (lead.first_name, lead.last_name) if x)
        or lead.company_name
        or "Contact"
    )


def _window(days: int) -> datetime:
    return now() - timedelta(days=max(1, min(days, 365)))


# ------------------------------------------------------------------ settings


SETTINGS_FIELDS: Final = ("auto_process", "ai_enabled", "ai_model", "sentiment_enabled", "transcription_enabled", "redact_phone", "redact_email",
                          "redact_payment", "redact_gov_id", "custom_patterns", "store_original", "min_cohort", "retention_days")  # fmt: skip


def get_settings(ctx: TenantContext) -> dict[str, Any]:
    ctx.require("intelligence.view")
    s = pipeline.settings(ctx.db, ctx.tenant_id)
    ctx.db.commit()
    return {**{k: getattr(s, k) for k in (*SETTINGS_FIELDS, "version")}, "ai_configured": ai.configured(),
            "transcription_configured": get_app_settings().deepgram_api_key is not None,
            "processing_version": pipeline.PROCESSING_VERSION, "redaction_version": redaction.VERSION}  # fmt: skip


def update_settings(ctx: TenantContext, changes: dict[str, Any], version: int) -> dict[str, Any]:
    ctx.require("intelligence.settings.manage")
    s = pipeline.settings(ctx.db, ctx.tenant_id)
    if s.version != version:
        raise ConflictError(
            "Settings changed elsewhere. Reload and try again.", code="intelligence_conflict"
        )
    if "custom_patterns" in changes:
        for p in changes["custom_patterns"]:
            err = redaction.validate_custom(p["pattern"])
            if err:
                raise AppError(f"{p.get('label') or 'Pattern'}: {err}", code="invalid_pattern")
    for k in SETTINGS_FIELDS:
        if k in changes and changes[k] is not None:
            setattr(s, k, changes[k])
    s.version += 1
    s.updated_by = ctx.user_id
    _audit(ctx, "intelligence.settings.updated", fields=sorted(changes))
    ctx.db.commit()
    return get_settings(ctx)


# ------------------------------------------------------------------ overview


def overview(ctx: TenantContext, days: int = 30) -> dict[str, Any]:
    ctx.require("intelligence.view")
    since = _window(days)
    base = _visible(ctx, select(TelephonyCall.id)).where(TelephonyCall.normalized_status == "completed", TelephonyCall.ended_at >= since,
                                                         or_(TelephonyCall.answered_at.is_not(None), TelephonyCall.duration_seconds > 0))  # fmt: skip
    ids = base.subquery()
    eligible = int(ctx.db.scalar(select(func.count()).select_from(ids)) or 0)
    latest = (select(CallIntelligenceJob.call_id, CallIntelligenceJob.status, CallIntelligenceJob.completed_at, CallIntelligenceJob.created_at,
                     func.row_number().over(partition_by=CallIntelligenceJob.call_id, order_by=CallIntelligenceJob.created_at.desc()).label("rn"))
              .where(CallIntelligenceJob.tenant_id == ctx.tenant_id, CallIntelligenceJob.call_id.in_(select(ids.c.id))).subquery())  # fmt: skip
    status_counts: dict[str, int] = dict(
        ctx.db.execute(
            select(latest.c.status, func.count()).where(latest.c.rn == 1).group_by(latest.c.status)
        ).all()
    )
    processed = sum(
        v for k, v in status_counts.items() if k in ("completed", "partial", "review_required")
    )
    backlog = sum(
        v
        for k, v in status_counts.items()
        if k in ("pending", "queued", "processing", "transcribing", "analyzing")
    )
    summaries = int(ctx.db.scalar(select(func.count(func.distinct(CallIntelligenceResult.call_id))).where(
        CallIntelligenceResult.tenant_id == ctx.tenant_id, CallIntelligenceResult.result_type == "summary",
        CallIntelligenceResult.is_current.is_(True), CallIntelligenceResult.call_id.in_(select(ids.c.id)))) or 0)  # fmt: skip
    # Latency: call end → job completed, completed jobs only.
    lat = ctx.db.execute(text(
        "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s), percentile_cont(0.9) WITHIN GROUP (ORDER BY s), count(*) FROM ("
        " SELECT extract(epoch FROM j.completed_at - c.ended_at) AS s FROM call_intelligence_jobs j"
        " JOIN telephony_calls c ON c.tenant_id = j.tenant_id AND c.id = j.call_id"
        " WHERE j.tenant_id = :t AND j.completed_at IS NOT NULL AND j.status IN ('completed','partial','review_required')"
        " AND c.ended_at >= :since) x"), {"t": ctx.tenant_id, "since": since}).one()  # fmt: skip

    def label_counts(ctype: str) -> list[dict[str, Any]]:
        rows = ctx.db.execute(select(CallIntelligenceCategory.label, func.count(func.distinct(CallIntelligenceLabel.call_id)))
                              .join(CallIntelligenceCategory, and_(CallIntelligenceCategory.id == CallIntelligenceLabel.category_id,
                                                                   CallIntelligenceCategory.tenant_id == CallIntelligenceLabel.tenant_id))
                              .where(CallIntelligenceLabel.tenant_id == ctx.tenant_id, CallIntelligenceLabel.active.is_(True),
                                     CallIntelligenceLabel.review_status != "rejected", CallIntelligenceCategory.category_type == ctype,
                                     CallIntelligenceLabel.call_id.in_(select(ids.c.id)))
                              .group_by(CallIntelligenceCategory.label).order_by(func.count(func.distinct(CallIntelligenceLabel.call_id)).desc()).limit(8)).all()  # fmt: skip
        return [{"label": r[0], "calls": r[1]} for r in rows]

    dispositions = [{"code": c, "calls": n} for c, n in ctx.db.execute(select(CallDisposition.code, func.count()).where(
        CallDisposition.tenant_id == ctx.tenant_id, CallDisposition.call_id.in_(select(ids.c.id))).group_by(CallDisposition.code)
        .order_by(func.count().desc())).all()]  # fmt: skip
    reviews = list(ctx.db.execute(select(CallQualityReview.status, CallQualityReview.overall_score, CallQualityReview.ai_overall).where(
        CallQualityReview.tenant_id == ctx.tenant_id, CallQualityReview.call_id.in_(select(ids.c.id)))).all())  # fmt: skip

    def dist(vals: list[float]) -> list[dict[str, Any]]:
        buckets = [(0, 50), (50, 70), (70, 85), (85, 101)]
        return [
            {"range": f"{lo}-{min(hi, 100)}", "calls": sum(1 for v in vals if lo <= v < hi)}
            for lo, hi in buckets
        ]

    human = [float(r[1]) for r in reviews if r[0] == "submitted" and r[1] is not None]
    aiv = [float(r[2]) for r in reviews if r[2] is not None]
    ctx.db.commit()
    return {
        "window_days": days, "since": since,
        "eligible_calls": eligible, "processed_calls": processed, "backlog": backlog,
        "failed": status_counts.get("failed", 0), "transcription_pending": status_counts.get("transcription_pending", 0),
        "not_started": max(0, eligible - sum(status_counts.values())), "status_counts": status_counts,
        "summary_rate": round(100 * summaries / processed, 1) if processed else None,
        "latency_s": {"p50": round(lat[0], 1) if lat[0] is not None else None, "p90": round(lat[1], 1) if lat[1] is not None else None, "jobs": lat[2]},
        "quality_human": {"reviews": len(human), "distribution": dist(human), "mean": round(sum(human) / len(human), 1) if human else None},
        "quality_ai_drafts": {"drafts": len(aiv), "distribution": dist(aiv)},
        "review_required": sum(1 for r in reviews if r[0] in ("ai_draft", "in_review", "reopened")),
        "dispositions": dispositions, "topics": label_counts("topic"), "intents": label_counts("intent"), "objections": label_counts("objection"),
        "definitions": {
            "eligible_calls": "Completed, connected calls in the window you can see (dialer, call center, AI calls).",
            "processed_calls": "Eligible calls whose latest analysis finished (completed, partial or awaiting review).",
            "summary_rate": "Processed calls with an AI summary ÷ processed calls.",
            "latency_s": "Seconds from call end to analysis finished (completed jobs in the window).",
            "quality_human": "Submitted human reviews only. AI drafts are shown separately and never mixed in.",
        },
    }  # fmt: skip


# ------------------------------------------------------------------ explorer


def _score_expr() -> Any:
    return (select(func.coalesce(CallQualityReview.overall_score, CallQualityReview.ai_overall))
            .where(CallQualityReview.tenant_id == TelephonyCall.tenant_id, CallQualityReview.call_id == TelephonyCall.id)
            .order_by(CallQualityReview.submitted_at.desc().nulls_last()).limit(1).correlate(TelephonyCall).scalar_subquery())  # fmt: skip


def _job_status_expr() -> Any:
    return (select(CallIntelligenceJob.status).where(CallIntelligenceJob.tenant_id == TelephonyCall.tenant_id, CallIntelligenceJob.call_id == TelephonyCall.id)
            .order_by(CallIntelligenceJob.created_at.desc()).limit(1).correlate(TelephonyCall).scalar_subquery())  # fmt: skip


def explorer(
    ctx: TenantContext, f: dict[str, Any], *, offset: int = 0, limit: int = 25, sort: str = "recent"
) -> dict[str, Any]:
    ctx.require("intelligence.view")
    score = _score_expr().label("score")
    jstat = _job_status_expr().label("job_status")
    stmt = _visible(ctx, select(TelephonyCall, score, jstat)).where(
        TelephonyCall.normalized_status.in_(
            ("completed", "failed", "busy", "no_answer", "cancelled", "rejected")
        )
    )
    if f.get("date_from"):
        stmt = stmt.where(TelephonyCall.ended_at >= f["date_from"])
    if f.get("date_to"):
        stmt = stmt.where(TelephonyCall.ended_at < f["date_to"])
    if f.get("agent_id"):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id == f["agent_id"])
    if f.get("team_id"):
        stmt = stmt.where(TelephonyCall.initiated_by_user_id.in_(select(CallCenterTeamMember.user_id).where(
            CallCenterTeamMember.tenant_id == ctx.tenant_id, CallCenterTeamMember.team_id == f["team_id"])))  # fmt: skip
    if f.get("campaign_id"):
        stmt = stmt.where(TelephonyCall.id.in_(select(CallAttempt.telephony_call_id).where(CallAttempt.tenant_id == ctx.tenant_id,
                                                                                           CallAttempt.campaign_id == f["campaign_id"])))  # fmt: skip
    for k, col in (
        ("direction", TelephonyCall.direction),
        ("status", TelephonyCall.normalized_status),
        ("channel", TelephonyCall.channel),
    ):
        if f.get(k):
            stmt = stmt.where(col == f[k])
    if f.get("min_duration") is not None:
        stmt = stmt.where(TelephonyCall.duration_seconds >= f["min_duration"])
    if f.get("max_duration") is not None:
        stmt = stmt.where(TelephonyCall.duration_seconds <= f["max_duration"])
    if f.get("disposition"):
        stmt = stmt.where(exists().where(CallDisposition.tenant_id == TelephonyCall.tenant_id, CallDisposition.call_id == TelephonyCall.id,
                                         CallDisposition.code == f["disposition"]))  # fmt: skip
    if f.get("category_id"):
        stmt = stmt.where(exists().where(CallIntelligenceLabel.tenant_id == TelephonyCall.tenant_id, CallIntelligenceLabel.call_id == TelephonyCall.id,
                                         CallIntelligenceLabel.category_id == f["category_id"], CallIntelligenceLabel.active.is_(True),
                                         CallIntelligenceLabel.review_status != "rejected"))  # fmt: skip
    if f.get("signal"):
        stmt = stmt.where(exists().where(CallIntelligenceResult.tenant_id == TelephonyCall.tenant_id, CallIntelligenceResult.call_id == TelephonyCall.id,
                                         CallIntelligenceResult.result_type == "signals", CallIntelligenceResult.is_current.is_(True),
                                         CallIntelligenceResult.result_json["overall"].astext == f["signal"]))  # fmt: skip
    if f.get("processing"):
        stmt = (
            stmt.where(jstat == f["processing"])
            if f["processing"] != "none"
            else stmt.where(jstat.is_(None))
        )
    if f.get("review"):
        stmt = stmt.where(exists().where(CallQualityReview.tenant_id == TelephonyCall.tenant_id, CallQualityReview.call_id == TelephonyCall.id,
                                         CallQualityReview.status == f["review"]))  # fmt: skip
    if f.get("score_min") is not None:
        stmt = stmt.where(score >= f["score_min"])
    if f.get("score_max") is not None:
        stmt = stmt.where(score <= f["score_max"])
    if f.get("contact"):
        if not ctx.can("crm.leads.read"):
            raise ForbiddenError("Searching by contact needs CRM access.", code="forbidden")
        q = f"%{f['contact'].strip()[:80]}%"
        stmt = stmt.where(TelephonyCall.contact_id.in_(select(Lead.id).where(Lead.tenant_id == ctx.tenant_id, or_(
            Lead.display_name.ilike(q), Lead.first_name.ilike(q), Lead.last_name.ilike(q), Lead.phone_e164.ilike(q)))))  # fmt: skip
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    order = {"recent": (TelephonyCall.ended_at.desc().nulls_last(), TelephonyCall.id),
             "duration": (TelephonyCall.duration_seconds.desc().nulls_last(), TelephonyCall.id),
             "score_low": (score.asc().nulls_last(), TelephonyCall.id)}.get(sort, (TelephonyCall.ended_at.desc().nulls_last(), TelephonyCall.id))  # fmt: skip
    rows = ctx.db.execute(
        stmt.order_by(*order).offset(max(0, offset)).limit(min(limit, PAGE_MAX))
    ).all()
    calls = [r[0] for r in rows]
    cids = [c.id for c in calls]
    names = _names(ctx.db, {c.initiated_by_user_id for c in calls})
    leads = {
        lead.id: lead
        for lead in ctx.db.scalars(
            select(Lead).where(
                Lead.tenant_id == ctx.tenant_id,
                Lead.id.in_([c.contact_id for c in calls if c.contact_id]),
            )
        )
    }
    disp = dict(
        ctx.db.execute(
            select(CallDisposition.call_id, CallDisposition.code).where(
                CallDisposition.tenant_id == ctx.tenant_id, CallDisposition.call_id.in_(cids)
            )
        ).all()
    )
    labels: dict[uuid.UUID, list[str]] = {}
    for cid, lbl in ctx.db.execute(select(CallIntelligenceLabel.call_id, CallIntelligenceCategory.label).join(
            CallIntelligenceCategory, CallIntelligenceCategory.id == CallIntelligenceLabel.category_id).where(
            CallIntelligenceLabel.tenant_id == ctx.tenant_id, CallIntelligenceLabel.call_id.in_(cids), CallIntelligenceLabel.active.is_(True),
            CallIntelligenceLabel.review_status != "rejected")).all():  # fmt: skip
        if lbl not in labels.setdefault(cid, []):
            labels[cid].append(lbl)
    signals: dict[uuid.UUID, str] = dict(ctx.db.execute(select(CallIntelligenceResult.call_id, CallIntelligenceResult.result_json["overall"].astext).where(
        CallIntelligenceResult.tenant_id == ctx.tenant_id, CallIntelligenceResult.call_id.in_(cids), CallIntelligenceResult.result_type == "signals",
        CallIntelligenceResult.is_current.is_(True))).all())  # fmt: skip
    can_contact = ctx.can("crm.leads.read")
    items = [{"call_id": c.id, "ended_at": c.ended_at, "direction": c.direction, "channel": c.channel, "status": c.normalized_status,
              "duration_seconds": c.duration_seconds, "agent": "AI agent" if c.channel == "ai_voice" else names.get(c.initiated_by_user_id),
              "contact": _lead_name(leads.get(c.contact_id)) if can_contact and c.contact_id else None,
              "number": mask_e164(c.from_e164 if c.direction == "inbound" else c.destination),
              "disposition": disp.get(c.id), "processing": r[2], "score": float(r[1]) if r[1] is not None else None,
              "labels": labels.get(c.id, [])[:5], "signal": signals.get(c.id)} for c, r in zip(calls, rows, strict=True)]  # fmt: skip
    return {"items": items, "total": total, "offset": offset, "limit": min(limit, PAGE_MAX)}


# ------------------------------------------------------------------ call detail


def _current(
    db: Session, tid: uuid.UUID, cid: uuid.UUID, rtype: str
) -> CallIntelligenceResult | None:
    return db.scalar(select(CallIntelligenceResult).where(CallIntelligenceResult.tenant_id == tid, CallIntelligenceResult.call_id == cid,
                                                          CallIntelligenceResult.result_type == rtype, CallIntelligenceResult.is_current.is_(True)))  # fmt: skip


def _result_out(r: CallIntelligenceResult | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {"id": r.id, "version": r.result_version, "status": r.status, "model": r.model_name, "configuration_version": r.configuration_version,
            "created_at": r.created_at, "data": {k: v for k, v in r.result_json.items() if k != "usage"}, "evidence": r.evidence_refs}  # fmt: skip


def detail(ctx: TenantContext, call_id: uuid.UUID) -> dict[str, Any]:
    call = _call(ctx, call_id)
    db, tid = ctx.db, ctx.tenant_id
    job = db.scalar(select(CallIntelligenceJob).where(CallIntelligenceJob.tenant_id == tid, CallIntelligenceJob.call_id == call.id)
                    .order_by(CallIntelligenceJob.created_at.desc()).limit(1))  # fmt: skip
    t = transcripts.current(db, tid, call.id)
    entry = db.scalar(select(CallCenterQueueEntry).where(CallCenterQueueEntry.tenant_id == tid, CallCenterQueueEntry.call_id == call.id)
                      .order_by(CallCenterQueueEntry.created_at.desc()).limit(1))  # fmt: skip
    queue = db.get(CallCenterQueue, entry.queue_id) if entry else None
    attempt = db.scalar(
        select(CallAttempt)
        .where(CallAttempt.tenant_id == tid, CallAttempt.telephony_call_id == call.id)
        .limit(1)
    )
    campaign = db.get(Campaign, attempt.campaign_id) if attempt else None
    disp = db.scalar(
        select(CallDisposition).where(
            CallDisposition.tenant_id == tid, CallDisposition.call_id == call.id
        )
    )
    wrap = db.scalar(
        select(CallCenterWrapup).where(
            CallCenterWrapup.tenant_id == tid, CallCenterWrapup.call_id == call.id
        )
    )
    lead = db.get(Lead, call.contact_id) if call.contact_id and ctx.can("crm.leads.read") else None
    names = _names(db, {call.initiated_by_user_id})
    labels = db.execute(select(CallIntelligenceLabel, CallIntelligenceCategory).join(CallIntelligenceCategory, CallIntelligenceCategory.id == CallIntelligenceLabel.category_id)
                        .where(CallIntelligenceLabel.tenant_id == tid, CallIntelligenceLabel.call_id == call.id, CallIntelligenceLabel.active.is_(True))
                        .order_by(CallIntelligenceCategory.category_type, CallIntelligenceCategory.label)).all()  # fmt: skip
    reviews = []
    for rv in db.scalars(
        select(CallQualityReview).where(
            CallQualityReview.tenant_id == tid, CallQualityReview.call_id == call.id
        )
    ):
        reviews.append(review_out(db, rv))
    fb = db.scalars(select(CallIntelligenceFeedback).where(CallIntelligenceFeedback.tenant_id == tid, CallIntelligenceFeedback.call_id == call.id)
                    .order_by(CallIntelligenceFeedback.created_at.desc()).limit(50))  # fmt: skip
    fb_list = list(fb)
    fnames = _names(db, {f.reviewer_user_id for f in fb_list})
    summary = _current(db, tid, call.id, "summary")
    correction = next(
        (
            f
            for f in fb_list
            if f.feedback_type == "summary_correction"
            and f.result_id == (summary.id if summary else None)
        ),
        None,
    )
    recordings = int(db.scalar(select(func.count()).select_from(CallCenterRecording).where(
        CallCenterRecording.tenant_id == tid, CallCenterRecording.call_id == call.id, CallCenterRecording.status == "completed")) or 0)  # fmt: skip
    ctx.db.commit()
    return {
        "call": {"id": call.id, "direction": call.direction, "channel": call.channel, "status": call.normalized_status,
                 "started_at": call.answered_at or call.start_requested_at, "ended_at": call.ended_at, "duration_seconds": call.duration_seconds,
                 "agent": "AI agent" if call.channel == "ai_voice" else names.get(call.initiated_by_user_id) if call.initiated_by_user_id else None,
                 "agent_user_id": call.initiated_by_user_id, "number": mask_e164(call.from_e164 if call.direction == "inbound" else call.destination),
                 "queue": queue.name if queue else None, "campaign": {"id": campaign.id, "name": campaign.name} if campaign else None,
                 "disposition": disp.code if disp else None, "wrap_up_notes": redaction.redact(wrap.notes, redaction.Policy()).text if wrap and wrap.notes else None,
                 "recordings": recordings},
        "contact": {"id": lead.id, "name": _lead_name(lead), "status": lead.status, "do_not_contact": lead.do_not_contact} if lead else None,
        "job": job_out(job) if job else None,
        "transcript": {"id": t.id, "source": t.source, "version": t.version, "language": t.language, "status": t.status, "provider": t.provider,
                       "metadata": t.transcript_metadata, "redaction_version": t.redaction_version,
                       "available": ctx.can("intelligence.transcript.view")} if t else None,
        "summary": _result_out(summary),
        "summary_correction": {"text": correction.corrected_value, "by": fnames.get(correction.reviewer_user_id) if correction.reviewer_user_id else None, "at": correction.created_at,
                               "reason": correction.reason} if correction else None,
        "signals": _result_out(_current(db, tid, call.id, "signals")),
        "labels": [{"id": lb.id, "category_id": cat.id, "type": cat.category_type, "code": cat.code, "label": cat.label, "source": lb.source,
                    "evidence": lb.evidence_refs, "confidence": lb.confidence_metadata, "review_status": lb.review_status} for lb, cat in labels],
        "reviews": reviews,
        "feedback": [{"id": f.id, "type": f.feedback_type, "original": f.original_value, "corrected": f.corrected_value, "reason": f.reason,
                      "by": fnames.get(f.reviewer_user_id) if f.reviewer_user_id else None, "at": f.created_at, "model": f.model_name} for f in fb_list],
        "permissions": {"process": ctx.can("intelligence.process"), "review": ctx.can("intelligence.review"),
                        "transcript": ctx.can("intelligence.transcript.view"), "unredacted": ctx.can("intelligence.transcript.unredacted")},
    }  # fmt: skip


def job_out(j: CallIntelligenceJob) -> dict[str, Any]:
    return {"id": j.id, "status": j.status, "stage": j.stage, "job_type": j.job_type, "attempts": j.attempt_count, "max_attempts": j.max_attempts,
            "error_code": j.error_code, "error": j.error_message_safe, "stage_log": j.stage_log, "created_at": j.created_at,
            "started_at": j.started_at, "completed_at": j.completed_at, "processing_version": j.processing_version, "call_id": j.call_id}  # fmt: skip


def transcript(
    ctx: TenantContext, call_id: uuid.UUID, *, unredacted: bool = False
) -> dict[str, Any]:
    call = _call(ctx, call_id)
    ctx.require("intelligence.transcript.view")
    if unredacted:
        ctx.require("intelligence.transcript.unredacted")
    t = transcripts.current(ctx.db, ctx.tenant_id, call.id)
    if t is None:
        raise NotFoundError("This call has no transcript yet.", code="transcript_not_found")
    segs = transcripts.segments(ctx.db, t)
    if unredacted:
        _audit(
            ctx,
            "intelligence.transcript.unredacted_viewed",
            call_id=str(call.id),
            transcript_id=str(t.id),
        )
        ctx.db.commit()
    return {"id": t.id, "version": t.version, "source": t.source, "unredacted": unredacted and any(s.original_text for s in segs),
            "segments": [{"id": s.id, "index": s.segment_index, "speaker": s.speaker_label, "start_ms": s.start_ms, "end_ms": s.end_ms,
                          "text": (s.original_text or s.redacted_text) if unredacted else s.redacted_text,
                          "confidence": s.segment_metadata.get("confidence")} for s in segs]}  # fmt: skip


# ------------------------------------------------------------------ processing


def process(
    ctx: TenantContext, call_id: uuid.UUID, *, reprocess: bool, retranscribe: bool, key: str
) -> dict[str, Any]:
    ctx.require("intelligence.process")
    call = _call(ctx, call_id)
    why = pipeline.ineligible(call)
    if why:
        raise AppError(why, code="intelligence_not_eligible")
    job_type = "retranscribe" if retranscribe else "reprocess" if reprocess else "process"
    job, created = pipeline.enqueue(
        ctx.db, call, job_type=job_type, key=f"{ctx.user_id}:{key}", requested_by=ctx.user_id
    )
    if created:
        _audit(ctx, "intelligence.processing.requested", call_id=str(call.id), job_type=job_type)
    ctx.db.commit()
    return {"job": job_out(job), "created": created}


def jobs(ctx: TenantContext, status: str | None, offset: int, limit: int) -> dict[str, Any]:
    ctx.require("intelligence.process")
    stmt = select(CallIntelligenceJob).where(CallIntelligenceJob.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(CallIntelligenceJob.status == status)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(CallIntelligenceJob.created_at.desc())
            .offset(offset)
            .limit(min(limit, PAGE_MAX))
        )
    )
    return {"items": [job_out(j) for j in rows]}


def cancel_job(ctx: TenantContext, job_id: uuid.UUID) -> dict[str, Any]:
    ctx.require("intelligence.process")
    j = ctx.db.scalar(
        select(CallIntelligenceJob)
        .where(CallIntelligenceJob.tenant_id == ctx.tenant_id, CallIntelligenceJob.id == job_id)
        .with_for_update()
    )
    if j is None:
        raise NotFoundError("Job not found.", code="job_not_found")
    if j.status not in ("pending", "queued"):
        raise ConflictError(
            "Only a job that has not started can be cancelled.", code="intelligence_job_running"
        )
    j.status, j.completed_at = "cancelled", now()
    _audit(ctx, "intelligence.processing.cancelled", job_id=str(j.id))
    ctx.db.commit()
    return job_out(j)


def upload_transcript(
    ctx: TenantContext,
    call_id: uuid.UUID,
    text_body: str | None,
    items: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    ctx.require("intelligence.process")
    call = _call(ctx, call_id)
    raw = transcripts.parse_upload(text_body, items)
    if not raw:
        raise AppError("The transcript is empty.", code="invalid_transcript")
    s = pipeline.settings(ctx.db, ctx.tenant_id)
    t = transcripts.store(ctx.db, call, s, source="upload", raw=raw, language=None, provider="upload", provider_ref=None,
                          meta={"speaker_attribution": "as uploaded"}, created_by=ctx.user_id)  # fmt: skip
    _audit(ctx, "intelligence.transcript.uploaded", call_id=str(call.id), segments=len(raw))
    job, _ = pipeline.enqueue(
        ctx.db, call, job_type="reprocess", key=f"upload:{t.id}", requested_by=ctx.user_id
    )
    ctx.db.commit()
    return {"transcript_id": t.id, "version": t.version, "job": job_out(job)}


def delete_call_data(ctx: TenantContext, call_id: uuid.UUID) -> None:
    ctx.require("intelligence.settings.manage")
    call = _call(ctx, call_id)
    pipeline.delete_call_data(ctx.db, ctx.tenant_id, call.id)
    _audit(ctx, "intelligence.data.deleted", call_id=str(call.id))
    ctx.db.commit()


# ------------------------------------------------------------------ search


def search(
    ctx: TenantContext,
    q: str,
    *,
    phrase: bool = False,
    in_transcripts: bool = True,
    offset: int = 0,
    limit: int = 20,
) -> dict[str, Any]:
    ctx.require("intelligence.view")
    q = " ".join((q or "").split())[:200]
    if len(q) < 2:
        raise AppError("Type at least 2 characters.", code="invalid_search")
    started = datetime.now(UTC)
    fn = "phraseto_tsquery" if phrase else "websearch_to_tsquery"
    tsq = func.__getattr__(fn)("simple", q)
    vis = _visible(ctx, select(TelephonyCall.id)).subquery()
    hits: list[dict[str, Any]] = []
    if in_transcripts and ctx.can("intelligence.transcript.view"):
        rows = ctx.db.execute(
            select(CallTranscript.call_id, TranscriptSegment.id, TranscriptSegment.segment_index, TranscriptSegment.speaker_label,
                   func.ts_headline("simple", TranscriptSegment.redacted_text, tsq, "StartSel=<<, StopSel=>>, MaxFragments=1, MaxWords=24, MinWords=8"),
                   func.ts_rank(TranscriptSegment.search, tsq))
            .join(CallTranscript, and_(CallTranscript.id == TranscriptSegment.transcript_id, CallTranscript.tenant_id == TranscriptSegment.tenant_id))
            .where(TranscriptSegment.tenant_id == ctx.tenant_id, CallTranscript.is_current.is_(True), TranscriptSegment.search.op("@@")(tsq),
                   CallTranscript.call_id.in_(select(vis.c.id)))
            .order_by(func.ts_rank(TranscriptSegment.search, tsq).desc(), TranscriptSegment.id).offset(offset).limit(min(limit, SEARCH_MAX))).all()  # fmt: skip
        hits += [
            {
                "kind": "transcript",
                "call_id": r[0],
                "segment_id": r[1],
                "segment_index": r[2],
                "speaker": r[3],
                "snippet": r[4],
                "rank": float(r[5]),
            }
            for r in rows
        ]
    rows = ctx.db.execute(
        select(CallIntelligenceResult.call_id, func.ts_headline("simple", CallIntelligenceResult.summary_text, tsq, "StartSel=<<, StopSel=>>, MaxWords=30"),
               func.ts_rank(CallIntelligenceResult.search, tsq))
        .where(CallIntelligenceResult.tenant_id == ctx.tenant_id, CallIntelligenceResult.is_current.is_(True), CallIntelligenceResult.result_type == "summary",
               CallIntelligenceResult.search.op("@@")(tsq), CallIntelligenceResult.call_id.in_(select(vis.c.id)))
        .order_by(func.ts_rank(CallIntelligenceResult.search, tsq).desc()).limit(min(limit, SEARCH_MAX))).all()  # fmt: skip
    hits += [
        {"kind": "summary", "call_id": r[0], "snippet": r[1], "rank": float(r[2])} for r in rows
    ]
    ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
    return {"query": q, "phrase": phrase, "items": hits, "took_ms": ms,
            "note": "Searches redacted text only; masked values like [PHONE] cannot be searched."}  # fmt: skip


# ------------------------------------------------------------------ taxonomy


def categories(ctx: TenantContext) -> list[dict[str, Any]]:
    ctx.require("intelligence.view")
    taxonomy.seed(ctx.db, ctx.tenant_id)
    ctx.db.commit()
    rows = ctx.db.scalars(select(CallIntelligenceCategory).where(CallIntelligenceCategory.tenant_id == ctx.tenant_id, CallIntelligenceCategory.deleted_at.is_(None))
                          .order_by(CallIntelligenceCategory.category_type, CallIntelligenceCategory.label))  # fmt: skip
    return [category_out(c) for c in rows]


def category_out(c: CallIntelligenceCategory) -> dict[str, Any]:
    return {
        k: getattr(c, k)
        for k in (
            "id",
            "category_type",
            "code",
            "label",
            "description",
            "keywords",
            "parent_id",
            "enabled",
            "version",
        )
    }


def save_category(
    ctx: TenantContext, cat_id: uuid.UUID | None, data: dict[str, Any]
) -> dict[str, Any]:
    ctx.require("intelligence.taxonomy.manage")
    if data.get("category_type") and data["category_type"] not in CATEGORY_TYPES:
        raise AppError("Unknown category type.", code="invalid_category")
    if cat_id:
        c = ctx.db.scalar(select(CallIntelligenceCategory).where(CallIntelligenceCategory.tenant_id == ctx.tenant_id, CallIntelligenceCategory.id == cat_id,
                                                                 CallIntelligenceCategory.deleted_at.is_(None)))  # fmt: skip
        if c is None:
            raise NotFoundError("Category not found.", code="category_not_found")
        c.version += 1
    else:
        c = CallIntelligenceCategory(
            tenant_id=ctx.tenant_id,
            category_type=data["category_type"],
            code=data["code"],
            version=1,
        )
        ctx.db.add(c)
    for k in ("label", "description", "enabled"):
        if k in data and data[k] is not None:
            setattr(c, k, data[k])
    if "keywords" in data and data["keywords"] is not None:
        c.keywords = sorted({k.strip().lower()[:60] for k in data["keywords"] if k.strip()})[:40]
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "That code already exists for this type.", code="intelligence_duplicate"
        ) from None
    _audit(
        ctx,
        "intelligence.taxonomy.saved",
        category=f"{c.category_type}:{c.code}",
        version=c.version,
    )
    ctx.db.commit()
    return category_out(c)


def delete_category(ctx: TenantContext, cat_id: uuid.UUID) -> None:
    ctx.require("intelligence.taxonomy.manage")
    c = ctx.db.scalar(
        select(CallIntelligenceCategory).where(
            CallIntelligenceCategory.tenant_id == ctx.tenant_id,
            CallIntelligenceCategory.id == cat_id,
        )
    )
    if c is None or c.deleted_at is not None:
        raise NotFoundError("Category not found.", code="category_not_found")
    c.deleted_at, c.enabled = now(), False  # soft delete: existing labels keep their history
    _audit(ctx, "intelligence.taxonomy.deleted", category=f"{c.category_type}:{c.code}")
    ctx.db.commit()


# ------------------------------------------------------------------ scorecards


def scorecards(ctx: TenantContext) -> list[dict[str, Any]]:
    ctx.require("intelligence.view")
    quality.seed(ctx.db, ctx.tenant_id)
    ctx.db.commit()
    out = []
    for sc in ctx.db.scalars(select(QualityScorecard).where(QualityScorecard.tenant_id == ctx.tenant_id, QualityScorecard.deleted_at.is_(None))
                             .order_by(QualityScorecard.name)):  # fmt: skip
        out.append(scorecard_out(ctx.db, sc))
    return out


def scorecard_out(db: Session, sc: QualityScorecard) -> dict[str, Any]:
    return {"id": sc.id, "name": sc.name, "description": sc.description, "version": sc.version, "scope": sc.scope_config,
            "pass_threshold": sc.pass_threshold, "ai_drafts": sc.ai_drafts, "enabled": sc.enabled,
            "criteria": [{"id": c.id, **s} for c, s in zip(quality.criteria(db, sc), quality.snapshot(quality.criteria(db, sc)), strict=True)]}  # fmt: skip


def save_scorecard(
    ctx: TenantContext, sc_id: uuid.UUID | None, data: dict[str, Any]
) -> dict[str, Any]:
    """Create or replace a scorecard (criteria included). Each save is a new version;
    reviews keep the criteria snapshot they started with."""
    ctx.require("intelligence.scorecards.manage")
    crit = data["criteria"]
    codes = [c["code"] for c in crit]
    if len(set(codes)) != len(codes):
        raise AppError("Criterion codes must be unique.", code="invalid_scorecard")
    if sc_id:
        sc = ctx.db.scalar(select(QualityScorecard).where(QualityScorecard.tenant_id == ctx.tenant_id, QualityScorecard.id == sc_id,
                                                          QualityScorecard.deleted_at.is_(None)))  # fmt: skip
        if sc is None:
            raise NotFoundError("Scorecard not found.", code="scorecard_not_found")
        sc.version += 1
    else:
        sc = QualityScorecard(tenant_id=ctx.tenant_id, version=1)
        ctx.db.add(sc)
    sc.name, sc.description = data["name"].strip(), (data.get("description") or "").strip() or None
    sc.scope_config = {
        k: [str(x) for x in data.get("scope", {}).get(k) or []]
        for k in ("directions", "channels", "queue_ids")
        if data.get("scope", {}).get(k)
    }
    sc.pass_threshold, sc.ai_drafts, sc.enabled, sc.updated_by = (
        data["pass_threshold"],
        data.get("ai_drafts", True),
        data.get("enabled", True),
        ctx.user_id,
    )
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise ConflictError(
            "A scorecard with this name already exists.", code="intelligence_duplicate"
        ) from None
    existing = {c.criterion_code: c for c in quality.criteria(ctx.db, sc)}
    for code, c in existing.items():
        if code not in codes:
            ctx.db.delete(c)
    for i, c in enumerate(crit):
        row = existing.get(c["code"]) or QualityScorecardCriterion(
            tenant_id=ctx.tenant_id, scorecard_id=sc.id, criterion_code=c["code"]
        )
        row.label, row.description, row.weight, row.score_type = (
            c["label"],
            c["description"],
            c["weight"],
            c["score_type"],
        )
        row.scale_max, row.required, row.evidence_required, row.position = (
            c.get("scale_max", 5),
            c.get("required", False),
            c.get("evidence_required", True),
            i,
        )
        row.na_allowed = c.get("na_allowed", True) and not row.required
        ctx.db.add(row)
    ctx.db.flush()
    _audit(
        ctx,
        "intelligence.scorecard.saved",
        scorecard_id=str(sc.id),
        version=sc.version,
        criteria=len(crit),
    )
    ctx.db.commit()
    return scorecard_out(ctx.db, sc)


# ------------------------------------------------------------------ reviews


def review_out(db: Session, rv: CallQualityReview) -> dict[str, Any]:
    items = list(
        db.scalars(
            select(CallQualityReviewItem).where(
                CallQualityReviewItem.tenant_id == rv.tenant_id,
                CallQualityReviewItem.review_id == rv.id,
            )
        )
    )
    sc = db.get(QualityScorecard, rv.scorecard_id)
    names = _names(db, {rv.reviewer_user_id, rv.agent_user_id})

    def side(src: str) -> list[dict[str, Any]]:
        return [{"code": i.criterion_code, "score": float(i.score) if i.score is not None else None, "applicable": i.applicable,
                 "insufficient_evidence": i.insufficient_evidence, "evidence": i.evidence_refs, "comment": i.comment} for i in items if i.source == src]  # fmt: skip

    return {"id": rv.id, "call_id": rv.call_id, "scorecard": {"id": rv.scorecard_id, "name": sc.name if sc else "—", "version": rv.scorecard_version,
                                                              "pass_threshold": sc.pass_threshold if sc else None},
            "criteria": rv.criteria_snapshot, "status": rv.status, "agent": names.get(rv.agent_user_id) if rv.agent_user_id else None,
            "reviewer": names.get(rv.reviewer_user_id) if rv.reviewer_user_id else None, "ai_overall": float(rv.ai_overall) if rv.ai_overall is not None else None,
            "ai_model": rv.ai_model, "overall_score": float(rv.overall_score) if rv.overall_score is not None else None, "passed": rv.passed,
            "comments": rv.comments, "submitted_at": rv.submitted_at, "revision": rv.revision, "ai_items": side("ai"), "human_items": side("human"),
            "updated_at": rv.updated_at}  # fmt: skip


def reviews(ctx: TenantContext, status: str | None, offset: int, limit: int) -> dict[str, Any]:
    ctx.require("intelligence.view")
    stmt = select(CallQualityReview).join(
        TelephonyCall,
        and_(
            TelephonyCall.id == CallQualityReview.call_id,
            TelephonyCall.tenant_id == CallQualityReview.tenant_id,
        ),
    )
    stmt = _visible(ctx, stmt)
    if status:
        stmt = stmt.where(CallQualityReview.status == status)
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(CallQualityReview.updated_at.desc())
            .offset(offset)
            .limit(min(limit, PAGE_MAX))
        )
    )
    return {"items": [review_out(ctx.db, r) for r in rows], "total": total}


def _review(ctx: TenantContext, review_id: uuid.UUID) -> CallQualityReview:
    rv = ctx.db.scalar(
        select(CallQualityReview)
        .where(CallQualityReview.tenant_id == ctx.tenant_id, CallQualityReview.id == review_id)
        .with_for_update()
    )
    if rv is None:
        raise NotFoundError("Review not found.", code="review_not_found")
    _call(ctx, rv.call_id)
    return rv


def start_review(ctx: TenantContext, call_id: uuid.UUID, scorecard_id: uuid.UUID) -> dict[str, Any]:
    ctx.require("intelligence.review")
    call = _call(ctx, call_id)
    sc = ctx.db.scalar(select(QualityScorecard).where(QualityScorecard.tenant_id == ctx.tenant_id, QualityScorecard.id == scorecard_id,
                                                      QualityScorecard.deleted_at.is_(None)))  # fmt: skip
    if sc is None:
        raise NotFoundError("Scorecard not found.", code="scorecard_not_found")
    rv = ctx.db.scalar(select(CallQualityReview).where(CallQualityReview.tenant_id == ctx.tenant_id, CallQualityReview.call_id == call.id,
                                                       CallQualityReview.scorecard_id == sc.id))  # fmt: skip
    if rv is None:
        rv = CallQualityReview(tenant_id=ctx.tenant_id, call_id=call.id, scorecard_id=sc.id, scorecard_version=sc.version,
                               criteria_snapshot=quality.snapshot(quality.criteria(ctx.db, sc)), agent_user_id=call.initiated_by_user_id, status="in_review")  # fmt: skip
        ctx.db.add(rv)
    elif rv.status == "ai_draft":
        rv.status = "in_review"
    if call.initiated_by_user_id == ctx.user_id:
        raise ForbiddenError("You cannot review your own call.", code="intelligence_self_review")
    rv.reviewer_user_id = ctx.user_id
    ctx.db.flush()
    _audit(ctx, "intelligence.review.started", review_id=str(rv.id), call_id=str(call.id))
    ctx.db.commit()
    return review_out(ctx.db, rv)


def save_review(
    ctx: TenantContext,
    review_id: uuid.UUID,
    items: list[dict[str, Any]],
    comments: str | None,
    *,
    submit: bool,
) -> dict[str, Any]:
    ctx.require("intelligence.review")
    rv = _review(ctx, review_id)
    if rv.status == "submitted":
        raise ConflictError(
            "This review is submitted. Reopen it to change it.",
            code="intelligence_review_submitted",
        )
    if rv.agent_user_id == ctx.user_id:
        raise ForbiddenError("You cannot review your own call.", code="intelligence_self_review")
    clean = quality.validate_human(rv.criteria_snapshot, items) if submit else [
        {"code": i["code"], "applicable": bool(i.get("applicable", True)), "insufficient_evidence": False,
         "score": i.get("score"), "segment_ids": [str(x) for x in i.get("segment_ids") or []][:20], "comment": (i.get("comment") or "")[:1000] or None}
        for i in items if any(c["code"] == i["code"] for c in rv.criteria_snapshot)]  # fmt: skip
    ctx.db.query(CallQualityReviewItem).filter(CallQualityReviewItem.tenant_id == ctx.tenant_id, CallQualityReviewItem.review_id == rv.id,
                                               CallQualityReviewItem.source == "human").delete()  # fmt: skip
    for it in clean:
        ctx.db.add(CallQualityReviewItem(tenant_id=ctx.tenant_id, review_id=rv.id, criterion_code=it["code"], source="human", score=it["score"],
                                         applicable=it["applicable"], insufficient_evidence=False, evidence_refs=it["segment_ids"], comment=it["comment"]))  # fmt: skip
    rv.comments = (comments or "").strip()[:2000] or None
    rv.reviewer_user_id = ctx.user_id
    if rv.status == "ai_draft":
        rv.status = "in_review"
    if submit:
        sc = ctx.db.get(QualityScorecard, rv.scorecard_id)
        res = quality.score(rv.criteria_snapshot, clean, sc.pass_threshold if sc else 70)
        rv.overall_score, rv.passed, rv.status, rv.submitted_at = (
            res["overall"],
            res["passed"],
            "submitted",
            now(),
        )
        from app.services.workflows.events import emit

        emit(ctx.db, ctx.tenant_id, "call_intelligence.review_completed", record_id=rv.call_id, actor=ctx.user_id, payload={
            "call_id": str(rv.call_id), "review_id": str(rv.id), "overall_score": res["overall"], "passed": res["passed"],
            "agent_user_id": str(rv.agent_user_id) if rv.agent_user_id else None})  # fmt: skip
        _audit(ctx, "intelligence.review.submitted", review_id=str(rv.id), call_id=str(rv.call_id), overall=res["overall"],
               ai_overall=float(rv.ai_overall) if rv.ai_overall is not None else None)  # fmt: skip
    ctx.db.commit()
    return review_out(ctx.db, rv)


def reopen_review(ctx: TenantContext, review_id: uuid.UUID, reason: str) -> dict[str, Any]:
    ctx.require("intelligence.review")
    rv = _review(ctx, review_id)
    if rv.status != "submitted":
        raise ConflictError(
            "Only a submitted review can be reopened.", code="intelligence_review_not_submitted"
        )
    rv.status, rv.revision, rv.overall_score, rv.passed = "reopened", rv.revision + 1, None, None
    _audit(ctx, "intelligence.review.reopened", review_id=str(rv.id), reason=reason[:300])
    ctx.db.commit()
    return review_out(ctx.db, rv)


# ------------------------------------------------------------------ feedback / corrections


def feedback(ctx: TenantContext, call_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
    ctx.require("intelligence.review")
    call = _call(ctx, call_id)
    ftype = data["feedback_type"]
    original: Any = None
    corrected: Any = data.get("corrected_value")
    result = label = None
    if data.get("result_id"):
        result = ctx.db.scalar(select(CallIntelligenceResult).where(CallIntelligenceResult.tenant_id == ctx.tenant_id, CallIntelligenceResult.call_id == call.id,
                                                                    CallIntelligenceResult.id == data["result_id"]))  # fmt: skip
        if result is None:
            raise NotFoundError("Result not found.", code="result_not_found")
        original = (
            result.result_json.get("summary")
            if ftype == "summary_correction"
            else result.result_json
        )
    if ftype == "label_correction":
        if data.get("label_id"):
            label = ctx.db.scalar(select(CallIntelligenceLabel).where(CallIntelligenceLabel.tenant_id == ctx.tenant_id, CallIntelligenceLabel.call_id == call.id,
                                                                      CallIntelligenceLabel.id == data["label_id"]))  # fmt: skip
            if label is None:
                raise NotFoundError("Label not found.", code="label_not_found")
            verdict = data.get("verdict")
            if verdict not in ("confirmed", "rejected"):
                raise AppError("Confirm or reject the label.", code="invalid_feedback")
            original = {
                "category_id": str(label.category_id),
                "source": label.source,
                "review_status": label.review_status,
            }
            label.review_status, label.reviewed_by = (
                verdict,
                ctx.user_id,
            )  # the AI label stays; only its review state changes
            corrected = {"review_status": verdict}
        elif data.get("add_category_id"):
            cat = ctx.db.scalar(select(CallIntelligenceCategory).where(CallIntelligenceCategory.tenant_id == ctx.tenant_id,
                                                                       CallIntelligenceCategory.id == data["add_category_id"], CallIntelligenceCategory.deleted_at.is_(None)))  # fmt: skip
            if cat is None:
                raise NotFoundError("Category not found.", code="category_not_found")
            label = CallIntelligenceLabel(tenant_id=ctx.tenant_id, call_id=call.id, category_id=cat.id, source="human",
                                          evidence_refs=[str(x) for x in data.get("segment_ids") or []][:20],
                                          confidence_metadata={"basis": "human"}, review_status="confirmed", reviewed_by=ctx.user_id)  # fmt: skip
            ctx.db.add(label)
            ctx.db.flush()
            corrected = {"added": f"{cat.category_type}:{cat.code}"}
        else:
            raise AppError(
                "Choose a label to confirm/reject or a category to add.", code="invalid_feedback"
            )
    elif ftype == "summary_correction":
        if result is None or result.result_type != "summary":
            raise AppError("Choose the summary you are correcting.", code="invalid_feedback")
        if not isinstance(corrected, str) or not corrected.strip():
            raise AppError("Write the corrected summary.", code="invalid_feedback")
        corrected = corrected.strip()[:2000]
    fb = CallIntelligenceFeedback(tenant_id=ctx.tenant_id, call_id=call.id, result_id=result.id if result else None, label_id=label.id if label else None,
                                  feedback_type=ftype, original_value=original, corrected_value=corrected,
                                  reason=(data.get("reason") or "").strip()[:500] or None, reviewer_user_id=ctx.user_id,
                                  model_name=result.model_name if result else None, configuration_version=result.configuration_version if result else None)  # fmt: skip
    ctx.db.add(fb)
    ctx.db.flush()
    _audit(ctx, "intelligence.feedback.recorded", call_id=str(call.id), feedback_type=ftype)
    ctx.db.commit()
    return {"id": fb.id, "feedback_type": ftype}


# ------------------------------------------------------------------ coaching


def coaching(
    ctx: TenantContext,
    *,
    days: int = 30,
    agent_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Aggregated, evidence-linked suggestions from SUBMITTED human reviews (AI drafts are
    not used here) plus label counts. Per-agent views need the minimum cohort."""
    ctx.require("intelligence.coaching.view")
    s = pipeline.settings(ctx.db, ctx.tenant_id)
    since = _window(days)
    rv_stmt = select(CallQualityReview).where(CallQualityReview.tenant_id == ctx.tenant_id, CallQualityReview.status == "submitted",
                                              CallQualityReview.submitted_at >= since)  # fmt: skip
    if agent_id:
        rv_stmt = rv_stmt.where(CallQualityReview.agent_user_id == agent_id)
    if team_id:
        rv_stmt = rv_stmt.where(CallQualityReview.agent_user_id.in_(select(CallCenterTeamMember.user_id).where(
            CallCenterTeamMember.tenant_id == ctx.tenant_id, CallCenterTeamMember.team_id == team_id)))  # fmt: skip
    rvs = list(ctx.db.scalars(rv_stmt))
    if (agent_id or team_id) and len(rvs) < s.min_cohort:
        return {"window_days": days, "reviews": len(rvs), "min_cohort": s.min_cohort, "suppressed": True, "criteria": [], "suggestions": [],
                "objections": [], "topics": [], "documentation_gaps": None,
                "note": f"Fewer than {s.min_cohort} reviewed calls: not shown, to avoid conclusions from too little data."}  # fmt: skip
    per: dict[str, dict[str, Any]] = {}
    for rv in rvs:
        snap = {c["code"]: c for c in rv.criteria_snapshot}
        for it in ctx.db.scalars(select(CallQualityReviewItem).where(CallQualityReviewItem.tenant_id == ctx.tenant_id, CallQualityReviewItem.review_id == rv.id,
                                                                     CallQualityReviewItem.source == "human")):  # fmt: skip
            c = snap.get(it.criterion_code)
            if c is None or not it.applicable or it.score is None:
                continue
            top = 1 if c["score_type"] == "binary" else c["scale_max"]
            agg = per.setdefault(
                it.criterion_code,
                {
                    "code": it.criterion_code,
                    "label": c["label"],
                    "scored": 0,
                    "met": 0,
                    "calls": [],
                },
            )
            agg["scored"] += 1
            if float(it.score) / top >= 0.6:
                agg["met"] += 1
            elif len(agg["calls"]) < 5:
                agg["calls"].append(str(rv.call_id))
    crit = sorted(
        ({**v, "met_rate": round(100 * v["met"] / v["scored"], 1)} for v in per.values()),
        key=lambda v: v["met_rate"],
    )
    suggestions = [{"type": "skill_gap", "text": f"Refresher on “{v['label']}”: met in {v['met_rate']}% of {v['scored']} reviewed calls.",
                    "evidence_calls": v["calls"]} for v in crit if v["scored"] >= s.min_cohort and v["met_rate"] < 70][:5]  # fmt: skip
    call_ids = select(TelephonyCall.id).where(
        TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.ended_at >= since
    )
    if agent_id:
        call_ids = call_ids.where(TelephonyCall.initiated_by_user_id == agent_id)

    def top_labels(ctype: str) -> list[dict[str, Any]]:
        rows = ctx.db.execute(select(CallIntelligenceCategory.label, func.count(func.distinct(CallIntelligenceLabel.call_id))).join(
            CallIntelligenceCategory, CallIntelligenceCategory.id == CallIntelligenceLabel.category_id).where(
            CallIntelligenceLabel.tenant_id == ctx.tenant_id, CallIntelligenceLabel.active.is_(True), CallIntelligenceLabel.review_status != "rejected",
            CallIntelligenceCategory.category_type == ctype, CallIntelligenceLabel.call_id.in_(call_ids))
            .group_by(CallIntelligenceCategory.label).order_by(func.count(func.distinct(CallIntelligenceLabel.call_id)).desc()).limit(5)).all()  # fmt: skip
        return [{"label": r[0], "calls": r[1]} for r in rows]

    objections = top_labels("objection")
    for o in objections[:2]:
        if o["calls"] >= s.min_cohort:
            suggestions.append(
                {
                    "type": "practice",
                    "text": f"Practise handling the “{o['label']}” objection ({o['calls']} calls in {days} days).",
                    "evidence_calls": [],
                }
            )
    human_calls = select(TelephonyCall.id).where(TelephonyCall.tenant_id == ctx.tenant_id, TelephonyCall.ended_at >= since,
                                                 TelephonyCall.normalized_status == "completed", TelephonyCall.initiated_by_user_id.is_not(None),
                                                 TelephonyCall.channel != "ai_voice")  # fmt: skip
    if agent_id:
        human_calls = human_calls.where(TelephonyCall.initiated_by_user_id == agent_id)
    total_h = int(ctx.db.scalar(select(func.count()).select_from(human_calls.subquery())) or 0)
    undocumented = int(ctx.db.scalar(select(func.count()).select_from(human_calls.where(~exists().where(
        CallDisposition.tenant_id == TelephonyCall.tenant_id, CallDisposition.call_id == TelephonyCall.id)).subquery())) or 0)  # fmt: skip
    if total_h >= s.min_cohort and undocumented / total_h > 0.2:
        suggestions.append(
            {
                "type": "documentation",
                "text": f"{undocumented} of {total_h} connected calls have no recorded outcome.",
                "evidence_calls": [],
            }
        )
    ctx.db.commit()
    return {"window_days": days, "reviews": len(rvs), "min_cohort": s.min_cohort, "suppressed": False, "criteria": crit, "suggestions": suggestions,
            "objections": objections, "topics": top_labels("topic"), "documentation_gaps": {"calls": total_h, "without_outcome": undocumented},
            "note": "Suggestions are prompts for a coaching conversation, not performance judgements. Based on submitted human reviews only."}  # fmt: skip


# ------------------------------------------------------------------ export


def export_csv(ctx: TenantContext, f: dict[str, Any]) -> str:
    ctx.require("intelligence.export")
    rows = explorer(ctx, f, offset=0, limit=PAGE_MAX)["items"]
    more = 0
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "call_id",
            "ended_at",
            "direction",
            "channel",
            "status",
            "duration_s",
            "agent",
            "disposition",
            "processing",
            "score",
            "labels",
            "signal",
        ]
    )
    for r in rows:
        w.writerow([r["call_id"], r["ended_at"].isoformat() if r["ended_at"] else "", r["direction"], r["channel"], r["status"], r["duration_seconds"] or "",
                    _csv_safe(r["agent"] or ""), r["disposition"] or "", r["processing"] or "", r["score"] if r["score"] is not None else "",
                    _csv_safe("; ".join(r["labels"])), r["signal"] or ""])  # fmt: skip
    _audit(ctx, "intelligence.exported", rows=len(rows) + more)
    ctx.db.commit()
    return out.getvalue()


def _csv_safe(v: str) -> str:
    """No spreadsheet formula injection."""
    return "'" + v if re.match(r"^[=+\-@\t\r]", v) else v
