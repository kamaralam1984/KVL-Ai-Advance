"""Knowledge documents (Phase 9.3, spec §3.4, §3.13).

- Uploads are validated by extension *and* content (magic bytes / UTF-8), size-capped,
  hashed (SHA-256) and stored through the storage adapter; nothing is parsed here.
- Duplicate content is reported (409 with the existing documents) unless the caller
  explicitly allows it; it is never silently merged.
- Every new file or reprocess creates a new version and an ingestion job; the
  document's searchable version changes only when the job finishes (9.6).
- Delete removes the document row (versions and chunks cascade, so vectors go too),
  the stored files and pending jobs, in that order of safety.
"""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final

from sqlalchemy import func, or_, select, update

from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_kb import (
    KbChunk,
    KbCollection,
    KbDocument,
    KbDocumentVersion,
    KbJob,
)
from app.services.kb.access import get_collection, visible
from app.services.kb.storage import get_storage
from app.services.tenant_audit import record_tenant_event

EXTENSIONS: Final = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "markdown",
    ".markdown": "markdown",
    ".csv": "csv",
    ".html": "html",
    ".htm": "html",
}
MIME: Final = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "markdown": "text/markdown",
    "csv": "text/csv",
    "html": "text/html",
    "text": "text/plain",
}
MAX_TAGS: Final = 20
MAX_TEXT_CHARS: Final = 500_000
PREVIEW_CHARS: Final = 20_000
ACTIVE_JOB: Final = ("queued", "running")


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, doc: KbDocument, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="kb_document",
        resource_id=doc.id,
        details=details,
    )


# ------------------------------------------------------------------ validation


class DuplicateDocumentError(AppError):
    """Same content already exists: shown to the user, never merged silently."""

    status_code = 409
    code = "kb_duplicate"


@dataclass(frozen=True)
class Upload:
    source_type: str
    data: bytes
    source_name: str | None
    content_hash: str


def sniff(filename: str, data: bytes) -> str:
    """Source type from the extension, confirmed by the content. Raises on mismatch."""
    name = (filename or "").strip().lower()
    ext = name[name.rfind(".") :] if "." in name else ""
    kind = EXTENSIONS.get(ext)
    if kind is None:
        raise AppError(
            "Unsupported file type. Use PDF, DOCX, TXT, Markdown, CSV or HTML.",
            code="kb_unsupported_type",
        )
    if kind == "pdf":
        if not data.startswith(b"%PDF-"):
            raise AppError("This file is not a valid PDF.", code="kb_invalid_file")
    elif kind == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise AppError("This file is not a valid DOCX.", code="kb_invalid_file")
        except zipfile.BadZipFile:
            raise AppError("This file is not a valid DOCX.", code="kb_invalid_file") from None
    else:
        if b"\x00" in data[:8192]:
            raise AppError("This text file contains binary data.", code="kb_invalid_file")
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AppError("Text files must be UTF-8 encoded.", code="kb_invalid_file") from None
    return kind


def validate_upload(filename: str, data: bytes) -> Upload:
    limit = get_settings().kb_max_upload_bytes
    if not data:
        raise AppError("The file is empty.", code="kb_invalid_file")
    if len(data) > limit:
        raise AppError(
            f"Files are limited to {limit // (1024 * 1024)} MB.", code="kb_file_too_large"
        )
    kind = sniff(filename, data)
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1][:255] or None
    return Upload(kind, data, name, hashlib.sha256(data).hexdigest())


