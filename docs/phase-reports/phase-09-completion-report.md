# Phase 9 Completion Report: AI Brain & Knowledge Base

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_09_AI_BRAIN_KNOWLEDGE_BASE.md`
- **Architecture:** [ADR-901](../architecture/decisions/ADR-901-knowledge-base-architecture.md) (with implementation notes)
- **Authorization:** on 2026-11-30 the owner asked to complete Phase 8, then Phase 9 through 9.9, then Phase 10. Vendor choices were left to engineering, as in Phase 8.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 9.1–9.9 are implemented and verified by unit, integration (PostgreSQL + pgvector + the real worker), retrieval-evaluation, web and E2E tests.
- [ ] **Semantic search live check:** needs `VOYAGE_API_KEY`. Without it the knowledge base runs keyword-only, and the UI and API say so. Run `KB_EVAL_VOYAGE=1 pytest tests/test_kb_eval.py` to record Voyage recall, including Hindi.
- [ ] ADR-901 owner approval (pgvector image, Voyage, local file volume, DB job queue).

## What was built

| Subphase                  | Delivered                                                                                                                                                                                                                                                                    |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 9.1 Architecture          | ADR-901; pgvector 0.8.0 compiled into the existing `postgres:17.6-alpine` image (same base, data volume preserved); migration 0009 (7 tables, RLS, `kb.*` permissions); storage adapter (UUID/hex-only keys, tenant-bound, atomic writes, private files)                     |
| 9.2 Collections           | CRUD, unique active names, `all_members` / `restricted` with member lists, archive/restore, delete only when archived and empty, audit (`kb.*` events), hidden-as-404 for unauthorised users                                                                                 |
| 9.3 Documents             | Upload (PDF, DOCX, TXT, MD, CSV, HTML) with extension + content checks and size cap; pasted text; SHA-256 duplicates reported (409) unless explicitly allowed; versions; preview; metadata (tags, language, priority, review date); move; archive; delete propagation        |
| 9.4 Extraction            | Adapters with anchors (pages, sections, table rows); quality warnings (scanned pages, page/row caps); no OCR and no invented text; DOCX via `zipfile` + `defusedxml` (XXE and entity bombs refused)                                                                          |
| 9.5 Chunking & embeddings | Structure-aware chunker (sections repeated, sentence/word boundaries incl. the Hindi danda, page-precise PDF chunks, row packing, prose-only overlap); Voyage adapter (batched, index-ordered, dimension-checked, normalised errors); keyword-only mode without a key        |
| 9.6 Indexing & operations | `kb-worker` service; `kvl_kb_claim_job()` with leases and `SKIP LOCKED` (migration 0010); stages with timestamps and events; idempotent retries; backoff, dead letter, retry and cancel; atomic version swap; superseded vectors dropped                                     |
| 9.7 Search                | Keyword (`simple` config, prefix-OR terms, phrase queries), semantic (pgvector cosine, same-model only), hybrid (RRF k=60, ≤ 3 per document); filters; diagnostics (`kb.diagnostics`); honest degraded mode                                                                  |
| 9.8 Phase 8 integration   | `voice_evidence()` bridge; AI test calls accept `kb_collection_ids` (visible + active only); bounded evidence (≤ 4 passages, token budget) fenced as untrusted data with priority/updated/stale; conflict rule in the platform prompt; `retrieval_ms` and hit/empty counters |
| 9.9 QA                    | Retrieval evaluation set; security, isolation and propagation tests; web tests; E2E on 3 viewports with axe; docs                                                                                                                                                            |

**UI:** AI Brain page (overview with honest search mode and limits, collections, search with optional diagnostics), collection page (documents, upload, paste, duplicate handling, archive/restore/delete) and document page (versions with extraction warnings, jobs with retry/cancel, extracted text, reprocess/archive/delete). The AI test call dialog now lets you pick knowledge collections.

Docs: [guide](../knowledge/README.md) · [API](../api/knowledge-endpoints.md) · [test plan](../testing/knowledge-test-plan.md) · [permissions](../security/permissions.md#knowledge-base-phase-9).

## Acceptance criteria (spec §11)

| Criterion                                                    | Evidence                                                                                        |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------- |
| Authorised tenants create and manage collections             | `test_collections_access_and_governance`; E2E                                                   |
| Documents and text ingested with visible status              | `test_ingest_search_preview_and_versions`; E2E waits for _Ready_ from the real worker           |
| Pipeline durable, retryable, idempotent                      | `test_retries_dead_letter_retry_and_cancel`; leases + `SKIP LOCKED`; chunk delete-before-insert |
| Extraction and chunking keep structure and metadata          | Extraction and chunker tests (pages, sections, rows, tables)                                    |
| Embedding/index model compatibility validated                | Dimension check on every batch; search compares only same-model vectors                         |
| Semantic and keyword search; hybrid when supported           | `test_semantic_and_hybrid_search_with_embeddings`                                               |
| Results respect tenant and collection permissions            | Isolation test (API + RLS), restricted-collection test, evidence scope test                     |
| Bounded, traceable evidence                                  | `test_voice_evidence_is_scoped_bounded_and_carries_conflict_signals`                            |
| Phase 8 receives evidence safely                             | `test_pipeline_receives_fenced_kb_evidence`                                                     |
| No-answer and conflicting sources without unsupported claims | Conflict pair returned with priority/freshness; empty evidence → "do not invent"                |
| Reprocess, archive, delete and propagation tested            | Version-swap test; archive/delete test (rows, vectors, files, jobs)                             |
| Security, privacy, prompt-injection tests                    | XXE, upload abuse, fence-escape, key-leak, cross-tenant tests                                   |
| QA report, limitations, handover                             | This document and the linked docs                                                               |

## Measured results

**Retrieval evaluation** (`test_retrieval_evaluation`, 10 passages and 12 questions in English, Hindi and Hinglish):

| Mode    | Embedder                         | recall@1      | recall@3      |
| ------- | -------------------------------- | ------------- | ------------- |
| keyword | n/a                              | 1.00          | 1.00          |
| hybrid  | offline hashing (plumbing check) | 0.92          | 1.00          |
| hybrid  | Voyage `voyage-3.5`              | _pending key_ | _pending key_ |

The hashing embedder is not a semantic model. Semantic quality is measured with Voyage on the same set once a key exists.

## Test results (2026-11-30, local)

| Suite                                                                                   | Result                                                                                                          |
| --------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| API `pytest` (PostgreSQL + pgvector, RLS as `kvl_app`, migrations up/down/up and drift) | **380 passed** in the last full run; knowledge base suites 38 tests (re-run individually after the final fixes) |
| API lint / types (`ruff`, `mypy`)                                                       | Clean                                                                                                           |
| Web unit (`vitest`)                                                                     | 116 passed                                                                                                      |
| Web `tsc --noEmit`, `eslint`                                                            | Clean                                                                                                           |
| E2E (Playwright, desktop/tablet/mobile, axe), real `kb-worker` container                | **45 passed**, 16 skipped (by design), 0 failed                                                                 |

## Issues found and fixed during the phase

- **Duplicate collection name returned 500:** the unique violation fires at `flush`, before the code that caught it at `commit`. Now caught at flush → `kb_collection_exists`.
- **"purifier" did not find "purifiers":** the `simple` config does not stem and the default query used AND. Plain queries now match prefixes joined with OR; phrase queries keep exact semantics.
- **Overlap never applied to long paragraphs:** pieces filled the whole budget. They now leave room for the overlap.
- **Hindi sentences without a space after the danda were not split:** the danda now ends a sentence on its own.
- **PDF citations were coarse (`pp.1-2`):** page changes now start a new chunk.
- **CLI `voice-purge-transcripts` (Phase 8) was unreachable:** it fell into the user-email path. Routing fixed, with a regression test.
- **JSONB key order** made a stage-order assertion flaky; stages are now ordered by timestamp.

## Known limitations

- No OCR; scanned pages are reported as having no text.
- URL ingestion is off and not implemented.
- There is no approval workflow; review dates mark stale content instead.
- No vector index yet: searches scan within the tenant's visible collections. Add HNSW when volumes require it.
- Files live on a local volume (`kvl_kb`). Production needs a backed-up volume or the S3 adapter.
- Hindi semantic quality is unverified until the Voyage evaluation runs.

## Final recommendation

Proceed to Phase 10 (owner's instruction). Add `VOYAGE_API_KEY` and run the Voyage evaluation when available. Approve ADR-901.
