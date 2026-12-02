"""Retrieval (Phase 9.7/9.8, spec §3.10-§3.12), ADR-901.

Modes:
- keyword: PostgreSQL full-text (`simple` config, language-neutral) ranked by
  `ts_rank_cd`, with `websearch_to_tsquery` (quoted phrases, OR, -exclusions);
- semantic: pgvector cosine distance against a Voyage `query` embedding;
- hybrid: Reciprocal Rank Fusion (k = 60) of both lists.

Every query is restricted to: the caller's tenant (RLS + explicit filter), collections
the caller may use, ready documents that are not archived, and each document's
**current** version only. Scores are rank-based relevance signals, not probabilities.
Results carry anchors, priority and freshness so conflicts are visible, never hidden.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Final, Literal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.db.models_kb import KbChunk, KbCollection, KbDocument
from app.services.kb.embeddings import Embedder, EmbeddingError
from app.services.voice.conversation import estimate_tokens

Mode = Literal["hybrid", "keyword", "semantic"]
RRF_K: Final = 60
CANDIDATES: Final = 40
MAX_PER_DOCUMENT: Final = 3
MAX_QUERY_CHARS: Final = 500


@dataclass(frozen=True)
class Filters:
    document_ids: tuple[uuid.UUID, ...] = ()
    source_types: tuple[str, ...] = ()
    language: str | None = None
    tags: tuple[str, ...] = ()


@dataclass
class Hit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    collection_id: uuid.UUID
    version_id: uuid.UUID
    title: str
    collection: str
    text: str
    anchors: dict[str, Any]
    priority: int
    updated_at: datetime
    review_by: date | None
    keyword_rank: int | None = None
    keyword_score: float | None = None
    semantic_rank: int | None = None
    semantic_distance: float | None = None
    score: float = 0.0  # RRF score (rank-based)

    @property
    def stale(self) -> bool:
        return self.review_by is not None and self.review_by < datetime.now(UTC).date()

    def anchor_label(self) -> str | None:
        a = self.anchors or {}
        parts = []
        if "page_start" in a:
            ps, pe = a["page_start"], a.get("page_end", a["page_start"])
            parts.append(f"p.{ps}" if ps == pe else f"pp.{ps}-{pe}")
        if "row_start" in a:
            rs, re_ = a["row_start"], a.get("row_end", a["row_start"])
            parts.append(f"row {rs}" if rs == re_ else f"rows {rs}-{re_}")
        if a.get("section"):
            parts.append(str(a["section"])[:60])
        return ", ".join(parts) or None


@dataclass
class SearchResult:
    hits: list[Hit]
    mode: Mode
    semantic_available: bool
    degraded_reason: str | None
    diagnostics: dict[str, Any] = field(default_factory=dict)


def clean_query(q: str) -> str:
    return " ".join((q or "").split())[:MAX_QUERY_CHARS]


# Letters (incl. Devanagari vowel signs, which \w misses) and digits.
_TOKEN: Final = re.compile(r"[\w\u0900-\u097F]+")
MAX_TERMS: Final = 20


def tsquery(q: str) -> Any:
    """Quoted phrases keep exact web-search semantics. Otherwise every term is a prefix
    match joined with OR (no stemming in the language-neutral `simple` config, so
    "purifier" must still find "purifiers"); ts_rank_cd ranks documents matching more
    terms higher. Tokens contain only letters/digits: no tsquery syntax can be injected."""
    if '"' in q:
        return func.websearch_to_tsquery("simple", q)
    terms = [t.lower() for t in _TOKEN.findall(q) if len(t) > 1 or not t.isascii()][:MAX_TERMS]
    if not terms:
        return func.websearch_to_tsquery("simple", q)
    return func.to_tsquery("simple", " | ".join(f"{t}:*" for t in dict.fromkeys(terms)))


def _scope(tenant_id: uuid.UUID, collection_ids: list[uuid.UUID], f: Filters) -> list[Any]:
    conds: list[Any] = [
        KbChunk.tenant_id == tenant_id,
        KbChunk.collection_id.in_(collection_ids),
        KbDocument.status == "ready",
        KbDocument.archived_at.is_(None),
        KbCollection.status == "active",
    ]
    if f.document_ids:
        conds.append(KbChunk.document_id.in_(f.document_ids))
    if f.source_types:
        conds.append(KbDocument.source_type.in_(f.source_types))
    if f.language:
        conds.append(KbDocument.language == f.language)
    if f.tags:
        conds.append(KbDocument.tags.overlap(list(f.tags)))
    return conds


def _base(cols: list[Any]) -> Any:
    return (
        select(*cols)
        .select_from(KbChunk)
        .join(
            KbDocument,
            and_(
                KbDocument.id == KbChunk.document_id,
                KbDocument.tenant_id == KbChunk.tenant_id,
                KbDocument.current_version_id == KbChunk.version_id,  # current version only
            ),
        )
        .join(
            KbCollection,
            and_(
                KbCollection.id == KbChunk.collection_id,
                KbCollection.tenant_id == KbChunk.tenant_id,
            ),
        )
    )


_COLS: Final = [
    KbChunk.id,
    KbChunk.document_id,
    KbChunk.collection_id,
    KbChunk.version_id,
    KbDocument.title,
    KbCollection.name,
    KbChunk.content,
    KbChunk.anchors,
    KbDocument.priority,
    KbDocument.updated_at,
    KbDocument.review_by,
]


def _hit(row: Any) -> Hit:
    return Hit(*row[: len(_COLS)])


def keyword(
    db: Session,
    tenant_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
    q: str,
    f: Filters,
    limit: int,
) -> list[Hit]:
    tsq = tsquery(q)
    rank = func.ts_rank_cd(KbChunk.tsv, tsq)
    rows = db.execute(
        _base([*_COLS, rank])
        .where(*_scope(tenant_id, collection_ids, f), KbChunk.tsv.op("@@")(tsq))
        .order_by(rank.desc(), KbChunk.id)
        .limit(limit)
    ).all()
    out = []
    for i, row in enumerate(rows, start=1):
        h = _hit(row)
        h.keyword_rank, h.keyword_score = i, round(float(row[-1]), 6)
        out.append(h)
    return out


def semantic(
    db: Session,
    tenant_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
    vector: list[float],
    model: str,
    f: Filters,
    limit: int,
) -> list[Hit]:
    dist = KbChunk.embedding.cosine_distance(vector)
    rows = db.execute(
        _base([*_COLS, dist])
        .where(
            *_scope(tenant_id, collection_ids, f),
            KbChunk.embedding.isnot(None),
            KbChunk.embedding_model == model,  # never compare vectors across models
            KbChunk.embedding_dimension == len(vector),
        )
        .order_by(dist, KbChunk.id)
        .limit(limit)
    ).all()
    out = []
    for i, row in enumerate(rows, start=1):
        h = _hit(row)
        h.semantic_rank, h.semantic_distance = i, round(float(row[-1]), 6)
        out.append(h)
    return out


def fuse(*lists: list[Hit]) -> list[Hit]:
    merged: dict[uuid.UUID, Hit] = {}
    for hits in lists:
        for h in hits:
            cur = merged.get(h.chunk_id)
            if cur is None:
                merged[h.chunk_id] = cur = h
            else:
                cur.keyword_rank = cur.keyword_rank or h.keyword_rank
                cur.keyword_score = (
                    cur.keyword_score if cur.keyword_score is not None else h.keyword_score
                )
                cur.semantic_rank = cur.semantic_rank or h.semantic_rank
                cur.semantic_distance = (
                    cur.semantic_distance
                    if cur.semantic_distance is not None
                    else h.semantic_distance
                )
    for h in merged.values():
        h.score = round(
            sum(1.0 / (RRF_K + r) for r in (h.keyword_rank, h.semantic_rank) if r is not None), 6
        )
    return sorted(merged.values(), key=lambda h: (-h.score, str(h.chunk_id)))


def _cap_per_document(hits: list[Hit], cap: int) -> list[Hit]:
    seen: dict[uuid.UUID, int] = {}
    out = []
    for h in hits:
        n = seen.get(h.document_id, 0)
        if n < cap:
            out.append(h)
            seen[h.document_id] = n + 1
    return out


def search(
    db: Session,
    tenant_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
    query: str,
    *,
    mode: Mode = "hybrid",
    filters: Filters | None = None,
    limit: int = 10,
    embedder: Embedder | None = None,
) -> SearchResult:
    started = time.monotonic()
    q = clean_query(query)
    f = filters or Filters()
    if not q or not collection_ids:
        return SearchResult(
            [], mode, embedder is not None, None, {"empty_scope": not collection_ids}
        )
    degraded: str | None = None
    kw: list[Hit] = []
    sem: list[Hit] = []
    if mode in ("hybrid", "keyword"):
        kw = keyword(db, tenant_id, collection_ids, q, f, CANDIDATES)
    if mode in ("hybrid", "semantic"):
        if embedder is None:
            degraded = "Semantic search is off (VOYAGE_API_KEY is not set); keyword results only."
            if mode == "semantic":
                kw = keyword(db, tenant_id, collection_ids, q, f, CANDIDATES)
        else:
            try:
                vector = embedder.embed([q], "query")[0]
                sem = semantic(
                    db, tenant_id, collection_ids, vector, embedder.info().model, f, CANDIDATES
                )
            except EmbeddingError as exc:
                degraded = f"Semantic search failed ({exc.code}); keyword results only."
                if not kw:
                    kw = keyword(db, tenant_id, collection_ids, q, f, CANDIDATES)
    fused = _cap_per_document(fuse(kw, sem), MAX_PER_DOCUMENT)[: max(1, min(limit, 50))]
    return SearchResult(
        fused,
        mode,
        embedder is not None,
        degraded,
        {
            "keyword_candidates": len(kw),
            "semantic_candidates": len(sem),
            "returned": len(fused),
            "collections": len(collection_ids),
            "latency_ms": round((time.monotonic() - started) * 1000, 1),
        },
    )


# ------------------------------------------------------------------ Phase 8 evidence


def evidence(
    db: Session,
    tenant_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
    query: str,
    *,
    max_evidence: int = 4,
    token_budget: int = 1200,
    embedder: Embedder | None = None,
) -> list[dict[str, Any]]:
    """Compact, traceable evidence for the voice runtime (spec §3.11): bounded count and
    tokens, source ids + anchors + version, priority and freshness for conflicts."""
    max_evidence = max(1, min(max_evidence, 8))
    token_budget = max(100, min(token_budget, 1500))
    result = search(db, tenant_id, collection_ids, query, limit=max_evidence * 2, embedder=embedder)
    out: list[dict[str, Any]] = []
    used = 0
    for h in result.hits:
        cost = estimate_tokens(h.text)
        if used + cost > token_budget:
            continue
        out.append(
            {
                "source_id": f"{h.document_id}#{h.chunk_id}",
                "title": h.title,
                "text": h.text,
                "anchor": h.anchor_label(),
                "priority": h.priority,
                "updated": h.updated_at.date().isoformat(),
                "stale": h.stale,
                "version_id": str(h.version_id),
                "score": h.score,
            }
        )
        used += cost
        if len(out) >= max_evidence:
            break
    return out


def voice_evidence(
    db: Session, tenant_id: uuid.UUID, collection_ids: list[str], query: str
) -> list[Any]:
    """Phase 9.8 bridge for the voice runtime (spec §3.11). The collection scope comes
    from the session's server-side runtime config (validated when the call was placed);
    it is re-checked here against the tenant and active status. Returns Phase 8
    `Evidence` objects for the fenced, untrusted evidence block."""
    from app.core.config import get_settings
    from app.db.session import set_rls_context
    from app.services.kb.embeddings import get_embedder
    from app.services.voice.context import Evidence

    set_rls_context(db, tenant_id=str(tenant_id))
    wanted = []
    for cid in collection_ids:
        try:
            wanted.append(uuid.UUID(cid))
        except ValueError:
            continue
    if not wanted:
        return []
    active = list(
        db.scalars(
            select(KbCollection.id).where(
                KbCollection.tenant_id == tenant_id,
                KbCollection.id.in_(wanted),
                KbCollection.status == "active",
            )
        )
    )
    s = get_settings()
    items = evidence(
        db,
        tenant_id,
        active,
        query,
        max_evidence=min(4, s.kb_retrieval_top_k),
        token_budget=s.kb_context_token_budget,
        embedder=get_embedder(),
    )
    return [
        Evidence(
            source_id=i["source_id"],
            title=i["title"],
            text=i["text"],
            anchor=i["anchor"],
            priority=i["priority"],
            updated=i["updated"],
            stale=i["stale"],
        )
        for i in items
    ]
