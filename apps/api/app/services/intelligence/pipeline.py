# ruff: noqa: E501
"""Intelligence processing pipeline (spec §3, §4, §16).

One job per call at a time (partial unique index). Stages: transcript → redaction →
analysis → quality → done. A job is claimed with `FOR UPDATE SKIP LOCKED` and a 10-minute
lease; a crashed worker's job is picked up again after the lease. Retryable provider
errors back off (1, 2, 4 … min) up to `max_attempts`, then the job is `failed`
(dead-lettered with a safe error). A failing job never touches the call itself.

Final states: `completed`; `review_required` (an AI scorecard draft waits for a human);
`partial` (something was skipped — e.g. AI not configured — and the reason is stored);
`transcription_pending` (no transcript source yet: upload one or enable transcription);
`failed`; `cancelled`.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models_callcenter import CallCenterQueueEntry
from app.db.models_dialer import CallDisposition
from app.db.models_intelligence import (
    ACTIVE_JOB,
    CallIntelligenceCategory,
    CallIntelligenceFeedback,
    CallIntelligenceJob,
    CallIntelligenceLabel,
    CallIntelligenceResult,
    CallQualityReview,
    CallQualityReviewItem,
    CallTranscript,
    IntelligenceSettings,
    QualityScorecard,
)
from app.db.models_telephony import TelephonyCall
from app.db.session import set_rls_context
from app.services.intelligence import ai, quality, redaction, taxonomy, transcripts
from app.services.telephony.lifecycle import is_terminal

logger = logging.getLogger("kvl.intelligence")
PROCESSING_VERSION: Final = (
    f"v1-{redaction.VERSION}-{ai.PROMPT_VERSION}-{ai.QUALITY_PROMPT_VERSION}"
)
LEASE: Final = timedelta(minutes=10)
ANALYSABLE_CHANNELS: Final = ("inbound", "conference", "phone_bridge", "softphone", "ai_voice")


def now() -> datetime:
    return datetime.now(UTC)


def settings(db: Session, tenant_id: uuid.UUID) -> IntelligenceSettings:
    s = db.get(IntelligenceSettings, tenant_id)
    if s is None:
        s = IntelligenceSettings(tenant_id=tenant_id, auto_process=True, ai_enabled=True, ai_model="claude-opus-5-5", sentiment_enabled=True,
                                 transcription_enabled=False, redact_phone=True, redact_email=True, redact_payment=True, redact_gov_id=True,
                                 custom_patterns=[], store_original=False, min_cohort=5, retention_days=365, version=1)  # fmt: skip
        db.add(s)
        db.flush()
    return s


def ineligible(call: TelephonyCall) -> str | None:
    if call.channel not in ANALYSABLE_CHANNELS:
        return "Only real conversations (dialer, call center, AI calls) are analysed."
    if not is_terminal(call.normalized_status):
        return "The call has not ended yet."
    if call.answered_at is None and not call.duration_seconds:
        return "The call was never connected, so there is nothing to analyse."
    return None


def active_job(db: Session, call: TelephonyCall) -> CallIntelligenceJob | None:
    return db.scalar(select(CallIntelligenceJob).where(CallIntelligenceJob.tenant_id == call.tenant_id, CallIntelligenceJob.call_id == call.id,
                                                       CallIntelligenceJob.status.in_(ACTIVE_JOB)))  # fmt: skip


def enqueue(
    db: Session,
    call: TelephonyCall,
    *,
    job_type: str,
    key: str,
    requested_by: uuid.UUID | None = None,
) -> tuple[CallIntelligenceJob, bool]:
    """Idempotent: the same key returns the same job; an active job for the call is reused."""
    found = db.scalar(
        select(CallIntelligenceJob).where(
            CallIntelligenceJob.tenant_id == call.tenant_id,
            CallIntelligenceJob.idempotency_key == key,
        )
    )
    if found is not None:
        return found, False
    running = active_job(db, call)
    if running is not None:
        return running, False
    job = CallIntelligenceJob(tenant_id=call.tenant_id, call_id=call.id, job_type=job_type, status="queued", stage="transcript",
                              idempotency_key=key[:100], processing_version=PROCESSING_VERSION, requested_by=requested_by,
                              next_attempt_at=now(), stage_log={})  # fmt: skip
    from app.core.errors import PaymentRequiredError
    from app.services.billing import entitlements as billing

    try:  # Phase 19: plan feature + AI analysis allowance
        billing.require_feature(db, call.tenant_id, "call_intelligence")
        billing.require_meter(db, call.tenant_id, "ai_analyses")
    except PaymentRequiredError as exc:
        if requested_by is not None:
            raise
        job.status, job.error_code, job.error_message_safe = (
            "cancelled",
            "plan_limit",
            exc.message[:300],
        )
    db.add(job)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:  # raced with another enqueue
        return (active_job(db, call) or db.scalar(select(CallIntelligenceJob).where(
            CallIntelligenceJob.tenant_id == call.tenant_id, CallIntelligenceJob.idempotency_key == key))), False  # type: ignore[return-value]  # fmt: skip
    return job, True


def discover(db: Session, tenant_id: uuid.UUID, limit: int = 20) -> int:
    s = settings(db, tenant_id)
    if not s.auto_process:
        return 0
    rows = db.execute(text(
        "SELECT c.id FROM telephony_calls c WHERE c.tenant_id = :t AND c.normalized_status = 'completed' "
        "AND c.ended_at > now() - interval '3 days' AND c.channel = ANY(:ch) "
        "AND NOT EXISTS (SELECT 1 FROM call_intelligence_jobs j WHERE j.tenant_id = c.tenant_id AND j.call_id = c.id) "
        "ORDER BY c.ended_at LIMIT :n"), {"t": tenant_id, "ch": list(ANALYSABLE_CHANNELS), "n": limit}).scalars().all()  # fmt: skip
    n = 0
    for cid in rows:
        call = db.get(TelephonyCall, cid)
        if call is not None and ineligible(call) is None:
            enqueue(db, call, job_type="process", key=f"auto:{cid}")
            n += 1
    return n


# ------------------------------------------------------------------ worker


def run_once(db_factory: Any) -> str | None:
    db = db_factory()
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_intelligence_due_tenants()")).all()]
        db.commit()
        did = None
        for tid in tenants:
            try:
                set_rls_context(db, tenant_id=str(tid))
                discover(db, tid)
                purge_expired(db, tid)
                db.commit()
                set_rls_context(db, tenant_id=str(tid))
                job = _claim(db, tid)
                if job is not None:
                    run_job(db, job)
                    did = "intelligence"
            except Exception:
                logger.exception("intelligence_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
        return did
    finally:
        db.close()


def _claim(db: Session, tenant_id: uuid.UUID) -> CallIntelligenceJob | None:
    t = now()
    job = db.scalar(select(CallIntelligenceJob).where(
        CallIntelligenceJob.tenant_id == tenant_id,
        ((CallIntelligenceJob.status.in_(("pending", "queued"))) & (CallIntelligenceJob.next_attempt_at <= t))
        | ((CallIntelligenceJob.status.in_(("processing", "transcribing", "analyzing"))) & (CallIntelligenceJob.lease_expires_at < t)),
    ).order_by(CallIntelligenceJob.next_attempt_at).limit(1).with_for_update(skip_locked=True))  # fmt: skip
    if job is None:
        return None
    job.status, job.lease_expires_at, job.attempt_count = (
        "processing",
        t + LEASE,
        job.attempt_count + 1,
    )
    job.started_at = job.started_at or t
    db.commit()
    set_rls_context(db, tenant_id=str(tenant_id))
    return job


def _log(job: CallIntelligenceJob, stage: str, msg: str) -> None:
    job.stage_log = {**(job.stage_log or {}), stage: msg[:300]}


def _retry_or_fail(
    db: Session, job: CallIntelligenceJob, code: str, message: str, retryable: bool
) -> None:
    job.error_code, job.error_message_safe = code[:40], message[:300]
    if retryable and job.attempt_count < job.max_attempts:
        job.status, job.lease_expires_at = "queued", None
        job.next_attempt_at = now() + timedelta(minutes=2 ** (job.attempt_count - 1))
    else:
        job.status, job.completed_at, job.lease_expires_at = "failed", now(), None
    db.commit()


def run_job(db: Session, job: CallIntelligenceJob) -> None:
    call = db.get(TelephonyCall, job.call_id)
    if call is None:  # deleted during processing
        job.status, job.completed_at, job.error_code = "cancelled", now(), "call_deleted"
        db.commit()
        return
    s = settings(db, job.tenant_id)
    partial: list[str] = []
    codes: list[str] = []
    # 1-2. transcript + redaction
    job.stage, job.status = "transcript", "transcribing"
    t = transcripts.current(db, job.tenant_id, call.id)
    if t is None or job.job_type == "retranscribe":
        try:
            t = _make_transcript(db, call, s)
        except transcripts.TranscriptUnavailableError as exc:
            if exc.retryable:
                _retry_or_fail(db, job, exc.code, exc.message, True)
                return
            job.status, job.stage, job.error_code, job.error_message_safe = (
                "transcription_pending",
                "transcript",
                exc.code,
                exc.message,
            )
            job.completed_at, job.lease_expires_at = now(), None
            _log(job, "transcript", exc.message)
            db.commit()
            return
        _log(
            job,
            "transcript",
            f"{t.source} v{t.version}, {t.transcript_metadata.get('segments', 0)} segments",
        )
        _log(
            job,
            "redaction",
            f"{redaction.VERSION}: {t.transcript_metadata.get('redactions') or 'nothing masked'}",
        )
    else:
        _log(job, "transcript", f"reused {t.source} v{t.version}")
    segs = transcripts.segments(db, t)
    db.commit()
    # 3. analysis (keyword rules always; AI when enabled and configured)
    job.stage, job.status = "analysis", "analyzing"
    taxonomy.seed(db, job.tenant_id)
    cats = list(db.scalars(select(CallIntelligenceCategory).where(CallIntelligenceCategory.tenant_id == job.tenant_id,
                                                                  CallIntelligenceCategory.enabled.is_(True),
                                                                  CallIntelligenceCategory.deleted_at.is_(None))))  # fmt: skip
    db.execute(update(CallIntelligenceLabel).where(CallIntelligenceLabel.tenant_id == job.tenant_id, CallIntelligenceLabel.call_id == call.id,
                                                   CallIntelligenceLabel.source.in_(("ai", "rule")), CallIntelligenceLabel.active.is_(True))
               .values(active=False))  # fmt: skip
    rule_hits = taxonomy.keyword_matches(cats, segs)
    for cid, hit in rule_hits.items():
        db.add(CallIntelligenceLabel(tenant_id=job.tenant_id, call_id=call.id, category_id=cid, source="rule", evidence_refs=hit["segments"],
                                     confidence_metadata={"basis": "keyword match", "matched": hit["matched"]}))  # fmt: skip
    _log(job, "rules", f"{len(rule_hits)} keyword labels")
    if not s.ai_enabled:
        partial.append("AI analysis is turned off (keyword labels only).")
        codes.append("ai_disabled")
        _log(job, "analysis", "skipped: AI turned off")
    elif not ai.configured():
        partial.append(
            "AI is not configured on the server (ANTHROPIC_API_KEY); keyword labels only."
        )
        codes.append("ai_not_configured")
        _log(job, "analysis", "skipped: AI not configured")
    else:
        try:
            a = ai.analyse(
                s.ai_model,
                segs,
                _details(db, call),
                [(c.category_type, c.code, c.label) for c in cats],
                sentiment=s.sentiment_enabled,
            )
        except ai.AiUnavailableError as exc:
            if exc.retryable and job.attempt_count < job.max_attempts:
                db.rollback()
                _retry_or_fail(db, job, exc.code, exc.message, True)
                return
            partial.append(exc.message)
            codes.append(exc.code)
            _log(job, "analysis", f"failed after {job.attempt_count} attempts: {exc.code}")
        else:
            _store_analysis(db, job, call, t, s, a, cats)
            _log(
                job,
                "analysis",
                f"done ({a.unverified_claims} unverified claims, {a.dropped_refs} invalid references dropped)",
            )
    db.commit()
    # 4. quality drafts
    job.stage = "quality"
    review_needed = _quality(db, job, call, segs, s, partial)
    # done
    job.stage, job.completed_at, job.lease_expires_at = "done", now(), None
    _emit_done(db, call, job, partial)
    job.status = "partial" if partial else "review_required" if review_needed else "completed"
    job.error_code, job.error_message_safe = (
        (None, None) if not partial else ((codes or ["partial"])[0][:40], " ".join(partial)[:300])
    )
    db.commit()


def _emit_done(
    db: Session, call: TelephonyCall, job: CallIntelligenceJob, partial: list[str]
) -> None:
    from app.services.workflows.events import emit

    codes = list(db.scalars(select(CallIntelligenceCategory.code).join(CallIntelligenceLabel, CallIntelligenceLabel.category_id == CallIntelligenceCategory.id)
                            .where(CallIntelligenceLabel.tenant_id == call.tenant_id, CallIntelligenceLabel.call_id == call.id,
                                   CallIntelligenceLabel.active.is_(True), CallIntelligenceLabel.review_status != "rejected")))  # fmt: skip
    sig = db.scalar(select(CallIntelligenceResult.result_json["overall"].astext).where(
        CallIntelligenceResult.tenant_id == call.tenant_id, CallIntelligenceResult.call_id == call.id,
        CallIntelligenceResult.result_type == "signals", CallIntelligenceResult.is_current.is_(True)))  # fmt: skip
    emit(db, call.tenant_id, "call_intelligence.completed", record_id=call.id, dedupe=f"intel:{job.id}", payload={
        "call_id": str(call.id), "lead_id": str(call.contact_id) if call.contact_id else None,
        "status": "partial" if partial else "completed", "labels": sorted(set(codes)), "signal": sig})  # fmt: skip


def _make_transcript(db: Session, call: TelephonyCall, s: IntelligenceSettings) -> CallTranscript:
    vs = transcripts.from_voice_session(db, call)
    if vs is not None and vs[0]:
        return transcripts.store(db, call, s, source="voice_session", raw=vs[0], language=None, provider="kvl-voice-runtime",
                                 provider_ref=vs[1].get("voice_session_id"), meta=vs[1])  # fmt: skip
    raw, meta, lang, ref = transcripts.from_recording(db, call, s)
    return transcripts.store(
        db,
        call,
        s,
        source="recording_stt",
        raw=raw,
        language=lang,
        provider="deepgram",
        provider_ref=ref,
        meta=meta,
    )


def _details(db: Session, call: TelephonyCall) -> str:
    d = db.scalar(
        select(CallDisposition.code).where(
            CallDisposition.tenant_id == call.tenant_id, CallDisposition.call_id == call.id
        )
    )
    who = "AI voice agent" if call.channel == "ai_voice" else "human agent"
    return (f"direction: {call.direction}; handled by: {who}; duration: {call.duration_seconds or 'unknown'} s; "
            f"recorded outcome code: {d or 'none'}")  # fmt: skip


def _new_result(db: Session, job: CallIntelligenceJob, call: TelephonyCall, t: CallTranscript, rtype: str, cfg: str, model: str | None,
                data: dict[str, Any], evidence: list[Any], status: str = "completed", summary_text: str | None = None) -> CallIntelligenceResult:  # fmt: skip
    prev = db.scalar(select(CallIntelligenceResult.result_version).where(CallIntelligenceResult.tenant_id == call.tenant_id,
                                                                         CallIntelligenceResult.call_id == call.id, CallIntelligenceResult.result_type == rtype)
                     .order_by(CallIntelligenceResult.result_version.desc()).limit(1))  # fmt: skip
    db.execute(update(CallIntelligenceResult).where(CallIntelligenceResult.tenant_id == call.tenant_id, CallIntelligenceResult.call_id == call.id,
                                                    CallIntelligenceResult.result_type == rtype).values(is_current=False))  # fmt: skip
    r = CallIntelligenceResult(tenant_id=call.tenant_id, call_id=call.id, job_id=job.id, transcript_id=t.id, result_type=rtype,
                               result_version=(prev or 0) + 1, is_current=True, model_provider="anthropic" if model else None,
                               model_name=model, configuration_version=cfg, status=status, result_json=data, evidence_refs=evidence,
                               summary_text=summary_text)  # fmt: skip
    db.add(r)
    db.flush()
    return r


def _store_analysis(db: Session, job: CallIntelligenceJob, call: TelephonyCall, t: CallTranscript, s: IntelligenceSettings,
                    a: ai.Analysis, cats: list[CallIntelligenceCategory]) -> None:  # fmt: skip
    cfg = f"{ai.PROMPT_VERSION}/{PROCESSING_VERSION}"
    text_for_search = " ".join(
        [
            a.summary.get("summary") or "",
            a.summary.get("call_purpose") or "",
            *a.summary.get("next_steps", []),
        ]
    )
    _new_result(db, job, call, t, "summary", cfg, s.ai_model, {**a.summary, "usage": a.usage}, a.evidence,
                status="completed" if not a.unverified_claims else "partial", summary_text=text_for_search)  # fmt: skip
    by_code = {(c.category_type, c.code): c for c in cats}
    res = _new_result(
        db,
        job,
        call,
        t,
        "classification",
        cfg,
        s.ai_model,
        {"labels": a.labels},
        [x["segment_ids"] for x in a.labels],
    )
    for lb in a.labels:
        cat = by_code.get((lb["type"], lb["code"]))
        if cat is not None:
            db.add(CallIntelligenceLabel(tenant_id=call.tenant_id, call_id=call.id, category_id=cat.id, result_id=res.id, source="ai",
                                         evidence_refs=lb["segment_ids"],
                                         confidence_metadata={"basis": "AI", "stated_certainty": lb["certainty"], "verified": lb["verified"]}))  # fmt: skip
    if a.signals:
        _new_result(
            db,
            job,
            call,
            t,
            "signals",
            cfg,
            s.ai_model,
            a.signals,
            [n["segment_ids"] for n in a.signals.get("notes", [])],
        )


def _quality(
    db: Session,
    job: CallIntelligenceJob,
    call: TelephonyCall,
    segs: list[Any],
    s: IntelligenceSettings,
    partial: list[str],
) -> bool:
    quality.seed(db, job.tenant_id)
    q_id = db.scalar(select(CallCenterQueueEntry.queue_id).where(CallCenterQueueEntry.tenant_id == call.tenant_id, CallCenterQueueEntry.call_id == call.id)
                     .order_by(CallCenterQueueEntry.created_at.desc()).limit(1))  # fmt: skip
    cards = [sc for sc in db.scalars(select(QualityScorecard).where(QualityScorecard.tenant_id == job.tenant_id, QualityScorecard.enabled.is_(True),
                                                                    QualityScorecard.deleted_at.is_(None))) if quality.applies(sc, call, q_id)]  # fmt: skip
    needs = False
    for sc in cards:
        rv = db.scalar(select(CallQualityReview).where(CallQualityReview.tenant_id == call.tenant_id, CallQualityReview.call_id == call.id,
                                                       CallQualityReview.scorecard_id == sc.id))  # fmt: skip
        if rv is not None and rv.status in ("submitted", "in_review", "reopened"):
            continue  # a human owns it: never overwritten by a reprocess
        snap = quality.snapshot(quality.criteria(db, sc))
        if not snap:
            continue
        if rv is None:
            rv = CallQualityReview(tenant_id=call.tenant_id, call_id=call.id, scorecard_id=sc.id, scorecard_version=sc.version,
                                   criteria_snapshot=snap, agent_user_id=call.initiated_by_user_id, status="ai_draft")  # fmt: skip
            db.add(rv)
            db.flush()
        else:
            rv.scorecard_version, rv.criteria_snapshot = sc.version, snap
        needs = True
        if not (sc.ai_drafts and s.ai_enabled and ai.configured()):
            continue
        try:
            items, _usage = ai.draft_scores(s.ai_model, segs, snap)
        except ai.AiUnavailableError as exc:
            partial.append(f"Scorecard draft: {exc.message}")
            _log(job, "quality", f"failed: {exc.code}")
            continue
        db.execute(delete(CallQualityReviewItem).where(CallQualityReviewItem.tenant_id == call.tenant_id, CallQualityReviewItem.review_id == rv.id,
                                                       CallQualityReviewItem.source == "ai"))  # fmt: skip
        for it in items:
            db.add(CallQualityReviewItem(tenant_id=call.tenant_id, review_id=rv.id, criterion_code=it["code"], source="ai", score=it["score"],
                                         applicable=it["applicable"], insufficient_evidence=it["insufficient_evidence"],
                                         evidence_refs=it["segment_ids"], comment=it["comment"]))  # fmt: skip
        sc_res = quality.score(snap, items, sc.pass_threshold)
        rv.ai_overall, rv.ai_model = sc_res["overall"], s.ai_model
        _log(job, "quality", f"{sc.name}: AI draft {sc_res['overall']}")
    db.commit()
    return needs


# ------------------------------------------------------------------ retention


def purge_expired(db: Session, tenant_id: uuid.UUID, limit: int = 50) -> int:
    """Delete transcripts, AI results, labels and feedback of calls past retention.
    Submitted quality reviews (scores and comments) are kept; their evidence links break."""
    s = settings(db, tenant_id)
    ids = db.execute(text(
        "SELECT DISTINCT t.call_id FROM call_transcripts t JOIN telephony_calls c ON c.tenant_id = t.tenant_id AND c.id = t.call_id "
        "WHERE t.tenant_id = :t AND c.ended_at < now() - make_interval(days => :d) LIMIT :n"),
        {"t": tenant_id, "d": s.retention_days, "n": limit}).scalars().all()  # fmt: skip
    for cid in ids:
        delete_call_data(db, tenant_id, cid)
    return len(ids)


def delete_call_data(db: Session, tenant_id: uuid.UUID, call_id: uuid.UUID) -> None:
    for model in (
        CallIntelligenceFeedback,
        CallIntelligenceLabel,
        CallIntelligenceResult,
        CallTranscript,
    ):
        db.execute(delete(model).where(model.tenant_id == tenant_id, model.call_id == call_id))
