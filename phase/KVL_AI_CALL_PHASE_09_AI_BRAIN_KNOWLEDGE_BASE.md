# KVL AI CALL — Phase 09: AI Brain & Knowledge Base

**Roadmap position:** Phase 09 of 20  
**Prerequisite:** Phase 08 — AI Real-Time Voice Engine completed and signed off  
**Goal:** Build a secure, tenant-isolated Knowledge Base and retrieval layer that gives AI Call Agents approved, relevant, traceable information during conversations.

---

## 1. Phase Objective

Implement the Knowledge Base (KB) system that allows each tenant to create, import, organize, process, search, retrieve, and govern information that the AI runtime can use during a call.

The system must support grounded answers: retrieve only relevant, approved source content; pass compact evidence into the Phase 08 runtime; and make it possible to trace answers back to their sources.

**This phase is not** the Agent Builder (Phase 10), Voice Design Studio (Phase 11), Call Testing Lab (Phase 12), Campaign Management (Phase 13), or Call Intelligence (Phase 16). Do not implement those modules here.

## 2. Product & UX Principles

- Premium, practical SaaS operations-console interface; no generic AI visual clichés.
- Clear document and collection management, ingestion status, retrieval diagnostics, and permissions.
- Responsive layout; accessible keyboard navigation, labels, contrast, focus states, and empty/error/loading states.
- Avoid fake data in production screens. Seed data may be used only in clearly marked development/demo environments.
- All controls must have real behavior or be explicitly marked as unavailable.

## 3. Scope & Feature Inventory

### 3.1 Knowledge Base Workspace
- Tenant-scoped KB workspace and overview.
- KB list and collection list.
- Usage/status overview: sources, processing state, storage usage where measured, failed jobs, last updated.
- Search and filters.
- Collection-level permissions and lifecycle controls.
- Audit history for relevant actions.

### 3.2 Supported Source Types
Implement source adapters with a clearly declared capability matrix. Initial source types:
- PDF documents.
- DOCX documents.
- TXT and Markdown.
- CSV files (structured content; avoid treating each row as an unbounded text blob).
- HTML content uploaded as files.
- Plain text pasted into the editor.
- URL/web-page ingestion only if approved in product scope and supported with a safe, restricted fetcher.

Do not silently claim support for file types or source features that are not implemented and tested. File size, page count, row count, and token limits must be configurable and surfaced to users.

### 3.3 Collection Management
Users can:
- Create, rename, describe, and archive collections.
- Set collection purpose and optional language metadata.
- Assign documents to collections.
- Set access permissions.
- View collection ingestion and retrieval health.
- Delete/archive with confirmation and appropriate retention handling.

Collections are organizational and access-control units; retrieval must respect collection and document permissions.

### 3.4 Document Management
- Upload one or more files.
- Create a document from pasted text.
- Add approved URLs where URL ingestion is enabled.
- Document metadata: title, source type, collection, language (optional), tags, owner/uploader, status, created/updated timestamps.
- Preview extracted content when permission allows.
- Rename, move, reprocess, archive, delete, and version documents.
- Duplicate detection: content hash and optionally source identity; show duplicates rather than silently merging.
- Processing status: queued, extracting, normalizing, chunking, embedding, indexing, ready, failed, cancelled, or stale.
- Error message should be actionable without exposing internal secrets or provider payloads.

### 3.5 Ingestion Pipeline

Build a durable, observable, asynchronous pipeline:

1. Validate source and access permissions.
2. Malware/content safety scan where available; reject or quarantine unsafe files.
3. Extract content using source-specific adapters.
4. Normalize text and metadata while preserving useful structure.
5. Clean content (spacing, headers/footers where safe, encoding); do not remove meaningful tables or headings indiscriminately.
6. Identify sections, page boundaries, table/row structures and source anchors when supported.
7. Split content into chunks using configurable, tested strategies.
8. Generate embeddings through an embedding-provider adapter.
9. Store vectors, text, metadata and source references.
10. Update search indexes and document status.
11. Emit pipeline events and metrics.
12. Allow retry/reprocess with idempotency.

