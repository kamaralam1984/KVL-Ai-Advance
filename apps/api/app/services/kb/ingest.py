"""Ingestion pipeline & worker (Phase 9.5/9.6, spec §3.5), ADR-901.

Stages: extracting → normalizing → chunking → embedding → indexing → ready.

- Durable: jobs live in `kb_jobs`; a crashed worker's lease expires and another worker
  re-claims the job (`kvl_kb_claim_job`).
- Idempotent: a retry first deletes the version's chunks, so vectors are never doubled.
- Atomic swap (9.6): the document's `current_version_id` moves to the new version only
  after every chunk is stored, in one transaction; search always filters on it, so a
  half-built version is never visible. The previous version is marked superseded and
  its chunks are dropped (the file is kept for rollback/reprocess).
- Failures: extraction problems are permanent (actionable message, no retry);
  embedding/provider problems retry with exponential backoff up to `max_attempts`,
  then the job is dead-lettered. A document that already has a ready version stays
  searchable on that version.
- Cancellation is honoured between stages.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models_kb import KbChunk, KbDocument, KbDocumentVersion, KbIngestionEvent, KbJob
from app.db.session import set_rls_context
from app.services.kb.chunk import CHUNKER_VERSION, chunk
from app.services.kb.embeddings import Embedder, EmbeddingError, get_embedder
from app.services.kb.extract import EXTRACTOR_VERSION, ExtractionError, extract
from app.services.kb.storage import KnowledgeStorage, StorageError, get_storage

logger = logging.getLogger("kvl.kb")
BACKOFF_BASE_S: Final = 30


class Cancelled(Exception):  # noqa: N818 - control flow, not an error
    pass


def now() -> datetime:
    return datetime.now(UTC)


def claim(db: Session, lease_seconds: int | None = None) -> tuple[uuid.UUID, uuid.UUID] | None:
    lease = lease_seconds or get_settings().kb_job_timeout_seconds
    row = db.execute(
        text("SELECT tenant_id, job_id FROM kvl_kb_claim_job(:s)"), {"s": lease}
    ).first()
    db.commit()
    return (row[0], row[1]) if row else None


def _event(db: Session, job: KbJob, event_type: str, **details: Any) -> None:
    db.add(
        KbIngestionEvent(
            tenant_id=job.tenant_id, job_id=job.id, event_type=event_type, details=details
        )
    )


def _stage(db: Session, job: KbJob, doc: KbDocument, stage: str) -> None:
    db.refresh(job, ["cancel_requested"])
    if job.cancel_requested:
        raise Cancelled
    job.stage = stage
    job.stage_timestamps = {**(job.stage_timestamps or {}), stage: now().isoformat()}
    if doc.current_version_id is None:
        doc.status = stage  # first version: the document shows live progress
    _event(db, job, f"stage.{stage}")
    db.commit()


def process(
    db: Session,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    storage: KnowledgeStorage | None = None,
    embedder: Embedder | bool | None = True,
) -> str:
    """Run one claimed job. Returns the final job status. `embedder=True` means
    "use the configured one" (None when no key: keyword-only)."""
    set_rls_context(db, tenant_id=str(tenant_id))
    job = db.get(KbJob, job_id)
    if job is None or job.tenant_id != tenant_id:
        return "missing"
    doc = db.get(KbDocument, job.document_id) if job.document_id else None
    version = db.get(KbDocumentVersion, job.version_id) if job.version_id else None
    if doc is None or version is None:
        job.status, job.safe_error = "cancelled", "The document no longer exists."
        db.commit()
        return job.status
    store = storage or get_storage()
    emb: Embedder | None = get_embedder() if embedder is True else (embedder or None)
    settings = get_settings()
    try:
        _stage(db, job, doc, "extracting")
        data = store.get(tenant_id, version.storage_key)
        extracted = extract(
            doc.source_type,
            data,
            max_pages=settings.kb_max_document_pages,
            max_rows=settings.kb_max_csv_rows,
        )
        _stage(db, job, doc, "normalizing")  # normalisation happens inside extraction
        _stage(db, job, doc, "chunking")
        chunks = chunk(
            extracted,
            max_tokens=settings.kb_max_chunk_tokens,
            overlap_tokens=settings.kb_chunk_overlap_tokens,
        )
        _stage(db, job, doc, "embedding")
        vectors: list[list[float]] | None = None
        if emb is not None and chunks:
            vectors = emb.embed([c.text for c in chunks], "document")
        _stage(db, job, doc, "indexing")
        db.execute(
            delete(KbChunk).where(KbChunk.tenant_id == tenant_id, KbChunk.version_id == version.id)
        )
        info = emb.info() if emb is not None else None
        for i, c in enumerate(chunks):
            db.add(
                KbChunk(
                    tenant_id=tenant_id,
                    document_id=doc.id,
                    version_id=version.id,
                    collection_id=doc.collection_id,
                    chunk_index=c.index,
                    content=c.text,
                    token_estimate=c.tokens,
                    anchors=c.anchors,
                    embedding=vectors[i] if vectors else None,
                    embedding_model=info.model if vectors and info else None,
                    embedding_dimension=info.dimension if vectors and info else None,
                )
            )
        # ---- atomic swap (one transaction) ----
        previous = doc.current_version_id
        version.status, version.ready_at, version.chunk_count = "ready", now(), len(chunks)
        version.extraction = {
            **extracted.summary(),
            "embedding": "stored" if vectors else "skipped_no_key",
        }
        version.processing_version = f"{EXTRACTOR_VERSION}+{CHUNKER_VERSION}"
        version.embedding_model = info.model if vectors and info else None
        if previous and previous != version.id:
            db.execute(
                update(KbDocumentVersion)
                .where(KbDocumentVersion.tenant_id == tenant_id, KbDocumentVersion.id == previous)
                .values(status="superseded")
            )
            db.execute(
                delete(KbChunk).where(
                    KbChunk.tenant_id == tenant_id, KbChunk.version_id == previous
                )
            )
        doc.current_version_id = version.id
        doc.status, doc.safe_error = "ready", None
        job.status, job.stage, job.lease_until, job.error_code, job.safe_error = (
            "succeeded",
            "ready",
            None,
            None,
            None,
        )
        job.stage_timestamps = {**(job.stage_timestamps or {}), "ready": now().isoformat()}
        _event(
            db,
            job,
            "job.succeeded",
            chunks=len(chunks),
            embedded=bool(vectors),
            warnings=len(extracted.warnings),
        )
        db.commit()
        return job.status
    except Cancelled:
        db.rollback()
        _finish(db, job, doc, version, "cancelled", "cancelled", "Cancelled.", permanent=True)
    except (ExtractionError, StorageError) as exc:
        db.rollback()
        _finish(db, job, doc, version, "failed", "extraction_failed", str(exc), permanent=True)
    except EmbeddingError as exc:
        db.rollback()
        _finish(db, job, doc, version, "failed", exc.code, exc.message, permanent=not exc.retryable)
    except Exception:
        db.rollback()
        logger.exception("kb_job_crashed", extra={"job_id": str(job_id)})
        _finish(
            db,
            job,
            doc,
            version,
            "failed",
            "internal_error",
            "Processing failed unexpectedly.",
            permanent=False,
        )
    db.refresh(job)
    return job.status


def _finish(
    db: Session,
    job: KbJob,
    doc: KbDocument,
    version: KbDocumentVersion,
    status: str,
    code: str,
    message: str,
    *,
    permanent: bool,
) -> None:
    db.refresh(job)
    db.refresh(doc)
    db.refresh(version)
    db.execute(
        delete(KbChunk).where(KbChunk.tenant_id == job.tenant_id, KbChunk.version_id == version.id)
    )
    retry = not permanent and job.attempt_count < job.max_attempts
    job.error_code, job.safe_error, job.lease_until = code, message[:300], None
    if retry:
        job.status = "queued"
        job.run_after = now() + timedelta(seconds=BACKOFF_BASE_S * 2 ** (job.attempt_count - 1))
        _event(db, job, "job.retry_scheduled", code=code, attempt=job.attempt_count)
    else:
        job.status = status if status == "cancelled" or permanent else "dead"
        version.status = "cancelled" if status == "cancelled" else "failed"
        version.extraction = {**(version.extraction or {}), "error": message[:300]}
        if doc.current_version_id is None:
            doc.status = "cancelled" if status == "cancelled" else "failed"
            doc.safe_error = message[:300]
        else:  # the previous version stays searchable
            doc.status = "ready"
            doc.safe_error = f"The latest version could not be processed: {message}"[:300]
        _event(db, job, f"job.{job.status}", code=code)
    db.commit()


def run_once(db_factory: Any, **kwargs: Any) -> str | None:
    """Claim and process one job. Returns its status, or None when idle."""
    db = db_factory()
    try:
        claimed = claim(db)
        if claimed is None:
            return None
        return process(db, claimed[0], claimed[1], **kwargs)
    finally:
        db.close()


def worker_loop(db_factory: Any, *, idle_sleep_s: float = 1.0, stop: Any = None) -> None:
    logger.info("kb_worker_started")
    while stop is None or not stop.is_set():
        try:
            status = run_once(db_factory)
        except Exception:
            logger.exception("kb_worker_error")
            status = None
        if status is None:
            time.sleep(idle_sleep_s)


# ------------------------------------------------------------------ job control (API)


def retry_job(db: Session, tenant_id: uuid.UUID, job: KbJob) -> KbJob:
    if job.status not in ("failed", "dead", "cancelled"):
        from app.core.errors import AppError

        raise AppError("Only failed or cancelled jobs can be retried.", code="kb_job_not_retryable")
    job.status, job.attempt_count, job.run_after = "queued", 0, now()
    job.cancel_requested, job.error_code, job.safe_error, job.lease_until = False, None, None, None
    doc = db.get(KbDocument, job.document_id) if job.document_id else None
    version = db.get(KbDocumentVersion, job.version_id) if job.version_id else None
    if version is not None:
        version.status = "processing"
    if doc is not None and doc.current_version_id is None:
        doc.status, doc.safe_error = "queued", None
    return job


def cancel_job(db: Session, job: KbJob) -> KbJob:
    if job.status == "queued":
        job.status, job.safe_error = "cancelled", "Cancelled."
        version = db.get(KbDocumentVersion, job.version_id) if job.version_id else None
        doc = db.get(KbDocument, job.document_id) if job.document_id else None
        if version is not None:
            version.status = "cancelled"
        if doc is not None and doc.current_version_id is None:
            doc.status = "cancelled"
    elif job.status == "running":
        job.cancel_requested = True  # honoured at the next stage boundary
    else:
        from app.core.errors import AppError

        raise AppError("This job has already finished.", code="kb_job_finished")
    return job


def latest_jobs(db: Session, tenant_id: uuid.UUID, limit: int = 50) -> list[KbJob]:
    return list(
        db.scalars(
            select(KbJob)
            .where(KbJob.tenant_id == tenant_id)
            .order_by(KbJob.created_at.desc())
            .limit(limit)
        )
    )
