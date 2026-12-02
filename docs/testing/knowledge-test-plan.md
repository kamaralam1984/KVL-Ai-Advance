# Knowledge Base Test Plan (Phase 9)

Maps the Phase 9 spec §9 to automated tests.

- PostgreSQL with pgvector runs for real: RLS as `kvl_app`, generated `tsvector`, cosine distance.
- Voyage is emulated over a mock HTTP transport. Search tests use an offline hashing embedder, so the vector SQL runs without network.
- Test PDF and DOCX files are generated in-test.

Run:

- `cd apps/api && KVL_TEST_DATABASE_URL=… .venv/bin/pytest -q tests/test_kb_*.py tests/test_cli_voice_kb.py`
- `pnpm --filter @kvl/web exec vitest run tests/knowledge.test.tsx`
- `pnpm --filter @kvl/web test:e2e e2e/knowledge.spec.ts` (needs the `kb-worker` container)

## Unit

| Spec item                                         | Tests                                                                                                                                                                                                      |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Source validation and metadata                    | `test_upload_validation_rejects_bad_files` (wrong type, bad magic bytes, broken zip, binary "text", non-UTF-8, empty), `test_upload_validation_accepts_and_hashes` (size cap, path-stripped name, SHA-256) |
| Extraction adapters and malformed input           | `test_pdf_pages_anchors_and_scanned_page_warning`, `test_docx_headings_sections_and_tables_as_rows`, `test_markdown_html_csv_and_text`, `test_normalise_keeps_devanagari_and_content`                      |
| Parser safety                                     | `test_docx_with_external_entity_or_dtd_is_refused` (XXE and entity expansion)                                                                                                                              |
| Chunk boundaries, metadata, anchors               | `test_sections_are_repeated_and_size_is_respected`, `test_hindi_sentences_split_at_the_danda`, `test_rows_pack_with_ranges_and_no_overlap_pages_split`, `test_giant_single_word_and_estimates`             |
| Embedding dimensions, model compatibility, errors | `test_voyage_request_batching_and_ordering`, `test_voyage_http_errors`, `test_voyage_timeouts_and_bad_payloads`, `test_no_key_means_no_embedder`                                                           |
| Storage isolation                                 | `test_put_get_delete_and_usage`, `test_cross_tenant_and_traversal_are_refused`                                                                                                                             |

## Integration

| Spec item                                                   | Tests                                                                                                                                                           |
| ----------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Upload → extraction → chunking → embedding → index → search | `test_ingest_search_preview_and_versions`, `test_pdf_anchors_duplicates_and_scanned_failure`, `test_semantic_and_hybrid_search_with_embeddings`                 |
| Reprocess and version swap                                  | `test_ingest_search_preview_and_versions` (old version searchable until the new one is indexed; superseded vectors dropped)                                     |
| Idempotent processing, retry, dead letter, cancel           | `test_retries_dead_letter_retry_and_cancel`                                                                                                                     |
| Delete and propagation                                      | `test_archive_delete_propagation_and_tenant_isolation` (rows, vectors, files, jobs)                                                                             |
| Tenant A cannot read Tenant B                               | same test (API 404 and raw SQL as `kvl_app` for documents, chunks, collections, jobs); `test_voice_evidence_is_scoped_bounded_and_carries_conflict_signals`     |
| Collection permissions                                      | `test_collections_access_and_governance` (restricted collections hidden, membership, viewer has no access)                                                      |
| Phase 8 retrieval integration                               | `test_pipeline_receives_fenced_kb_evidence`, `test_ai_test_call_kb_scope_is_validated`                                                                          |
| Provider timeout/throttle/failure recovery                  | retry test (embedding outage → backoff → dead → retry), query-embedding failure degrades to keyword results (`test_semantic_and_hybrid_search_with_embeddings`) |
| URL ingestion SSRF suite                                    | **Not applicable**: URL ingestion is not implemented and stays off                                                                                              |

## Quality

| Spec item                                        | Evidence                                                                                                                                                                                                                              |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Retrieval evaluation set, recall@k               | `test_retrieval_evaluation`: 10 passages and 12 questions (English, Hindi, Hinglish). Keyword recall@1 1.00, recall@3 1.00; hybrid with the hash embedder recall@1 0.92, recall@3 1.00. Voyage run pending a key (`KB_EVAL_VOYAGE=1`) |
| Grounded, missing-answer and conflicting sources | Conflicting pair returned together with priority and freshness (`test_voice_evidence_…`). Empty retrieval tells the model not to invent (Phase 8 `evidence_block([])`)                                                                |
| Multilingual content                             | Devanagari extraction, normalisation, danda chunking, Hindi keyword and hybrid search                                                                                                                                                 |
| Tables, scans, mixed formats                     | DOCX tables and CSV rows as anchored passages; scanned pages reported, never guessed                                                                                                                                                  |
| Accessibility, responsive, keyboard              | Web `tests/knowledge.test.tsx`; E2E `e2e/knowledge.spec.ts` with axe on desktop, tablet and mobile                                                                                                                                    |

## Security

| Spec item                                   | Tests                                                                                                                                                |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cross-tenant object ID probing              | 404 for another workspace's documents; search returns nothing; RLS raw SQL                                                                           |
| Authorisation bypass                        | Agents cannot create, viewers cannot read, diagnostics needs `kb.diagnostics`, restricted collections are invisible                                  |
| Upload abuse and parser risks               | Type and content checks, size cap, zip member cap, defusedxml, binary rejection                                                                      |
| Prompt injection in documents               | A hostile `</evidence>` is stripped; evidence lives in the user turn only (`test_pipeline_receives_fenced_kb_evidence`)                              |
| Secret exposure                             | Voyage key never in errors (`test_voyage_http_errors`)                                                                                               |
| Vector / filter isolation                   | Every search joins on tenant, visible collections, current version, ready and non-archived; vectors are compared only within one model and dimension |
| Deletion propagation, access after deletion | Delete test (404, no hits, no rows, no files)                                                                                                        |