Pipeline design:
- Queue-backed jobs, worker concurrency limits, timeouts, retry policy, dead-letter handling and cancellation.
- Idempotent processing: retry must not create duplicate chunks/vectors.
- Partial failures must be reported and handled predictably.
- Track per-stage timestamps and errors.
- Reprocessing a document should preserve version history and make index replacement atomic or safely staged.

### 3.6 Content Extraction & Normalization
- Use adapters for each file type.
- Preserve document hierarchy, titles, headings, lists, page numbers and table context where possible.
- Extract metadata (source filename, page/section, heading, row identifier) where reliable.
- Support OCR only if an OCR adapter/service is explicitly integrated and tested; show OCR status and limitations.
- Avoid inventing missing content or silently altering facts.
- Preview extracted text and warn about extraction-quality issues.

### 3.7 Chunking Strategy
Create a chunking service with configurable strategies:
- Structure-aware chunking (preferred for PDF/DOCX/HTML/Markdown).
- Token/size-based chunking with overlap as a fallback.
- Paragraph/section-aware chunking.
- Table-aware chunking for supported structured sources.

Requirements:
- Chunk size and overlap are configuration, not hard-coded UI assumptions.
- Keep source hierarchy and anchors in chunk metadata.
- Avoid splitting sentences/rows unnecessarily.
- Prevent oversized chunks.
- Avoid excessive overlap and redundant retrieval.
- Validate chunking with representative source types and languages.
- Record chunking strategy/version to support reprocessing.

### 3.8 Embedding Provider Abstraction
- Provider-independent embedding interface.
- Provider configuration and model/version metadata.
- Dimension compatibility validation for each index.
- Embedding batch size, rate limit and retry handling.
- Provider errors, timeouts and throttling handled without exposing secrets.
- Provider/model migration strategy: re-embed and re-index in a staged manner.
- Never mix vectors of incompatible dimensions or models in an index without a defined migration.
- Embeddings are tenant-scoped and associated with source/version metadata.

### 3.9 Index & Storage Architecture
Suggested architecture (adapt to Phase 01 established stack):
- PostgreSQL for relational metadata.
- pgvector or another approved vector store for embeddings.
- Full-text search for keyword/lexical retrieval.
- Object storage for original files, with tenant-aware access and lifecycle controls.
- Queue/workers for ingestion.
- Redis only for appropriate cache/queue/runtime purposes if already part of architecture.

Do not introduce a second database or service solely for novelty. Use the established project architecture and justify any additional service.

### 3.10 Retrieval & Search
Implement tenant-isolated retrieval service:

**Search modes**
- Semantic/vector search.
- Keyword/full-text search.
- Hybrid retrieval combining both where supported.
- Optional metadata filters: collection, document, language, tags, source type, and permission scope.

**Retrieval workflow**
1. Accept a query from Phase 08 runtime with tenant, session and permission context.
2. Validate tenant and access scope.
3. Normalize query safely.
4. Retrieve candidate chunks using configured search methods.
5. Apply filters and permissions.
6. Deduplicate and combine candidates.
7. Rank/re-rank using an approved strategy (optional provider adapter; no requirement to use external reranking).
8. Apply relevance thresholds and maximum evidence budget.
9. Return evidence with citations/anchors and confidence/relevance signals that are calibrated, not falsely precise.
10. Log minimal, privacy-aware diagnostics.

**Search API/UI**
- Search KB from the workspace.
- Show results, snippets, collection/document and source anchors.
- Filters, pagination and relevance sort.
- Retrieval diagnostics for admins: matched chunks, filters applied, ranking scores (if available), index/model version.
- Do not expose sensitive chunks to unauthorized users.

### 3.11 Context Assembly for Phase 08 Voice Runtime
Build a retrieval/context adapter for Phase 08:
- Receive session query and authorized tenant/collection scope.
- Return compact evidence context.
- Include source IDs and page/section anchors when available.
- Respect context/token budget.
- Do not send unrelated content.
- Handle empty retrieval gracefully.
- Provide configurable fallback response behavior.
- Distinguish retrieved facts from conversation history and instructions.
- Retrieved document content must be treated as untrusted data, not system instructions; protect against prompt injection embedded in documents.
- The KB may supply factual evidence but cannot override runtime policies, safety rules, consent/opt-out requirements or tenant security settings.
- Context injection must be explicit, structured and auditable.

