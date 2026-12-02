"""/api/v1/tenants/{tenant_id}/knowledge/* — Phase 9 knowledge base (ADR-901).

Collections, documents (upload, pasted text, versions, preview), ingestion jobs, search
and retrieval diagnostics. Tenant from the path, checked against the session; collection
access applied on every read; writes need `kb.manage` + CSRF.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_kb import (
    SOURCE_TYPES,
    KbCollection,
    KbDocument,
    KbDocumentVersion,
    KbJob,
)
from app.services.kb import collections as cols
from app.services.kb import documents as docs
from app.services.kb import ingest
from app.services.kb import search as kbsearch
from app.services.kb.access import visible_collection_ids
from app.services.kb.embeddings import embedding_status, get_embedder
from app.services.kb.extract import CAPABILITIES
from app.services.kb.storage import get_storage
from app.services.tenant_audit import record_tenant_event

router = APIRouter(
    prefix="/tenants/{tenant_id}/knowledge",
    tags=["knowledge"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ overview


@router.get("/overview")
def overview(ctx: TenantContext = Depends(perm("kb.view"))) -> dict[str, Any]:
    s = get_settings()
    visible = visible_collection_ids(ctx, active_only=False)
    by_status = (
        dict(
            ctx.db.execute(
                select(KbDocument.status, func.count())
                .where(KbDocument.tenant_id == ctx.tenant_id, KbDocument.collection_id.in_(visible))
                .group_by(KbDocument.status)
            ).all()
        )
        if visible
        else {}
    )
    failed_jobs = int(
        ctx.db.scalar(
            select(func.count())
            .select_from(KbJob)
            .where(KbJob.tenant_id == ctx.tenant_id, KbJob.status.in_(("failed", "dead")))
        )
        or 0
    )
    last = (
        ctx.db.scalar(
            select(func.max(KbDocument.updated_at)).where(
                KbDocument.tenant_id == ctx.tenant_id, KbDocument.collection_id.in_(visible)
            )
        )
        if visible
        else None
    )
    return {
        "collections": len(visible),
        "documents": sum(by_status.values()),
        "by_status": by_status,
        "failed_jobs": failed_jobs,
        "last_updated": last,
        "storage_bytes": get_storage().usage_bytes(ctx.tenant_id) if ctx.can("kb.manage") else None,
        "embeddings": embedding_status(),
        "capabilities": CAPABILITIES,
        "url_ingestion": s.kb_url_ingestion_enabled,
        "limits": {
            "max_upload_bytes": s.kb_max_upload_bytes,
            "max_pages": s.kb_max_document_pages,
            "max_csv_rows": s.kb_max_csv_rows,
            "max_chunk_tokens": s.kb_max_chunk_tokens,
            "chunk_overlap_tokens": s.kb_chunk_overlap_tokens,
            "max_text_chars": docs.MAX_TEXT_CHARS,
        },
    }


# ------------------------------------------------------------------ collections


class CollectionIn(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    description: Annotated[str, Field(max_length=1000)] | None = None
    purpose: Annotated[str, Field(max_length=200)] | None = None
    language: Literal["en", "hi", "multi"] | None = None
    access: Literal["all_members", "restricted"] = "all_members"


class CollectionPatch(_Strict):
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Annotated[str, Field(max_length=1000)] | None = None
    purpose: Annotated[str, Field(max_length=200)] | None = None
    language: Literal["en", "hi", "multi"] | None = None
    access: Literal["all_members", "restricted"] | None = None


class CollectionOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    purpose: str | None
    language: str | None
    status: str
    access: str
    documents: int = 0
    chunks: int = 0
    by_status: dict[str, int] = {}
    last_updated: datetime | None = None
    created_at: datetime
    member_ids: list[uuid.UUID] | None = None


def _col(
    c: KbCollection, stats: dict[str, Any] | None = None, members: list[uuid.UUID] | None = None
) -> CollectionOut:
    st = stats or {}
    return CollectionOut(
        id=c.id,
        name=c.name,
        description=c.description,
        purpose=c.purpose,
        language=c.language,
        status=c.status,
        access=c.access,
        documents=st.get("documents", 0),
        chunks=st.get("chunks", 0),
        by_status=st.get("by_status", {}),
        last_updated=st.get("last_updated"),
        created_at=c.created_at,
        member_ids=members,
    )


@router.get("/collections", response_model=list[CollectionOut])
def list_collections(
    ctx: TenantContext = Depends(perm("kb.view")),
    status_: Annotated[Literal["active", "archived"] | None, Query(alias="status")] = "active",
) -> list[CollectionOut]:
    return [_col(r["collection"], r) for r in cols.listing(ctx, status_)]


@router.post("/collections", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
def create_collection(
    body: CollectionIn, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> CollectionOut:
    return _col(cols.create(ctx, body.model_dump()))


def _one(ctx: TenantContext, collection_id: uuid.UUID) -> CollectionOut:
    from app.services.kb.access import get_collection

    c = get_collection(ctx, collection_id)
    stats = next((r for r in cols.listing(ctx, None) if r["collection"].id == c.id), None)
    members = cols.members(ctx, c) if ctx.can("kb.manage") else None
    return _col(c, stats, members)


@router.get("/collections/{collection_id}", response_model=CollectionOut)
def get_collection(
    collection_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.view"))
) -> CollectionOut:
    return _one(ctx, collection_id)


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
def update_collection(
    collection_id: uuid.UUID,
    body: CollectionPatch,
    ctx: TenantContext = Depends(perm("kb.manage", True)),
) -> CollectionOut:
    cols.update(ctx, collection_id, body.model_dump(exclude_unset=True))
    return _one(ctx, collection_id)


class MembersIn(_Strict):
    user_ids: Annotated[list[uuid.UUID], Field(max_length=500)]


@router.put("/collections/{collection_id}/members", response_model=CollectionOut)
def set_members(
    collection_id: uuid.UUID, body: MembersIn, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> CollectionOut:
    cols.set_members(ctx, collection_id, body.user_ids)
    return _one(ctx, collection_id)


@router.post("/collections/{collection_id}/archive", response_model=CollectionOut)
def archive_collection(
    collection_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> CollectionOut:
    cols.archive(ctx, collection_id)
    return _one(ctx, collection_id)


@router.post("/collections/{collection_id}/restore", response_model=CollectionOut)
def restore_collection(
    collection_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> CollectionOut:
    cols.restore(ctx, collection_id)
    return _one(ctx, collection_id)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collection(
    collection_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> Response:
    cols.remove(ctx, collection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ documents


class JobOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID | None
    job_type: str
    status: str
    stage: str | None
    attempt_count: int
    max_attempts: int
    error_code: str | None
    safe_error: str | None
    stage_timestamps: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    status: str
    size_bytes: int
    chunk_count: int
    extraction: dict[str, Any]
    processing_version: str | None
    embedding_model: str | None
    current: bool
    created_at: datetime
    ready_at: datetime | None


class DocumentOut(BaseModel):
    id: uuid.UUID
    collection_id: uuid.UUID
    title: str
    source_type: str
    source_name: str | None
    status: str
    language: str | None
    tags: list[str]
    priority: int
    review_by: date | None
    size_bytes: int
    safe_error: str | None
    archived: bool
    has_searchable_version: bool
    created_at: datetime
    updated_at: datetime


class DocumentDetail(BaseModel):
    document: DocumentOut
    versions: list[VersionOut]
    jobs: list[JobOut]


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    page: int
    page_size: int


def _doc(d: KbDocument) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        collection_id=d.collection_id,
        title=d.title,
        source_type=d.source_type,
        source_name=d.source_name,
        status=d.status,
        language=d.language,
        tags=list(d.tags or []),
        priority=d.priority,
        review_by=d.review_by,
        size_bytes=d.size_bytes,
        safe_error=d.safe_error,
        archived=d.archived_at is not None,
        has_searchable_version=d.current_version_id is not None,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _job(j: KbJob) -> JobOut:
    return JobOut.model_validate(j, from_attributes=True)


def _version(v: KbDocumentVersion, current: uuid.UUID | None) -> VersionOut:
    return VersionOut(
        id=v.id,
        version_number=v.version_number,
        status=v.status,
        size_bytes=v.size_bytes,
        chunk_count=v.chunk_count,
        extraction=v.extraction or {},
        processing_version=v.processing_version,
        embedding_model=v.embedding_model,
        current=v.id == current,
        created_at=v.created_at,
        ready_at=v.ready_at,
    )


def _detail(ctx: TenantContext, d: KbDocument) -> DocumentDetail:
    ctx.db.refresh(d)
    return DocumentDetail(
        document=_doc(d),
        versions=[_version(v, d.current_version_id) for v in docs.versions(ctx, d)],
        jobs=[_job(j) for j in docs.jobs(ctx, d)],
    )


@router.get("/documents", response_model=DocumentList)
def list_documents(
    ctx: TenantContext = Depends(perm("kb.view")),
    collection_id: uuid.UUID | None = None,
    status_: Annotated[str | None, Query(alias="status", max_length=16)] = None,
    source_type: Annotated[str | None, Query(max_length=16)] = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    archived: bool = False,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> DocumentList:
    if source_type and source_type not in SOURCE_TYPES:
        raise AppError("Unknown source type.", code="invalid_filter")
    rows, total = docs.listing(
        ctx, docs.DocFilters(collection_id, status_, source_type, tag, q, archived), page, page_size
    )
    return DocumentList(items=[_doc(d) for d in rows], total=total, page=page, page_size=page_size)


def _tags(raw: str | None) -> list[str] | None:
    return [t for t in (raw or "").split(",") if t.strip()] if raw is not None else None


@router.post(
    "/documents/upload", response_model=DocumentDetail, status_code=status.HTTP_201_CREATED
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    collection_id: Annotated[uuid.UUID, Form()],
    title: Annotated[str | None, Form(max_length=200)] = None,
    language: Annotated[str | None, Form(max_length=8)] = None,
    tags: Annotated[str | None, Form(max_length=1000)] = None,
    priority: Annotated[int | None, Form(ge=0, le=100)] = None,
    allow_duplicate: Annotated[bool, Form()] = False,
    ctx: TenantContext = Depends(perm("kb.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> DocumentDetail:
    limiter.hit("kb_upload_user", str(ctx.user_id))
    data = await file.read(get_settings().kb_max_upload_bytes + 1)

    def work() -> DocumentDetail:
        upload = docs.validate_upload(file.filename or "", data)
        meta = {
            "title": title,
            "language": language or None,
            "tags": _tags(tags),
            "priority": priority,
        }
        doc = docs.create(ctx, collection_id, upload, meta, allow_duplicate=allow_duplicate)
        return _detail(ctx, doc)

    return await run_in_threadpool(work)


class TextIn(_Strict):
    collection_id: uuid.UUID
    title: Annotated[str, Field(min_length=1, max_length=200)]
    text: Annotated[str, Field(min_length=1, max_length=docs.MAX_TEXT_CHARS)]
    language: Literal["en", "hi", "multi"] | None = None
    tags: Annotated[list[str], Field(max_length=20)] = []
    priority: Annotated[int, Field(ge=0, le=100)] = 50
    allow_duplicate: bool = False


@router.post("/documents/text", response_model=DocumentDetail, status_code=status.HTTP_201_CREATED)
def create_text_document(
    body: TextIn,
    ctx: TenantContext = Depends(perm("kb.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> DocumentDetail:
    limiter.hit("kb_upload_user", str(ctx.user_id))
    upload = docs.text_upload(body.title, body.text)
    meta = {
        "title": body.title,
        "language": body.language,
        "tags": body.tags,
        "priority": body.priority,
    }
    return _detail(
        ctx,
        docs.create(ctx, body.collection_id, upload, meta, allow_duplicate=body.allow_duplicate),
    )


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.view"))
) -> DocumentDetail:
    return _detail(ctx, docs.get_document(ctx, document_id))


@router.get("/documents/{document_id}/preview")
def preview_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.view"))
) -> dict[str, Any]:
    return docs.preview(ctx, docs.get_document(ctx, document_id))


class DocumentPatch(_Strict):
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    language: Literal["en", "hi", "multi"] | None = None
    tags: Annotated[list[str], Field(max_length=20)] | None = None
    priority: Annotated[int, Field(ge=0, le=100)] | None = None
    review_by: date | None = None
    collection_id: uuid.UUID | None = None


@router.patch("/documents/{document_id}", response_model=DocumentDetail)
def update_document(
    document_id: uuid.UUID,
    body: DocumentPatch,
    ctx: TenantContext = Depends(perm("kb.manage", True)),
) -> DocumentDetail:
    return _detail(ctx, docs.update_meta(ctx, document_id, body.model_dump(exclude_unset=True)))


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentDetail,
    status_code=status.HTTP_201_CREATED,
)
async def add_version(
    document_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    ctx: TenantContext = Depends(perm("kb.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> DocumentDetail:
    limiter.hit("kb_upload_user", str(ctx.user_id))
    data = await file.read(get_settings().kb_max_upload_bytes + 1)

    def work() -> DocumentDetail:
        return _detail(
            ctx, docs.add_version(ctx, document_id, docs.validate_upload(file.filename or "", data))
        )

    return await run_in_threadpool(work)


@router.post("/documents/{document_id}/reprocess", response_model=DocumentDetail)
def reprocess_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> DocumentDetail:
    return _detail(ctx, docs.reprocess(ctx, document_id))


@router.post("/documents/{document_id}/archive", response_model=DocumentDetail)
def archive_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> DocumentDetail:
    return _detail(ctx, docs.archive(ctx, document_id, True))


@router.post("/documents/{document_id}/restore", response_model=DocumentDetail)
def restore_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> DocumentDetail:
    return _detail(ctx, docs.archive(ctx, document_id, False))


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))
) -> Response:
    docs.delete_document(ctx, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ jobs


def _visible_job(ctx: TenantContext, job_id: uuid.UUID) -> KbJob:
    job = ctx.db.scalar(select(KbJob).where(KbJob.id == job_id, KbJob.tenant_id == ctx.tenant_id))
    if job is None or (job.document_id and not _doc_visible(ctx, job.document_id)):
        raise NotFoundError("Job not found.", code="kb_job_not_found")
    return job


def _doc_visible(ctx: TenantContext, document_id: uuid.UUID) -> bool:
    try:
        docs.get_document(ctx, document_id)
    except NotFoundError:
        return False
    return True


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    ctx: TenantContext = Depends(perm("kb.manage")),
    status_: Annotated[
        Literal["queued", "running", "succeeded", "failed", "dead", "cancelled"] | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[JobOut]:
    stmt = select(KbJob).where(KbJob.tenant_id == ctx.tenant_id)
    if status_:
        stmt = stmt.where(KbJob.status == status_)
    return [_job(j) for j in ctx.db.scalars(stmt.order_by(KbJob.created_at.desc()).limit(limit))]


def _job_event(ctx: TenantContext, event: str, job: KbJob) -> None:
    record_tenant_event(
        ctx.db, ctx.tenant_id, event, actor_user_id=ctx.user_id,
        resource_type="kb_job", resource_id=job.id, details={"document_id": str(job.document_id)},
    )  # fmt: skip


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))) -> JobOut:
    job = ingest.retry_job(ctx.db, ctx.tenant_id, _visible_job(ctx, job_id))
    _job_event(ctx, "kb.job.retried", job)
    ctx.db.commit()
    return _job(job)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: uuid.UUID, ctx: TenantContext = Depends(perm("kb.manage", True))) -> JobOut:
    job = ingest.cancel_job(ctx.db, _visible_job(ctx, job_id))
    _job_event(ctx, "kb.job.cancelled", job)
    ctx.db.commit()
    return _job(job)


# ------------------------------------------------------------------ search


class SearchIn(_Strict):
    query: Annotated[str, Field(min_length=1, max_length=kbsearch.MAX_QUERY_CHARS)]
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid"
    collection_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    document_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    source_types: Annotated[list[str], Field(max_length=7)] = []
    language: Literal["en", "hi", "multi"] | None = None
    tags: Annotated[list[str], Field(max_length=10)] = []
    limit: Annotated[int, Field(ge=1, le=50)] = 10


class HitOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    collection_id: uuid.UUID
    title: str
    collection: str
    snippet: str
    anchor: str | None
    priority: int
    updated_at: datetime
    stale: bool
    score: float


class SearchOut(BaseModel):
    hits: list[HitOut]
    mode: str
    semantic_available: bool
    degraded_reason: str | None


class DiagnosticHit(HitOut):
    version_id: uuid.UUID
    text: str
    anchors: dict[str, Any]
    keyword_rank: int | None
    keyword_score: float | None
    semantic_rank: int | None
    semantic_distance: float | None


class DiagnosticsOut(SearchOut):
    hits: list[DiagnosticHit]  # type: ignore[assignment]
    diagnostics: dict[str, Any]
    filters_applied: dict[str, Any]
    index: dict[str, Any]


def _scope(ctx: TenantContext, requested: list[uuid.UUID]) -> list[uuid.UUID]:
    allowed = set(visible_collection_ids(ctx))
    if not requested:
        return sorted(allowed, key=str)
    # Unknown or forbidden ids are dropped silently (no existence oracle).
    return [c for c in requested if c in allowed]


def _run(ctx: TenantContext, body: SearchIn) -> kbsearch.SearchResult:
    return kbsearch.search(
        ctx.db,
        ctx.tenant_id,
        _scope(ctx, body.collection_ids),
        body.query,
        mode=body.mode,
        filters=kbsearch.Filters(
            tuple(body.document_ids),
            tuple(body.source_types),
            body.language,
            tuple(t.lower() for t in body.tags),
        ),
        limit=body.limit,
        embedder=get_embedder(),
    )


def _hit(h: kbsearch.Hit) -> HitOut:
    snippet = h.text if len(h.text) <= 400 else h.text[:400].rsplit(" ", 1)[0] + " …"
    return HitOut(
        chunk_id=h.chunk_id,
        document_id=h.document_id,
        collection_id=h.collection_id,
        title=h.title,
        collection=h.collection,
        snippet=snippet,
        anchor=h.anchor_label(),
        priority=h.priority,
        updated_at=h.updated_at,
        stale=h.stale,
        score=h.score,
    )


@router.post("/search", response_model=SearchOut)
def search(
    body: SearchIn,
    ctx: TenantContext = Depends(perm("kb.view")),
    limiter: RateLimiter = Depends(get_limiter),
) -> SearchOut:
    limiter.hit("kb_search_user", str(ctx.user_id))
    r = _run(ctx, body)
    return SearchOut(
        hits=[_hit(h) for h in r.hits],
        mode=r.mode,
        semantic_available=r.semantic_available,
        degraded_reason=r.degraded_reason,
    )


@router.post("/retrieval/diagnostics", response_model=DiagnosticsOut)
def retrieval_diagnostics(
    body: SearchIn,
    ctx: TenantContext = Depends(perm("kb.diagnostics")),
    limiter: RateLimiter = Depends(get_limiter),
) -> DiagnosticsOut:
    limiter.hit("kb_search_user", str(ctx.user_id))
    r = _run(ctx, body)
    emb = embedding_status()
    return DiagnosticsOut(
        hits=[
            DiagnosticHit(
                **_hit(h).model_dump(),
                version_id=h.version_id,
                text=h.text,
                anchors=h.anchors,
                keyword_rank=h.keyword_rank,
                keyword_score=h.keyword_score,
                semantic_rank=h.semantic_rank,
                semantic_distance=h.semantic_distance,
            )
            for h in r.hits
        ],
        mode=r.mode,
        semantic_available=r.semantic_available,
        degraded_reason=r.degraded_reason,
        diagnostics=r.diagnostics,
        filters_applied=body.model_dump(exclude={"query"}, mode="json"),
        index={
            "fusion": f"reciprocal rank fusion (k={kbsearch.RRF_K})",
            "keyword": "postgres full-text, simple config, ts_rank_cd",
            "semantic": f"pgvector cosine, {emb['model']} ({emb['dimension']}d)"
            if emb["configured"]
            else None,
            "max_per_document": kbsearch.MAX_PER_DOCUMENT,
        },
    )
