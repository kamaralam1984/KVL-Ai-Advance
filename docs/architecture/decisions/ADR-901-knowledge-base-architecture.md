# ADR-901: Knowledge base architecture

- **Status:** Proposed (Phase 9.1), pending owner approval
- **Phase:** 9 (AI Brain & Knowledge Base)
- **Related:** [ADR-004](ADR-004-database.md), [ADR-301](ADR-301-tenant-isolation.md), [ADR-801](ADR-801-voice-engine-architecture.md)

## Context

Phase 9 gives AI calls approved, traceable facts (spec §1). The established stack is FastAPI, PostgreSQL 17 (Alpine image, `pg_trgm` available, **no pgvector**), with no Redis, queue or object storage. The spec (§3.9) asks for pgvector or another approved store, full-text search, object storage and queue workers, without adding services "solely for novelty". The voice engine (Phase 8) already has a `retrieve(query) → list[Evidence]` hook that returns nothing until this phase.

On 2026-11-30 the owner asked to run Phase 9 after Phase 8. Vendor choices were left to engineering in Phase 8; the same approach is used here and recorded for approval.

## Decision

### Storage and search: PostgreSQL only

| Need           | Choice                                                                                                                                                                                                    | Why                                                                                                                                                          |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Vectors        | **pgvector**, built into our existing `postgres:17.6-alpine` image (`infra/postgres/Dockerfile`)                                                                                                          | Same database, same RLS, same backups. Building on the same Alpine base avoids the collation/index risk of switching the data volume to a Debian-based image |
| Keyword search | PostgreSQL full-text with the `simple` configuration (no stemming, works for Devanagari and Latin), ranked with `ts_rank_cd`; `pg_trgm` for fuzzy title matches                                           | Language-neutral; Hindi and Hinglish tokens are not mangled by an English stemmer                                                                            |
| Hybrid         | Reciprocal Rank Fusion (k = 60) of vector and keyword candidates, deduplicated per chunk, capped per document                                                                                             | Parameter-light, needs no score calibration between the two engines                                                                                          |
| Original files | `KnowledgeStorage` adapter. Default: a local volume (`KB_STORAGE_DIR`) laid out as `/{tenant_id}/{document_id}/{version}/…` with opaque keys. An S3-compatible adapter can be added on the same interface | No new service now; the interface keeps the S3 move small                                                                                                    |
| Ingestion jobs | A `kb_jobs` table plus a **worker process** (`python -m app.cli kb-worker`, its own compose service) claiming jobs with `FOR UPDATE SKIP LOCKED`, with leases, bounded retries, a dead letter, and cancel | Durable and observable with no Redis. API restarts do not lose jobs                                                                                          |

### Embeddings