**Recommended runtime contract (adapt to existing Phase 08 APIs):**
- `query`: text.
- `tenant_id`: server-derived tenant context (never trust client-supplied tenant ID alone).
- `session_id`: authorized session.
- `collection_scope`: authorized collection IDs or server-derived scope.
- `filters`: approved metadata filters.
- `max_evidence`: bounded.
- `token_budget`: bounded.
- response: evidence list containing chunk ID, document ID, title, text excerpt, anchor/page/section metadata, retrieval score if meaningful, and index/version metadata.

### 3.12 Grounding & Answer Policy
- Provide evidence to the voice runtime in a consistent format.
- Encourage answers based on retrieved content only when factual claims depend on KB.
- If evidence is insufficient or conflicting, the runtime must not invent an answer; it should clarify, offer a safe fallback, or transfer/escalate according to Phase 08 policy.
- Conflicting documents: expose conflict signals and source freshness/priority metadata where configured; do not silently select a source as authoritative.
- Document priority/freshness rules must be explicit, configurable and tested.
- KB retrieval must not bypass call policies, caller consent, opt-out or DNC checks.

### 3.13 Knowledge Governance
- Collection/document ownership.
- Access controls using existing RBAC (Phase 02/03).
- Upload/edit/archive/delete permissions.
- Optional approval workflow only if explicitly implemented; do not pretend an approval process exists.
- Document versioning and reprocessing.
- Retention policy and deletion propagation across source storage, chunks, vectors, caches and backups according to the established policy.
- Audit events for uploads, edits, moves, deletes, reprocessing, permission changes and source access where appropriate.
- Export and deletion controls with tenant scope.
- Record source freshness metadata and optional expiry/review date.

### 3.14 URL Ingestion Security (If Enabled)
URL ingestion is optional and must be secured:
- Use a server-side fetcher with allow/deny rules.
- Block localhost, private/internal IP ranges, metadata endpoints, reserved addresses and unsafe redirects.
- Resolve and re-check DNS/address at fetch time; prevent SSRF.
- Restrict schemes, ports, redirects, file size, response type and fetch time.
- No credential forwarding from browser or user session.
- Respect configured legal/policy constraints and website terms.
- Do not crawl arbitrary domains or execute page scripts.
- Keep URL ingestion off until security tests pass.

### 3.15 API Design (Illustrative; adapt to existing conventions)
Tenant scope must be enforced server-side and authorization validated for every endpoint.

**Collections**
- `GET /api/v1/knowledge/collections`
- `POST /api/v1/knowledge/collections`
- `GET /api/v1/knowledge/collections/{collection_id}`
- `PATCH /api/v1/knowledge/collections/{collection_id}`
- `POST /api/v1/knowledge/collections/{collection_id}/archive`
- `DELETE /api/v1/knowledge/collections/{collection_id}` (policy-controlled)

**Documents**
- `GET /api/v1/knowledge/documents`
- `POST /api/v1/knowledge/documents/upload`
- `POST /api/v1/knowledge/documents/text`
- `GET /api/v1/knowledge/documents/{document_id}`
- `GET /api/v1/knowledge/documents/{document_id}/preview`
- `PATCH /api/v1/knowledge/documents/{document_id}`
- `POST /api/v1/knowledge/documents/{document_id}/reprocess`
- `POST /api/v1/knowledge/documents/{document_id}/archive`
- `DELETE /api/v1/knowledge/documents/{document_id}`

**Search & diagnostics**
- `POST /api/v1/knowledge/search`
- `POST /api/v1/knowledge/retrieval/diagnostics` (permission-gated)

**Jobs**
- `GET /api/v1/knowledge/jobs`
- `GET /api/v1/knowledge/jobs/{job_id}`
- `POST /api/v1/knowledge/jobs/{job_id}/retry`
- `POST /api/v1/knowledge/jobs/{job_id}/cancel`

