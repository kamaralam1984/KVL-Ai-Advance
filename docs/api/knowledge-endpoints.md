# Knowledge Base API (Phase 9)

Base: `/api/v1/tenants/{tenant_id}/knowledge`. Session, membership of `{tenant_id}` (from the path, never a body), the listed permission, CSRF and trusted origin for writes, and the standard error schema. Architecture: [ADR-901](../architecture/decisions/ADR-901-knowledge-base-architecture.md). Guide: [docs/knowledge/README.md](../knowledge/README.md).

**Access:**

- `kb.manage` holders see every collection.
- `kb.view` holders see collections open to all members, plus restricted ones they are listed on.
- Anything else returns **404**, so restricted names are not revealed.
- Search silently drops collection IDs the caller cannot use.

## Overview

| Method & path   | Permission | Notes                                                                                                                                                                                                            |
| --------------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /overview` | `kb.view`  | Counts by status, failed jobs, last update, storage bytes (only with `kb.manage`), embedding status (`configured`, `reason` when keyword-only), capability matrix per source type, limits, `url_ingestion` (off) |

## Collections

| Method & path                                | Permission  | Notes                                                                                                                                                                          |
| -------------------------------------------- | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `GET /collections?status=active\|archived`   | `kb.view`   | Includes document counts by status, passage count (current versions only), last update                                                                                         |
| `POST /collections`                          | `kb.manage` | `{name, description?, purpose?, language?: en\|hi\|multi, access: all_members\|restricted}`. Active names are unique per workspace (case-insensitive) → `kb_collection_exists` |
| `GET /collections/{id}`                      | `kb.view`   | `member_ids` only for `kb.manage`                                                                                                                                              |
| `PATCH /collections/{id}`                    | `kb.manage` | Any of the create fields                                                                                                                                                       |
| `PUT /collections/{id}/members`              | `kb.manage` | `{user_ids}`, ≤ 500, each an active workspace member                                                                                                                           |
| `POST /collections/{id}/archive` / `restore` | `kb.manage` | Archived collections leave search and AI calls immediately                                                                                                                     |
| `DELETE /collections/{id}`                   | `kb.manage` | Only when archived **and** empty (`kb_collection_active`, `kb_collection_not_empty`)                                                                                           |

## Documents

| Method & path                              | Permission  | Notes                                                                                                                                                                                                                                                                                                                                   |
| ------------------------------------------ | ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /documents`                           | `kb.view`   | Filters: `collection_id`, `status` (or `processing`), `source_type`, `tag`, `q` (title/filename), `archived`; pages ≤ 100                                                                                                                                                                                                               |
| `POST /documents/upload`                   | `kb.manage` | Multipart: `file`, `collection_id`, `title?`, `language?`, `tags?` (comma-separated), `priority?` (0–100), `allow_duplicate?`. PDF, DOCX, TXT, MD, CSV or HTML; type checked by extension **and** content; size ≤ `KB_MAX_UPLOAD_BYTES`. Same content already present → **409 `kb_duplicate`** with `details.documents`. 200/h per user |
| `POST /documents/text`                     | `kb.manage` | `{collection_id, title, text ≤ 500,000 chars, language?, tags?, priority?, allow_duplicate?}`                                                                                                                                                                                                                                           |
| `GET /documents/{id}`                      | `kb.view`   | Document, versions (status, passage count, extraction summary and warnings, processing version, embedding model, `current`), last 20 jobs                                                                                                                                                                                               |
| `GET /documents/{id}/preview`              | `kb.view`   | Extracted text of the searchable version (≤ 20,000 chars)                                                                                                                                                                                                                                                                               |
| `PATCH /documents/{id}`                    | `kb.manage` | `title`, `language`, `tags`, `priority`, `review_by` (date), `collection_id` (move; passages move with it)                                                                                                                                                                                                                              |
| `POST /documents/{id}/versions`            | `kb.manage` | Multipart `file` of the same type. The current version stays searchable until the new one is indexed (atomic swap)                                                                                                                                                                                                                      |
| `POST /documents/{id}/reprocess`           | `kb.manage` | Re-runs extraction, chunking and embedding on the latest file as a new version                                                                                                                                                                                                                                                          |
| `POST /documents/{id}/archive` / `restore` | `kb.manage` | Archived documents leave search and AI calls                                                                                                                                                                                                                                                                                            |
| `DELETE /documents/{id}`                   | `kb.manage` | Removes the document, all versions and passages (vectors included), cancels pending jobs, then deletes the stored files                                                                                                                                                                                                                 |

Document `status`: `queued`, `extracting`, `normalizing`, `chunking`, `embedding`, `indexing`, `ready`, `failed`, `cancelled`. If a newer version fails, the document stays `ready` on its previous version and `safe_error` explains what happened.

## Jobs

| Method & path            | Permission  | Notes                                                                   |
| ------------------------ | ----------- | ----------------------------------------------------------------------- |
| `GET /jobs?status=`      | `kb.manage` | Newest first                                                            |
| `POST /jobs/{id}/retry`  | `kb.manage` | Failed, dead or cancelled jobs only                                     |
| `POST /jobs/{id}/cancel` | `kb.manage` | A queued job is cancelled now; a running one at its next stage boundary |

**Retries:**

- Provider problems (rate limit, timeout, outage) retry with exponential backoff (30 s × 2ⁿ) up to `KB_RETRY_LIMIT` attempts, then the job is `dead`.
- Extraction problems (corrupt file, scanned PDF without OCR) fail at once with an actionable message.

## Search

| Method & path                 | Permission       | Notes                                                                                                                                                                                                                                                                                                                                                                       |
| ----------------------------- | ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `POST /search`                | `kb.view`        | `{query ≤ 500, mode: hybrid\|keyword\|semantic, collection_ids?, document_ids?, source_types?, language?, tags?, limit ≤ 50}`. Hits: title, collection, snippet, `anchor` (e.g. `p.2`, `rows 4-9`, section), priority, `updated_at`, `stale` (past review date), `score` (rank-based, not a probability). `degraded_reason` explains keyword-only results. 1,200/h per user |
| `POST /retrieval/diagnostics` | `kb.diagnostics` | Same input; adds full chunk text, anchors, keyword and semantic ranks and scores, candidate counts, latency, filters and index description                                                                                                                                                                                                                                  |

- **Keyword:** PostgreSQL full-text with the `simple` configuration. Plain queries match each term as a prefix, joined with OR and ranked by `ts_rank_cd`. Queries with `"quotes"` use web-search phrase semantics.
- **Semantic:** pgvector cosine distance on Voyage `query` embeddings, comparing only vectors of the same model and dimension.
- **Hybrid:** reciprocal rank fusion (k = 60), at most 3 passages per document.

## Voice calls (Phase 8 integration)

`POST /api/v1/tenants/{t}/voice/test-calls` accepts `kb_collection_ids` (≤ 10). They must be active and visible to the caller, otherwise the request fails with `invalid_voice_config`. The IDs are stored in the session's runtime config. On each caller turn the engine retrieves at most 4 passages within `KB_CONTEXT_TOKEN_BUDGET` and passes them to the model fenced as untrusted evidence, with `priority`, `updated` and `stale` attributes for conflict handling.