- Provider-neutral `EmbeddingAdapter` (`embed(texts, input_type) → vectors`, `info()` with model and dimension).
- Default: **Voyage AI `voyage-3.5`** (multilingual, Anthropic's recommended embeddings partner), using `input_type` `document` and `query`. The dimension is fixed per index (1024).
- The key comes from `VOYAGE_API_KEY` (server-side). **Without it, the knowledge base still works in keyword-only mode.** The UI and API say so, and semantic search is reported as unavailable, never faked.
- Every chunk row records `embedding_model` and `embedding_dimension`. Search only compares vectors of the active model/dimension. Changing the model means re-embedding into the new model and switching only when it is complete (staged migration, spec §3.8).

### Data model (tenant-owned, RLS on every table)

- `kb_collections`: name, description, purpose, language, status (`active`/`archived`), access (`all_members` or `restricted`, plus `kb_collection_members` for restricted).
- `kb_documents`: collection, title, source type, source name, `content_hash` (duplicate detection, shown and never silently merged), status, language, tags, `current_version_id`, review/expiry date, priority, archived/deleted.
- `kb_document_versions`: version number, storage key, extraction metadata (pages, rows, warnings), processing version (chunker/extractor versions), status.
- `kb_chunks`: version, document, collection (denormalised for filtering), index, text, `tsvector` (generated), `embedding vector(1024)` (nullable until embedded), token estimate, anchors (page, section, heading, row), embedding model/dimension.
- `kb_jobs`: type (ingest/reprocess/delete), status, stage, attempt count, lease, safe error, per-stage timestamps.
- `kb_ingestion_events`: sanitised per-job events.
- Audit uses the existing tenant audit log (`kb.*` events). No duplicate audit table.

### Versioning and atomic swap

Reprocessing builds a **new version** and its chunks. Only when it is fully indexed does the document's `current_version_id` move to it, in one transaction. Retrieval always filters on `current_version_id`, so a half-built version is never searchable. Old versions are kept for rollback until retention removes them.

### Retrieval contract (Phase 8 integration)

```text
retrieve(tenant_id [server-derived], collection_scope [server-derived], query,
         max_evidence ≤ 8, token_budget ≤ 1500) → [Evidence(source_id, title, text, anchor, score, version)]
```

- Vector and keyword candidates are retrieved, then filtered by tenant (RLS), collection access, document status `ready`, current version, not archived and not expired.
- Results are fused (RRF), deduplicated, capped per document and trimmed to the token budget.
- A relevance floor applies to the fused rank, not to a "confidence".
- Scores are rank-based and are not presented as probabilities (spec §3.10).
- Evidence enters the LLM as fenced, untrusted data in the user turn (already built in Phase 8). An empty result tells the model not to invent an answer.
- Conflicts: when two documents with different priority or freshness both match, both are returned with `priority` and `updated_at`. The runtime instruction says to prefer the higher priority and then the newer one, and to say so when the documents disagree. Nothing is silently chosen as authoritative.

### Permissions (new)

`kb.view` (search and read), `kb.manage` (collections and documents), `kb.diagnostics` (retrieval diagnostics). Owner and admin get all three, manager gets view and manage, agent gets view, viewer gets none.

### Source types in this phase

PDF (text layer only; **no OCR**: scanned pages are reported as "no extractable text"), DOCX, TXT, Markdown, CSV (row-aware, with a row cap), HTML files and pasted text. **URL ingestion stays off** (`KB_URL_INGESTION_ENABLED=false`) until its SSRF test suite passes (spec §3.14).

## Consequences

- One more compose service (`kb-worker`) and a custom Postgres image (pgvector compiled in, the same base and data volume).
- New optional key `VOYAGE_API_KEY`. Keyword search works without it.
- The extraction libraries are new Python dependencies (PDF and DOCX parsers). They are evaluated in 9.4 for maintenance status and parser safety.

## Subphase plan

| Subphase | Deliverable                                                                             |
| -------- | --------------------------------------------------------------------------------------- |
| 9.1      | This ADR; pgvector image; schema migration; permissions; storage and job model          |
| 9.2      | Collections API + UI, access rules, archive, audit                                      |
| 9.3      | Upload / paste, validation, duplicate detection, versions, preview                      |
| 9.4      | Extractors (PDF, DOCX, TXT, MD, CSV, HTML) with anchors and quality warnings            |
| 9.5      | Chunker, Voyage adapter, worker with retries / dead letter / cancel                     |
| 9.6      | Indexing, atomic version swap, reprocess, delete propagation                            |
| 9.7      | Keyword, vector and hybrid search API + UI, diagnostics                                 |
| 9.8      | Phase 8 `retrieve` integration, evidence budget, conflict signals                       |
| 9.9      | Retrieval evaluation set, security (cross-tenant, injection, upload abuse), E2E, report |

## Implementation notes (9.2–9.9)

- **Keyword queries:** plain queries match every term as a prefix and join them with OR (`term:*`), ranked by `ts_rank_cd`. The language-neutral `simple` config has no stemming, so "purifier" must still find "purifiers", and the same holds for Hindi inflections. Queries containing `"quotes"` keep exact phrase semantics (`websearch_to_tsquery`). Tokens contain only letters and digits (Devanagari vowel signs included), so no tsquery syntax can be injected.
- **Chunking:** a new PDF page starts a new chunk, so citations stay page-precise (`p.2`, not `pp.1-2`). Long paragraphs are split leaving room for the overlap, so continuity survives. The Hindi danda ends a sentence even when the space after it is missing.
- **No vector index yet:** search uses an exact scan over the tenant's visible collections (spec §3.16: "vector indexes only after verifying workload"). Add an HNSW index (`vector_cosine_ops`) when per-tenant passage counts make the scan slow; the query does not change.
- **Superseded versions:** their passages and vectors are deleted when a new version goes live. The file is kept, so reprocessing an older file is possible.
- **Retries:** extraction and storage errors are permanent and fail with an actionable message. Embedding/provider errors retry with exponential backoff (30 s × 2ⁿ) up to `KB_RETRY_LIMIT`, then the job is `dead`; it can be retried manually.
- **Voice evidence:** at most 4 passages within `KB_CONTEXT_TOKEN_BUDGET`, with `priority`, `updated` and `stale` attributes. The platform rules tell the model to prefer the higher priority, then the newer passage, and to say when sources differ.
- **DOCX:** read with `zipfile` + `defusedxml` (no DTDs or entities) instead of a full DOCX library: less parser surface for untrusted uploads.