def _meta(values: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "title" in values and values["title"] is not None:
        title = " ".join(str(values["title"]).split())
        if not 1 <= len(title) <= 200:
            raise AppError("Title must be 1 to 200 characters.", code="invalid_document")
        out["title"] = title
    if "language" in values:
        lang = values["language"] or None
        if lang is not None and lang not in ("en", "hi", "multi"):
            raise AppError("Language must be en, hi or multi.", code="invalid_document")
        out["language"] = lang
    if "tags" in values and values["tags"] is not None:
        tags = sorted(
            {" ".join(str(t).split()).lower()[:40] for t in values["tags"] if str(t).strip()}
        )
        if len(tags) > MAX_TAGS:
            raise AppError(f"At most {MAX_TAGS} tags.", code="invalid_document")
        out["tags"] = tags
    if "priority" in values and values["priority"] is not None:
        p = int(values["priority"])
        if not 0 <= p <= 100:
            raise AppError("Priority must be 0 to 100.", code="invalid_document")
        out["priority"] = p
    if "review_by" in values:
        rb = values["review_by"]
        if rb is not None and not isinstance(rb, date):
            raise AppError("Review date must be a date.", code="invalid_document")
        out["review_by"] = rb
    return out


def duplicates(ctx: TenantContext, content_hash: str) -> list[KbDocument]:
    return list(
        ctx.db.scalars(
            visible_docs(ctx, select(KbDocument)).where(KbDocument.content_hash == content_hash)
        )
    )


def visible_docs(ctx: TenantContext, stmt: Any) -> Any:
    """Documents whose collection the user may see."""
    allowed = visible(ctx, select(KbCollection.id))
    return stmt.where(KbDocument.tenant_id == ctx.tenant_id, KbDocument.collection_id.in_(allowed))


def get_document(ctx: TenantContext, document_id: uuid.UUID) -> KbDocument:
    doc: KbDocument | None = ctx.db.scalar(
        visible_docs(ctx, select(KbDocument)).where(KbDocument.id == document_id)
    )
    if doc is None:
        raise NotFoundError("Document not found.", code="kb_document_not_found")
    return doc


# ------------------------------------------------------------------ create


def _enqueue(
    ctx: TenantContext, doc: KbDocument, version: KbDocumentVersion, job_type: str
) -> KbJob:
    # One active job per document: a newer request supersedes queued ones.
    ctx.db.execute(
        update(KbJob)
        .where(
            KbJob.tenant_id == ctx.tenant_id, KbJob.document_id == doc.id, KbJob.status == "queued"
        )
        .values(status="cancelled", safe_error="Superseded by a newer request.")
    )
    job = KbJob(
        tenant_id=ctx.tenant_id,
        document_id=doc.id,
        version_id=version.id,
        job_type=job_type,
        status="queued",
        max_attempts=get_settings().kb_retry_limit,
        created_by=ctx.user_id,
    )
    ctx.db.add(job)
    doc.status, doc.safe_error = "queued", None
    return job


def _new_version(
    ctx: TenantContext, doc: KbDocument, upload: Upload, storage_key: str | None = None
) -> KbDocumentVersion:
    number = (
        int(
            ctx.db.scalar(
                select(func.coalesce(func.max(KbDocumentVersion.version_number), 0)).where(
                    KbDocumentVersion.tenant_id == ctx.tenant_id,
                    KbDocumentVersion.document_id == doc.id,
                )
            )
            or 0
        )
        + 1
    )
    key = storage_key or get_storage().put(
        ctx.tenant_id, doc.id, number, upload.content_hash, upload.data
    )
    v = KbDocumentVersion(
        tenant_id=ctx.tenant_id,
        document_id=doc.id,
        version_number=number,
        storage_key=key,
        content_hash=upload.content_hash,
        size_bytes=len(upload.data),
        mime_type=MIME[upload.source_type],
        status="processing",
        created_by=ctx.user_id,
    )
    ctx.db.add(v)
    ctx.db.flush()
    return v


def create(
    ctx: TenantContext,
    collection_id: uuid.UUID,
    upload: Upload,
    meta: dict[str, Any],
    *,
    allow_duplicate: bool = False,
) -> KbDocument:
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    if c.status != "active":
        raise AppError(
            "Restore the collection before adding documents.", code="kb_collection_archived"
        )
    if not allow_duplicate:
        dups = duplicates(ctx, upload.content_hash)
        if dups:
            raise DuplicateDocumentError(
                "This content is already in the knowledge base.",
                details={"documents": [{"id": str(d.id), "title": d.title} for d in dups[:5]]},
            )
    data = _meta(meta)
    doc = KbDocument(
        tenant_id=ctx.tenant_id,
        collection_id=c.id,
        title=data.pop("title", None) or upload.source_name or "Untitled",
        source_type=upload.source_type,
        source_name=upload.source_name,
        content_hash=upload.content_hash,
        size_bytes=len(upload.data),
        created_by=ctx.user_id,
        status="queued",
        **data,
    )
    ctx.db.add(doc)
    ctx.db.flush()
    version = _new_version(ctx, doc, upload)
    _enqueue(ctx, doc, version, "ingest")
    _audit(ctx, "kb.document.created", doc, source_type=doc.source_type, size_bytes=doc.size_bytes)
    ctx.db.commit()
    return doc


def text_upload(title: str, body: str) -> Upload:
    text = (body or "").replace("\r\n", "\n").strip()
    if not text:
        raise AppError("Write some text first.", code="invalid_document")
    if len(text) > MAX_TEXT_CHARS:
        raise AppError(
            f"Pasted text is limited to {MAX_TEXT_CHARS:,} characters.", code="invalid_document"
        )
    data = text.encode("utf-8")
    if len(data) > get_settings().kb_max_upload_bytes:
        raise AppError("The text is too large.", code="kb_file_too_large")
    return Upload("text", data, None, hashlib.sha256(data).hexdigest())


def add_version(ctx: TenantContext, document_id: uuid.UUID, upload: Upload) -> KbDocument:
    """Replace the file: a new version is processed; the old one stays searchable until
    the new one is ready (atomic swap in 9.6)."""
    ctx.require("kb.manage")
    doc = get_document(ctx, document_id)
    if doc.archived_at is not None:
        raise AppError("Restore the document first.", code="kb_document_archived")
    if upload.source_type != doc.source_type:
        raise AppError("A new version must be the same file type.", code="kb_type_mismatch")
    version = _new_version(ctx, doc, upload)
    doc.content_hash, doc.size_bytes = upload.content_hash, len(upload.data)
    _enqueue(ctx, doc, version, "ingest")
    _audit(ctx, "kb.document.version_added", doc, version=version.version_number)
    ctx.db.commit()
    return doc


def reprocess(ctx: TenantContext, document_id: uuid.UUID) -> KbDocument:
    """Re-run extraction/chunking/embedding on the latest file as a new version."""
    ctx.require("kb.manage")
    doc = get_document(ctx, document_id)
    latest = latest_version(ctx, doc)
    if latest is None:
        raise AppError("This document has no stored file.", code="kb_no_file")
    upload = Upload(doc.source_type, b"", doc.source_name, latest.content_hash)
    version = _new_version(ctx, doc, upload, storage_key=latest.storage_key)
    version.size_bytes = latest.size_bytes
    _enqueue(ctx, doc, version, "reprocess")
    _audit(ctx, "kb.document.reprocessed", doc, version=version.version_number)
    ctx.db.commit()
    return doc


# ------------------------------------------------------------------ change


def update_meta(ctx: TenantContext, document_id: uuid.UUID, values: dict[str, Any]) -> KbDocument:
    ctx.require("kb.manage")
    doc = get_document(ctx, document_id)
    data = _meta(values)
    changed = [k for k, v in data.items() if getattr(doc, k) != v]
    for k in changed:
        setattr(doc, k, data[k])
    if (
        "collection_id" in values
        and values["collection_id"]
        and values["collection_id"] != doc.collection_id
    ):
        target = get_collection(ctx, values["collection_id"])
        if target.status != "active":
            raise AppError(
                "Move documents only into active collections.", code="kb_collection_archived"
            )
        old = doc.collection_id
        doc.collection_id = target.id
        ctx.db.execute(
            update(KbChunk)
            .where(KbChunk.tenant_id == ctx.tenant_id, KbChunk.document_id == doc.id)
            .values(collection_id=target.id)
        )
        _audit(
            ctx, "kb.document.moved", doc, from_collection=str(old), to_collection=str(target.id)
        )
    if changed:
        _audit(ctx, "kb.document.updated", doc, fields=changed)
    ctx.db.commit()
    return doc


def archive(ctx: TenantContext, document_id: uuid.UUID, archived: bool) -> KbDocument:
    ctx.require("kb.manage")
    doc = get_document(ctx, document_id)
    if archived and doc.archived_at is None:
        doc.archived_at = now()
        _audit(ctx, "kb.document.archived", doc)
    elif not archived and doc.archived_at is not None:
        doc.archived_at = None
        _audit(ctx, "kb.document.restored", doc)
    ctx.db.commit()
    return doc


def delete_document(ctx: TenantContext, document_id: uuid.UUID) -> None:
    """Deletion propagation (spec §3.13): DB rows (versions, chunks, vectors cascade),
    pending jobs, then stored files."""
    ctx.require("kb.manage")
    doc = get_document(ctx, document_id)
    ctx.db.execute(
        update(KbJob)
        .where(
            KbJob.tenant_id == ctx.tenant_id,
            KbJob.document_id == doc.id,
            KbJob.status.in_(ACTIVE_JOB),
        )
        .values(status="cancelled", cancel_requested=True, safe_error="Document deleted.")
    )
    _audit(ctx, "kb.document.deleted", doc, source_type=doc.source_type)
    doc_id = doc.id
    ctx.db.delete(doc)
    ctx.db.commit()
    get_storage().delete_document(ctx.tenant_id, doc_id)


# ------------------------------------------------------------------ read


def latest_version(ctx: TenantContext, doc: KbDocument) -> KbDocumentVersion | None:
    v: KbDocumentVersion | None = ctx.db.scalar(
        select(KbDocumentVersion)
        .where(
            KbDocumentVersion.tenant_id == ctx.tenant_id, KbDocumentVersion.document_id == doc.id
        )
        .order_by(KbDocumentVersion.version_number.desc())
        .limit(1)
    )
    return v


def versions(ctx: TenantContext, doc: KbDocument) -> list[KbDocumentVersion]:
    return list(
        ctx.db.scalars(
            select(KbDocumentVersion)
            .where(
                KbDocumentVersion.tenant_id == ctx.tenant_id,
                KbDocumentVersion.document_id == doc.id,
            )
            .order_by(KbDocumentVersion.version_number.desc())
        )
    )


def jobs(ctx: TenantContext, doc: KbDocument, limit: int = 20) -> list[KbJob]:
    return list(
        ctx.db.scalars(
            select(KbJob)
            .where(KbJob.tenant_id == ctx.tenant_id, KbJob.document_id == doc.id)
            .order_by(KbJob.created_at.desc())
            .limit(limit)
        )
    )


def preview(ctx: TenantContext, doc: KbDocument) -> dict[str, Any]:
    """Extracted text of the searchable version, from its chunks (no separate copy)."""
    if doc.current_version_id is None:
        return {"text": "", "chunks": 0, "truncated": False, "version": None}
    rows = ctx.db.execute(
        select(KbChunk.content, KbChunk.anchors)
        .where(KbChunk.tenant_id == ctx.tenant_id, KbChunk.version_id == doc.current_version_id)
        .order_by(KbChunk.chunk_index)
    ).all()
    parts, used, truncated = [], 0, False
    for content, _anchors in rows:
        if used + len(content) > PREVIEW_CHARS:
            truncated = True
            break
        parts.append(content)
        used += len(content)
    version = ctx.db.get(KbDocumentVersion, doc.current_version_id)
    return {
        "text": "\n\n".join(parts),
        "chunks": len(rows),
        "truncated": truncated,
        "version": version.version_number if version else None,
    }


@dataclass(frozen=True)
class DocFilters:
    collection_id: uuid.UUID | None = None
    status: str | None = None
    source_type: str | None = None
    tag: str | None = None
    q: str | None = None
    archived: bool = False


def listing(
    ctx: TenantContext, f: DocFilters, page: int, page_size: int
) -> tuple[list[KbDocument], int]:
    stmt = visible_docs(ctx, select(KbDocument))
    if f.collection_id:
        stmt = stmt.where(KbDocument.collection_id == f.collection_id)
    if f.status == "processing":
        stmt = stmt.where(KbDocument.status.not_in(("ready", "failed", "cancelled", "stale")))
    elif f.status:
        stmt = stmt.where(KbDocument.status == f.status)
    if f.source_type:
        stmt = stmt.where(KbDocument.source_type == f.source_type)
    if f.tag:
        stmt = stmt.where(KbDocument.tags.contains([f.tag.lower()]))
    if f.q:
        like = f"%{f.q.strip()[:100]}%"
        stmt = stmt.where(or_(KbDocument.title.ilike(like), KbDocument.source_name.ilike(like)))
    stmt = stmt.where(
        KbDocument.archived_at.isnot(None) if f.archived else KbDocument.archived_at.is_(None)
    )
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(KbDocument.updated_at.desc(), KbDocument.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return rows, total
