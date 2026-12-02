# ruff: noqa: E501
"""Privacy operations (Phase 20, ADR-2001): retention, legal hold, data-subject access and
erasure for CRM contacts, with evidence for every purge.

Rules:
* Four-eyes: a request is approved by a *different* member with ``privacy.manage``.
* Legal hold blocks every erasure and retention purge (recorded as ``skipped_legal_hold``).
* Erasure removes the contact's personal data from the lead, its notes/custom fields, call
  transcripts, AI results, voice-session turns, call notes, recordings (at the provider),
  campaign audiences and dialer queues. Aggregate call metadata stays (no personal data).
* A salted hash of the erased phone number keeps the person uncallable if re-imported;
  the number itself is not kept.
* Results contain counts only, never content. Failures are recorded for follow-up.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, ForbiddenError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_callcenter import CallCenterRecording
from app.db.models_crm import Lead
from app.db.models_ops import DataRequest, DeletionJob, PrivacySettings, PrivacySuppression
from app.db.session import set_rls_context
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.privacy")
EXPORT_TTL = timedelta(days=7)
RETENTION_EVERY = timedelta(hours=1)


def now() -> datetime:
    return datetime.now(UTC)


def phone_hash(tenant_id: uuid.UUID, phone: str) -> str:
    return hashlib.sha256(f"kvl-erased:{tenant_id}:{phone}".encode()).hexdigest()


def is_suppressed(db: Session, tenant_id: uuid.UUID, phone: str | None) -> bool:
    return (
        bool(phone)
        and db.get(PrivacySuppression, (tenant_id, phone_hash(tenant_id, phone or ""))) is not None
    )


def apply_suppression(db: Session, tenant_id: uuid.UUID, lead: Lead) -> None:
    """Called when a lead is created or imported: an erased contact stays do-not-contact."""
    if is_suppressed(db, tenant_id, lead.phone_e164):
        lead.do_not_contact, lead.dnc_at = True, now()
        lead.dnc_reason = "Previously erased at the contact's request"


def _mask(lead: Lead) -> str:
    name = (
        lead.display_name
        or " ".join(p for p in (lead.first_name, lead.last_name) if p)
        or "Contact"
    ).strip()
    initial = name[:1].upper() + "."
    phone = f" (…{lead.phone_e164[-4:]})" if lead.phone_e164 else ""
    return f"{initial} {name.split()[-1][:1].upper()}•••{phone}"[:120]


# ------------------------------------------------------------------ settings


def settings(db: Session, tenant_id: uuid.UUID) -> PrivacySettings:
    s = db.get(PrivacySettings, tenant_id)
    if s is None:
        s = PrivacySettings(tenant_id=tenant_id, legal_hold=False)
        db.add(s)
        db.flush()
    return s


def settings_out(s: PrivacySettings) -> dict[str, Any]:
    return {"transcript_retention_days": s.transcript_retention_days, "intelligence_retention_days": s.intelligence_retention_days,
            "call_metadata_retention_days": s.call_metadata_retention_days, "legal_hold": s.legal_hold,
            "legal_hold_reason": s.legal_hold_reason, "legal_hold_set_at": s.legal_hold_set_at.isoformat() if s.legal_hold_set_at else None}  # fmt: skip


def overview(ctx: TenantContext) -> dict[str, Any]:
    s = settings(ctx.db, ctx.tenant_id)
    rec = ctx.db.execute(
        text("SELECT recording_retention_days FROM callcenter_settings WHERE tenant_id = :t"),
        {"t": ctx.tenant_id},
    ).scalar()
    jobs = ctx.db.scalars(
        select(DeletionJob)
        .where(DeletionJob.tenant_id == ctx.tenant_id)
        .order_by(DeletionJob.created_at.desc())
        .limit(20)
    )
    ctx.db.commit()
    return {
        "settings": settings_out(s),
        "recording_retention_days": rec,
        "classification": CLASSIFICATION,
        "deletion_jobs": [
            {
                "id": str(j.id),
                "trigger": j.trigger,
                "status": j.status,
                "counts": j.counts,
                "error": j.error,
                "created_at": j.created_at.isoformat(),
            }
            for j in jobs
        ],
    }


def update_settings(ctx: TenantContext, data: dict[str, Any]) -> dict[str, Any]:
    s = settings(ctx.db, ctx.tenant_id)
    changed: dict[str, Any] = {}
    for k in (
        "transcript_retention_days",
        "intelligence_retention_days",
        "call_metadata_retention_days",
    ):
        if k in data and getattr(s, k) != data[k]:
            changed[k] = {"from": getattr(s, k), "to": data[k]}
            setattr(s, k, data[k])
    if "legal_hold" in data and data["legal_hold"] != s.legal_hold:
        reason = (data.get("legal_hold_reason") or "").strip()
        if len(reason) < 5:
            raise AppError(
                "Give a reason (at least 5 characters) for changing the legal hold.",
                code="reason_required",
            )
        s.legal_hold, s.legal_hold_reason = bool(data["legal_hold"]), reason[:300]
        s.legal_hold_set_by, s.legal_hold_set_at = ctx.user_id, now()
        changed["legal_hold"] = {"to": s.legal_hold, "reason": reason[:300]}
    s.updated_by = ctx.user_id
    if changed:
        record_tenant_event(
            ctx.db,
            ctx.tenant_id,
            "privacy.settings_changed",
            actor_user_id=ctx.user_id,
            resource_type="privacy",
            details=changed,
        )
    ctx.db.commit()
    return settings_out(s)


# ------------------------------------------------------------------ data-subject requests


def _req_out(r: DataRequest) -> dict[str, Any]:
    return {"id": str(r.id), "kind": r.kind, "lead_id": str(r.lead_id), "subject": r.subject_label, "verification": r.verification,
            "reason": r.reason, "status": r.status, "requested_by": str(r.requested_by) if r.requested_by else None,
            "decided_by": str(r.decided_by) if r.decided_by else None, "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "result": r.result, "export_available": bool(r.export_content) and bool(r.export_expires_at and r.export_expires_at > now()),
            "export_expires_at": r.export_expires_at.isoformat() if r.export_expires_at else None, "created_at": r.created_at.isoformat()}  # fmt: skip


def list_requests(ctx: TenantContext) -> list[dict[str, Any]]:
    return [
        _req_out(r)
        for r in ctx.db.scalars(
            select(DataRequest)
            .where(DataRequest.tenant_id == ctx.tenant_id)
            .order_by(DataRequest.created_at.desc())
            .limit(200)
        )
    ]


def create_request(
    ctx: TenantContext, *, kind: str, lead_id: uuid.UUID, verification: str, reason: str | None
) -> dict[str, Any]:
    lead = ctx.db.scalar(select(Lead).where(Lead.tenant_id == ctx.tenant_id, Lead.id == lead_id))
    if lead is None:
        raise NotFoundError("Contact not found.", code="lead_not_found")
    r = DataRequest(tenant_id=ctx.tenant_id, kind=kind, lead_id=lead.id, subject_label=_mask(lead), verification=verification.strip()[:300],
                    reason=(reason or "").strip()[:300] or None, status="pending_approval", requested_by=ctx.user_id, result={})  # fmt: skip
    ctx.db.add(r)
    ctx.db.flush()
    record_tenant_event(ctx.db, ctx.tenant_id, "privacy.request_created", actor_user_id=ctx.user_id, resource_type="data_request", resource_id=r.id,
                        details={"kind": kind})  # fmt: skip
    ctx.db.commit()
    return _req_out(r)


def decide(ctx: TenantContext, request_id: uuid.UUID, *, approve: bool) -> dict[str, Any]:
    db = ctx.db
    r = db.scalar(
        select(DataRequest)
        .where(DataRequest.tenant_id == ctx.tenant_id, DataRequest.id == request_id)
        .with_for_update()
    )
    if r is None:
        raise NotFoundError("Request not found.", code="request_not_found")
    if r.status != "pending_approval":
        raise ConflictError("This request was already decided.", code="request_decided")
    if r.requested_by == ctx.user_id:
        raise ForbiddenError(
            "A different admin must approve this request.", code="four_eyes_required"
        )
    r.decided_by, r.decided_at = ctx.user_id, now()
    if not approve:
        r.status = "rejected"
    elif r.kind == "access":
        _execute_access(db, r)
    else:
        _execute_erasure(db, r)
    record_tenant_event(db, ctx.tenant_id, "privacy.request_decided", actor_user_id=ctx.user_id, resource_type="data_request", resource_id=r.id,
                        details={"kind": r.kind, "approved": approve, "status": r.status, "result": r.result})  # fmt: skip
    db.commit()
    return _req_out(r)


def _rows(db: Session, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(m) for m in db.execute(text(sql), params).mappings().all()]


def _calls(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            text("SELECT id FROM telephony_calls WHERE tenant_id = :t AND contact_id = :l"),
            {"t": tenant_id, "l": lead_id},
        )
    )


def _execute_access(db: Session, r: DataRequest) -> None:
    t, lid = r.tenant_id, r.lead_id
    lead = _rows(db, """SELECT first_name, last_name, display_name, phone_e164, email, company_name, job_title, website, address, source,
                               status, consent_status, consent_source, consent_at, do_not_contact, dnc_reason, created_at, archived_at
                          FROM leads WHERE tenant_id = :t AND id = :l""", t=t, l=lid)  # fmt: skip
    if not lead:
        r.status, r.result = "failed", {"error": "contact no longer exists"}
        return
    calls = _calls(db, t, lid)
    export = {
        "generated_at": now().isoformat(),
        "contact": lead[0],
        "notes": _rows(
            db,
            "SELECT body, created_at FROM lead_notes WHERE tenant_id = :t AND lead_id = :l ORDER BY created_at",
            t=t,
            l=lid,
        ),
        "custom_fields": _rows(
            db,
            """SELECT d.label, v.value FROM lead_custom_field_values v JOIN lead_custom_field_definitions d ON d.id = v.field_id
                                       WHERE v.tenant_id = :t AND v.lead_id = :l""",
            t=t,
            l=lid,
        ),
        "activity": _rows(
            db,
            "SELECT event_type, created_at FROM lead_activity_events WHERE tenant_id = :t AND lead_id = :l ORDER BY created_at",
            t=t,
            l=lid,
        ),
        "calls": _rows(
            db,
            """SELECT direction, normalized_status, start_requested_at, answered_at, ended_at, duration_seconds
                                FROM telephony_calls WHERE tenant_id = :t AND contact_id = :l ORDER BY start_requested_at""",
            t=t,
            l=lid,
        ),
        "transcripts": _rows(
            db,
            """SELECT tr.call_id, s.speaker_label AS speaker, s.redacted_text, s.start_ms FROM transcript_segments s
                                      JOIN call_transcripts tr ON tr.id = s.transcript_id
                                     WHERE tr.tenant_id = :t AND tr.call_id = ANY(:c) AND tr.is_current ORDER BY tr.call_id, s.start_ms""",
            t=t,
            c=calls,
        )
        if calls
        else [],
        "ai_summaries": _rows(
            db,
            """SELECT call_id, result_type, summary_text, created_at FROM call_intelligence_results
                                       WHERE tenant_id = :t AND call_id = ANY(:c) AND is_current""",
            t=t,
            c=calls,
        )
        if calls
        else [],
    }
    r.export_content = json.dumps(export, default=str, indent=1).encode()
    r.export_expires_at = now() + EXPORT_TTL
    r.status = "completed"
    r.result = {
        k: (len(v) if isinstance(v, list) else 1) for k, v in export.items() if k != "generated_at"
    }


def download_export(ctx: TenantContext, request_id: uuid.UUID) -> tuple[bytes, str]:
    r = ctx.db.scalar(
        select(DataRequest).where(
            DataRequest.tenant_id == ctx.tenant_id, DataRequest.id == request_id
        )
    )
    if r is None or not r.export_content or not r.export_expires_at or r.export_expires_at <= now():
        raise NotFoundError("No export available (it may have expired).", code="export_not_found")
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "privacy.export_downloaded",
        actor_user_id=ctx.user_id,
        resource_type="data_request",
        resource_id=r.id,
    )
    ctx.db.commit()
    return r.export_content, f"data-request-{str(r.id)[:8]}.json"


def _held(db: Session, tenant_id: uuid.UUID) -> bool:
    return settings(db, tenant_id).legal_hold


def _execute_erasure(db: Session, r: DataRequest) -> None:
    t, lid = r.tenant_id, r.lead_id
    if _held(db, t):
        r.status, r.result = "blocked", {"reason": "legal_hold"}
        db.add(
            DeletionJob(
                tenant_id=t,
                trigger="erasure",
                data_request_id=r.id,
                status="skipped_legal_hold",
                counts={},
            )
        )
        return
    lead = db.scalar(select(Lead).where(Lead.tenant_id == t, Lead.id == lid).with_for_update())
    if lead is None:
        r.status, r.result = "failed", {"error": "contact no longer exists"}
        return
    counts: dict[str, int] = {}
    failures: list[str] = []
    calls = _calls(db, t, lid)

    def run(key: str, sql: str, **p: Any) -> None:
        counts[key] = counts.get(key, 0) + int(
            getattr(db.execute(text(sql), {"t": t, **p}), "rowcount", 0) or 0
        )

    if calls:
        # Recordings first: they live at the provider. A failure is recorded, never hidden.
        for rec in db.scalars(select(CallCenterRecording).where(CallCenterRecording.tenant_id == t, CallCenterRecording.call_id.in_(calls),
                                                                CallCenterRecording.status != "deleted")):  # fmt: skip
            from app.services.callcenter.conference import delete_recording

            if delete_recording(db, rec, "erasure"):
                counts["recordings"] = counts.get("recordings", 0) + 1
            else:
                failures.append(f"recording {str(rec.id)[:8]} could not be deleted at the provider")
        run(
            "transcript_segments",
            "DELETE FROM transcript_segments WHERE transcript_id IN (SELECT id FROM call_transcripts WHERE tenant_id = :t AND call_id = ANY(:c))",
            c=calls,
        )
        run(
            "transcripts",
            "DELETE FROM call_transcripts WHERE tenant_id = :t AND call_id = ANY(:c)",
            c=calls,
        )
        for table, key in (("call_intelligence_feedback", "ai_feedback"), ("call_intelligence_labels", "ai_labels"),
                           ("call_intelligence_results", "ai_results")):  # fmt: skip
            run(key, f"DELETE FROM {table} WHERE tenant_id = :t AND call_id = ANY(:c)", c=calls)  # noqa: S608 (constant table names)
        run(
            "quality_review_items",
            "DELETE FROM call_quality_review_items WHERE review_id IN (SELECT id FROM call_quality_reviews WHERE tenant_id = :t AND call_id = ANY(:c))",
            c=calls,
        )
        run(
            "quality_reviews",
            "DELETE FROM call_quality_reviews WHERE tenant_id = :t AND call_id = ANY(:c)",
            c=calls,
        )
        run(
            "voice_turns",
            "DELETE FROM voice_turns WHERE tenant_id = :t AND session_id IN (SELECT id FROM voice_sessions WHERE tenant_id = :t AND call_id = ANY(:c))",
            c=calls,
        )
        run(
            "call_notes",
            "DELETE FROM call_notes WHERE tenant_id = :t AND call_id = ANY(:c)",
            c=calls,
        )
        run(
            "calls_anonymized",
            "UPDATE telephony_calls SET destination = '[erased]', from_e164 = CASE WHEN direction = 'inbound' THEN NULL ELSE from_e164 END WHERE tenant_id = :t AND id = ANY(:c)",
            c=calls,
        )
    run("lead_notes", "DELETE FROM lead_notes WHERE tenant_id = :t AND lead_id = :l", l=lid)
    run(
        "custom_fields",
        "DELETE FROM lead_custom_field_values WHERE tenant_id = :t AND lead_id = :l",
        l=lid,
    )
    run(
        "campaign_audience",
        "UPDATE campaign_audience_records SET phone_e164 = NULL, first_name = NULL WHERE tenant_id = :t AND lead_id = :l",
        l=lid,
    )
    run(
        "dialer_queue",
        "UPDATE campaign_execution_jobs SET phone_e164 = NULL, first_name = NULL WHERE tenant_id = :t AND lead_id = :l",
        l=lid,
    )
    run(
        "favorites",
        "DELETE FROM dialer_favorites WHERE tenant_id = :t AND (lead_id = :l OR destination = :p)",
        l=lid,
        p=lead.phone_e164 or "",
    )
    if lead.phone_e164 and db.get(PrivacySuppression, (t, phone_hash(t, lead.phone_e164))) is None:
        db.add(PrivacySuppression(tenant_id=t, phone_hash=phone_hash(t, lead.phone_e164)))
    for f in ("first_name", "last_name", "phone_e164", "email", "company_name", "job_title", "website", "source_detail", "consent_source",
              "next_action_note"):  # fmt: skip
        setattr(lead, f, None)
    lead.address, lead.display_name = {}, "Erased contact"
    lead.do_not_contact, lead.dnc_at, lead.dnc_reason = (
        True,
        now(),
        "Erased at the contact's request",
    )
    lead.archived_at = lead.archived_at or now()
    counts["lead"] = 1
    status = "failed" if failures else "completed"
    db.add(
        DeletionJob(
            tenant_id=t,
            trigger="erasure",
            data_request_id=r.id,
            status=status,
            counts=counts,
            error="; ".join(failures)[:300] or None,
        )
    )
    r.status, r.result = status, {**counts, **({"failures": failures} if failures else {})}


# ------------------------------------------------------------------ retention worker


def enforce_retention(db: Session, tenant_id: uuid.UUID) -> DeletionJob | None:
    last = db.scalar(select(DeletionJob.created_at).where(DeletionJob.tenant_id == tenant_id, DeletionJob.trigger == "retention")
                     .order_by(DeletionJob.created_at.desc()).limit(1))  # fmt: skip
    s = settings(db, tenant_id)
    if last and now() - last < (timedelta(days=1) if s.legal_hold else RETENTION_EVERY):
        return None
    if s.legal_hold:
        job = DeletionJob(
            tenant_id=tenant_id, trigger="retention", status="skipped_legal_hold", counts={}
        )
        db.add(job)
        return job
    counts: dict[str, int] = {}

    def run(key: str, sql: str, days: int | None) -> None:
        if days:
            res = db.execute(text(sql), {"t": tenant_id, "cut": now() - timedelta(days=days)})
            counts[key] = int(getattr(res, "rowcount", 0) or 0)

    run(
        "transcript_segments",
        "DELETE FROM transcript_segments WHERE transcript_id IN (SELECT id FROM call_transcripts WHERE tenant_id = :t AND created_at < :cut)",
        s.transcript_retention_days,
    )
    run(
        "transcripts",
        "DELETE FROM call_transcripts WHERE tenant_id = :t AND created_at < :cut",
        s.transcript_retention_days,
    )
    run(
        "ai_feedback",
        "DELETE FROM call_intelligence_feedback WHERE tenant_id = :t AND result_id IN (SELECT id FROM call_intelligence_results WHERE tenant_id = :t AND created_at < :cut)",
        s.intelligence_retention_days,
    )
    run(
        "ai_labels",
        "DELETE FROM call_intelligence_labels WHERE tenant_id = :t AND result_id IN (SELECT id FROM call_intelligence_results WHERE tenant_id = :t AND created_at < :cut)",
        s.intelligence_retention_days,
    )
    run(
        "ai_results",
        "DELETE FROM call_intelligence_results WHERE tenant_id = :t AND created_at < :cut",
        s.intelligence_retention_days,
    )
    run("calls_anonymized", "UPDATE telephony_calls SET destination = '[expired]', from_e164 = NULL WHERE tenant_id = :t AND ended_at < :cut AND destination <> '[expired]'",
        s.call_metadata_retention_days)  # fmt: skip
    job = DeletionJob(tenant_id=tenant_id, trigger="retention", status="completed", counts=counts)
    db.add(job)
    return job


def clear_expired_exports(db: Session, tenant_id: uuid.UUID) -> int:
    n = 0
    for r in db.scalars(
        select(DataRequest).where(
            DataRequest.tenant_id == tenant_id,
            DataRequest.export_content.is_not(None),
            DataRequest.export_expires_at <= now(),
        )
    ):
        r.export_content = None
        n += 1
    return n


def run_once(db_factory: Any) -> str | None:
    db = db_factory()
    did = None
    try:
        tenants = [r[0] for r in db.execute(text("SELECT kvl_privacy_due_tenants()")).all()]
        db.commit()
        for tid in tenants:
            try:
                set_rls_context(db, tenant_id=str(tid))
                job = enforce_retention(db, tid)
                n = clear_expired_exports(db, tid)
                db.commit()
                if job is not None or n:
                    did = "privacy"
            except Exception:
                logger.exception("privacy_tick_failed", extra={"tenant_id": str(tid)})
                db.rollback()
                try:  # record the failure as evidence for follow-up
                    set_rls_context(db, tenant_id=str(tid))
                    db.add(
                        DeletionJob(
                            tenant_id=tid,
                            trigger="retention",
                            status="failed",
                            counts={},
                            error="retention run failed; see logs",
                        )
                    )
                    db.commit()
                except Exception:
                    db.rollback()
        return did
    finally:
        db.close()


CLASSIFICATION: list[dict[str, str]] = [
    {"class": "Restricted", "examples": "Passwords (hashed), MFA secrets, provider credentials, recordings, transcripts, incident evidence",
     "rules": "Encrypted or hashed at rest; never logged; signed short-lived access only; audited access; retention per policy"},
    {"class": "Confidential", "examples": "Contacts, call metadata, AI summaries, invoices, usage, workspace configuration",
     "rules": "Workspace-isolated (RLS); permissioned exports; retention per policy; erasure on verified request"},
    {"class": "Internal", "examples": "Operational settings, aggregate metrics, non-sensitive docs", "rules": "Staff and members only"},
    {"class": "Public", "examples": "Approved marketing material", "rules": "No restriction"},
]  # fmt: skip
