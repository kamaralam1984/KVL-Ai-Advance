# AI Brain (Knowledge Base): Operator Guide (Phase 9)

The knowledge base holds the business facts AI calls may cite: product details, prices, policies and FAQs. Design: [ADR-901](../architecture/decisions/ADR-901-knowledge-base-architecture.md). API: [knowledge-endpoints](../api/knowledge-endpoints.md).

## How it works

1. **Collections** group documents and decide who can use them: all members with knowledge access, or only managers plus listed members.
2. **Add documents:** upload PDF, Word (.docx), TXT, Markdown, CSV or HTML, or paste text. Each file is checked by its extension _and_ its content, hashed, and stored privately. Duplicate content is shown to you, never merged silently.
3. **Processing** runs in the `kb-worker` container: extract → normalise → chunk → embed → index. The page updates live. A file is searchable only after it is fully processed. A new version replaces the old one in a single step, so search never sees a half-built version.
4. **Search** (AI Brain page) and **AI calls** use only ready, non-archived documents in collections you can use.

## Semantic search

- With `VOYAGE_API_KEY` set (repo-root `.env`, then `docker compose up -d --wait`), passages are embedded with Voyage `voyage-3.5` and search is **hybrid**: keyword plus meaning.
- Without the key, search is **keyword-only**, and the page and API say so.
- To add semantic search to existing documents after adding the key, **Reprocess** them.
- Voyage does not publish a language list. Hindi quality is measured with our evaluation set before it is advertised: `KB_EVAL_VOYAGE=1 pytest tests/test_kb_eval.py`.

## Limits (configurable, shown in the UI)

`KB_MAX_UPLOAD_BYTES` (15 MB), `KB_MAX_DOCUMENT_PAGES` (500), `KB_MAX_CSV_ROWS` (5,000), `KB_MAX_CHUNK_TOKENS` (350), `KB_CHUNK_OVERLAP_TOKENS` (40), `KB_RETRY_LIMIT` (3), `KB_JOB_TIMEOUT_SECONDS` (300, the worker lease), `KB_RETRIEVAL_TOP_K` (6), `KB_CONTEXT_TOKEN_BUDGET` (1,200).

## Not available in this phase

- **OCR.** Scanned PDF pages are reported as "no text found", never guessed.
- **URL ingestion.** `KB_URL_INGESTION_ENABLED=false` stays off until an SSRF test suite exists.
- **An approval workflow.** Documents are live once processed. Review dates (`review_by`) flag stale content in search results.

## Conflicting sources

Give the authoritative document a higher **priority** (0–100). When passages disagree, AI calls are told to prefer the higher priority, then the newer update, and to say the information may differ. Search results show priority and _Review due_ for stale documents.

## Deletion and retention

Deleting a document removes its passages and vectors immediately (AI calls stop using it), cancels pending jobs, and deletes its stored files from `/data/kb`. Database backups follow the platform backup policy.

## Operations

- Worker logs: `docker compose logs -f kb-worker`.
- Scale: `docker compose up -d --scale kb-worker=2`. Jobs are claimed with `SKIP LOCKED`, so two workers never take the same job.
- A crashed worker's job is re-claimed after its lease (`KB_JOB_TIMEOUT_SECONDS`) and counted as an attempt.
- Postgres runs our image `infra/docker/postgres/Dockerfile` (postgres:17.6-alpine plus pgvector 0.8.0). On managed Postgres, enable the `vector` extension before migrating.