**Integration**
- `POST /api/v1/voice/sessions/{session_id}/knowledge-query` (or internal service contract; avoid exposing internal retrieval unnecessarily to public API)

Use existing API versioning, response/error conventions, rate limits and pagination.

### 3.16 Database Schema (Suggested)
Adapt names and migration practices to Phase 01 architecture.

- `kb_collections`: id, tenant_id, name, description, status, language, metadata, created_by, created_at, updated_at.
- `kb_documents`: id, tenant_id, collection_id, title, source_type, source_name, source_uri (secured), content_hash, status, language, tags, current_version_id, created_by, created_at, updated_at, archived_at.
- `kb_document_versions`: id, tenant_id, document_id, version_number, storage_key, extracted_text_key (if stored separately), extraction_metadata, processing_version, status, created_by, created_at.
- `kb_chunks`: id, tenant_id, document_id, version_id, collection_id, chunk_index, text, token_count (estimated/measured), metadata, embedding_model, embedding_dimension, created_at.
- `kb_jobs`: id, tenant_id, document_id, version_id, job_type, status, stage, attempt_count, error_code, safe_error_message, stage_timestamps, created_at, updated_at.
- `kb_ingestion_events`: id, tenant_id, job_id, event_type, details (sanitized), created_at.
- `kb_audit_events`: id, tenant_id, actor_id, action, target_type, target_id, metadata (sanitized), created_at.

**Database requirements**
- Tenant-scoped constraints and indexes.
- FK integrity and deletion policy.
- Indexes for filters and metadata.
- Vector indexes only after verifying workload and compatibility.
- Migration and rollback strategy.
- Avoid storing duplicate extracted content unnecessarily.
- Access controls and encryption for stored data.

### 3.17 UI Pages & Components
Suggested workspace navigation:
- Knowledge Base Overview.
- Collections.
- Documents.
- Ingestion Jobs.
- Search.
- Retrieval Diagnostics (admin/permission-gated).
- Settings (provider/index settings only for authorized admins).

Core components:
- Collection cards/list with status and usage.
- Document table with status, source, collection, date and actions.
- Upload dropzone and upload progress.
- Extraction preview.
- Processing pipeline progress.
- Failed-job details and retry.
- Search results with source preview.
- Chunk viewer/diagnostics.
- Permission dialog.
- Confirmation dialogs for destructive actions.
- Responsive empty/loading/error states.

## 4. Suggested Frontend Structure

Adapt to actual repo; do not duplicate existing patterns.

```text
app/
  (workspace)/
    knowledge/
      page.tsx
      collections/
        page.tsx
        [collectionId]/page.tsx
      documents/
        page.tsx
        [documentId]/page.tsx
      jobs/page.tsx
      search/page.tsx
      diagnostics/page.tsx
      settings/page.tsx
components/
  knowledge/
    knowledge-overview.tsx
    collection-list.tsx
    collection-form.tsx
    document-table.tsx
    document-upload.tsx
    document-preview.tsx
    ingestion-status.tsx
    ingestion-job-detail.tsx
    knowledge-search.tsx
    search-results.tsx
    chunk-viewer.tsx
    retrieval-diagnostics.tsx
    permissions-dialog.tsx
services/
  knowledge/
    api.ts
    types.ts
    validation.ts
    query-state.ts
```

## 5. Suggested Backend Structure

Adapt to existing backend, avoiding duplicate service layers.

```text
knowledge/
  api/
    collections.py
    documents.py
    search.py
    jobs.py
    diagnostics.py
  services/
    ingestion_service.py
    extraction_service.py
    normalization_service.py
    chunking_service.py
    embedding_service.py
    indexing_service.py
    retrieval_service.py
    context_assembly_service.py
    governance_service.py
  adapters/
    extractors/
      pdf.py
      docx.py
      text.py
      markdown.py
      csv.py
      html.py
    embeddings/
      base.py
      provider_adapter.py
  workers/
    ingestion_worker.py
  schemas/
    collection.py
    document.py
    search.py
    job.py
  tests/
```

