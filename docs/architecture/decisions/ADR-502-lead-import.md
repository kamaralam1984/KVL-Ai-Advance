# ADR-502 — Lead Import Pipeline

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 05

## Decision

| Step    | Behaviour                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Upload  | `.csv` (UTF-8, falls back to cp1252; delimiter sniffed) or `.xlsx` (openpyxl, read-only, values only). ≤ 5 MB, ≤ 10,000 rows, ≤ 50 columns, ≤ 500 characters per cell. XLSX must be a real OOXML package; `.xlsm`/VBA and `.xls` are rejected, and total uncompressed size is capped at 60 MB (zip-bomb guard). **Parsed rows are stored on the job row in the database**: no file ever touches disk, no paths are exposed, and the rows are purged when the import runs or 24 h after upload |
| Map     | Header synonyms suggest targets (name, phone, email, company, title, website, source detail, language, status, assignee email, tags, opt-out, custom fields); the user edits the mapping                                                                                                                                                                                                                                                                                                      |
| Preview | Full validation with no writes: counts of valid, invalid and duplicate rows, the first 20 errors, duplicate samples                                                                                                                                                                                                                                                                                                                                                                           |
| Run     | Atomic `uploaded → running` claim (idempotent: a second run gives 400). Runs as a FastAPI background task that **re-validates its tenant and actor** (`enter_job_context`, ADR-305) before writing in batches of 500. Row errors are stored without raw row data                                                                                                                                                                                                                              |
| Result  | Created, updated, skipped and invalid counts, duration, downloadable formula-safe error CSV, tenant audit event `crm.import.completed`                                                                                                                                                                                                                                                                                                                                                        |

**Duplicates** are tenant-scoped exact matches on E.164 phone or lower-cased email, checked against existing leads and earlier rows in the same file.

| Policy           | Effect                                                                                                                                                        |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `skip` (default) | Row is not imported                                                                                                                                           |
| `update`         | Fills **only empty** name, company, title, website and language fields and adds tags. Never changes status, owner or consent, and never clears do-not-contact |
| `create`         | Imported as a separate lead                                                                                                                                   |

**Consent and DNC:** imports never set consent. An opt-out column can only **set** do-not-contact (truthy values); "no" or blank never clears it. Missing tags are created automatically, which is documented for import-permission holders.

**Limits and future work:** the background task runs in the API process. A durable queue (Phase 14 workers) will replace it; a crashed import stays `running` and is visible. Mapping templates are not saved.