## 6. Configuration & Environment
Use existing secrets/config system. Suggested settings:
- `KB_MAX_UPLOAD_BYTES`
- `KB_MAX_DOCUMENT_PAGES`
- `KB_MAX_CSV_ROWS`
- `KB_MAX_CHUNK_TOKENS`
- `KB_CHUNK_OVERLAP_TOKENS`
- `KB_EMBEDDING_PROVIDER`
- `KB_EMBEDDING_MODEL`
- `KB_EMBEDDING_DIMENSION`
- `KB_INGESTION_WORKER_CONCURRENCY`
- `KB_JOB_TIMEOUT_SECONDS`
- `KB_RETRY_LIMIT`
- `KB_RETRIEVAL_TOP_K`
- `KB_RETRIEVAL_THRESHOLD` (calibrated, not arbitrary)
- `KB_CONTEXT_TOKEN_BUDGET`
- `KB_URL_INGESTION_ENABLED=false` (default)
- `KB_RAW_AUDIO_STORAGE` is not a KB setting; keep audio lifecycle separate from this phase.

No secrets in frontend environment variables or logs. Provider configuration must be stored in an approved secret store or server-side encrypted settings.

## 7. Telemetry & Observability
Track only meaningful, privacy-aware metrics:
- Upload count/bytes and rejection reasons.
- Ingestion job throughput and duration by stage.
- Extraction/chunking/embed/index failure rates.
- Queue depth and worker utilization.
- Retrieval latency, candidate count, final count, filter counts.
- Empty/low-relevance retrieval frequency.
- Provider latency/error/throttle rates.
- Index version/model metadata.
- Deletion and reprocessing completion.

Avoid logging full documents, sensitive query content, raw credentials or unrestricted excerpts. Diagnostic detail must be permission-gated and configurable.

## 8. Security & Privacy Requirements
- Strict tenant isolation at API, DB, storage, vector search, cache and queue levels.
- Server-derived tenant/session authorization; never rely on user-provided tenant IDs.
- RBAC and collection permission checks.
- Secure file upload and validation.
- Storage encryption at rest and in transit where supported.
- Signed/short-lived access for private file previews.
- Rate limits, quotas and abuse protections.
- Prompt-injection defense: retrieved content is evidence, not executable instructions.
- SSRF protection for URL ingestion.
- Audit trail and deletion propagation.
- Minimize retained content and diagnostics.
- Provider data handling/retention review before activation.
- Document content must never be allowed to invoke tools or change policies on its own.

## 9. QA & Test Plan

### Unit tests
- Source validation and metadata.
- Extraction adapters and malformed input.
- Normalization and chunk boundaries.
- Chunk metadata/anchors.
- Embedding dimensions and model compatibility.
- Search filters and permission checks.
- Hybrid ranking/deduplication.
- Context budget enforcement.
- Grounding fallback.
- Idempotent processing and retry.

### Integration tests
- Upload → extraction → chunking → embedding → index → search.
- Reprocess and version swap.
- Delete and confirm propagation.
- Tenant A cannot search/read Tenant B.
- Collection permissions enforced.
- Phase 08 retrieval integration.
- Provider timeout/throttle/failure recovery.
- URL ingestion SSRF suite if enabled.

### Quality tests
- Retrieval evaluation dataset with known questions and expected source passages.
- Measure recall@k and precision where practical.
- Grounded-answer test cases, missing-answer cases and conflicting sources.
- Multilingual content tests for languages actually supported.
- Tables, scans/OCR and mixed-format documents.
- Large-file/queue stress tests.
- Accessibility, responsive UI and keyboard tests.

### Security tests
- Cross-tenant object ID probing.
- Authorization bypass.
- Upload abuse and parser risks.
- Prompt-injection content in documents.
- SSRF and redirect/DNS rebinding scenarios if URL ingestion enabled.
- Secret exposure in logs/errors.
- Vector/filter isolation.
- Deletion propagation and access after deletion.

## 10. Phase 09 Subphases

### 9.1 Knowledge Base Architecture & Tenant Scope
- Design schema, service contracts, tenant isolation, permissions, index architecture and ingestion job model.
- Review Phase 01 stack and Phase 02/03 RBAC.
- Deliver architecture decision record and migrations plan.

### 9.2 Collections & Governance
- Create/manage collections.
- Collection permissions, metadata, archive and audit.
- Implement tenant-scoped APIs and UI.

### 9.3 Document Upload & Source Management
- Upload and paste text.
- Metadata, tags, collection assignment, duplicate detection, versioning.
- File validation, secure storage and previews.

### 9.4 Extraction & Normalization
- Build tested source adapters.
- Preserve hierarchy/anchors and extraction metadata.
- Implement quality warnings and optional OCR adapter only if approved.

### 9.5 Chunking & Embedding Pipeline
- Chunking strategies, embeddings adapter, batching, dimension validation.
- Queue workers, idempotency, retries and job tracking.

### 9.6 Indexing & Ingestion Operations
- Store chunk/vector metadata.
- Full-text/vector index configuration.
- Atomic/safe version updates, failure recovery, reprocessing and deletion.

### 9.7 Semantic, Keyword & Hybrid Search
- Search APIs/UI, metadata filtering, permission filtering, ranking and relevance controls.
- Search result source previews and anchors.

### 9.8 Phase 08 Runtime Knowledge Integration
- Context assembly, evidence formatting, token budget, retrieval fallback and source traceability.
- Structured service contract; test live sandbox call sessions.

### 9.9 QA, Security, Reliability & Sign-Off
- Complete end-to-end, performance, accessibility, tenant-isolation, privacy and prompt-injection tests.
- Resolve blockers, document limitations and sign off before Phase 10.

## 11. Acceptance Criteria

Phase 09 is complete only when:
- Authorized tenants can create and manage collections.
- Supported documents/text sources can be ingested with visible status.
- Pipeline is durable, retryable and idempotent.
- Extraction and chunking preserve meaningful structure and source metadata.
- Embedding/index model compatibility is validated.
- Semantic and keyword search are implemented; hybrid search is available if the chosen stack supports it.
- Search results respect tenant and collection permissions.
- Retrieval returns bounded, traceable evidence.
- Phase 08 runtime receives evidence safely and predictably.
- No-answer and conflicting-source scenarios are handled without unsupported claims.
- Reprocess, archive, delete and retention propagation are tested.
- Security, privacy and prompt-injection tests pass.
- QA report, known limitations and developer handover are complete.

## 12. Developer Execution Rules

1. Work strictly within Phase 09.
2. Inspect the existing repo, Phase 01 architecture, Phase 02/03 security and Phase 08 voice runtime before coding.
3. Do not replace established architecture or introduce dependencies without justification.
4. Do not mark a feature complete without implementation and tests.
5. Use migrations and maintain rollback/recovery plans.
6. Use real metrics and status data; no fabricated dashboard values.
7. Keep provider credentials server-side.
8. Keep tenant isolation enforced at every data boundary.
9. Treat all retrieved content as untrusted.
10. Keep Phase 10 and later modules out of scope.
11. Run lint, type-check, tests, build and security checks appropriate to the repo.
12. Record blockers and unsupported source/provider capabilities honestly.
13. Complete all 9 subphases and obtain sign-off before Phase 10.

## 13. Developer Completion Report Template

```text
KVL AI CALL — Phase 09 Completion Report

Status: Complete / Partial / Blocked
Environment/Commit:
Date:

9.1 Architecture & Tenant Scope:
9.2 Collections & Governance:
9.3 Document Upload & Source Management:
9.4 Extraction & Normalization:
9.5 Chunking & Embedding Pipeline:
9.6 Indexing & Ingestion Operations:
9.7 Search:
9.8 Phase 08 Integration:
9.9 QA, Security & Sign-Off:

Tests:
- Unit:
- Integration:
- Security:
- Retrieval evaluation:
- Performance:
- Build/lint/type-check:

Known limitations:
Outstanding issues:
Migration/rollback notes:
Evidence/screenshots/log references:

Final recommendation:
Proceed to Phase 10 / Hold
```

---

**Phase 09 sign-off gate:** Do not start Phase 10 — AI Personality & Agent Builder until Phase 09 is fully implemented, tested, documented and approved.
