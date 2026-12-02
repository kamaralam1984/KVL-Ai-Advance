# ADR-1801: Analytics & Reports

- **Status:** Proposed (implemented; awaiting owner approval) · **Date:** 2026-12-02 · **Phase:** 18

## Decisions

1. **One metric registry** (`app/services/analytics/metrics.py`): 44 metrics across 9 domains (calls, AI, campaigns, call center, follow-ups, CRM, intelligence, reviews, workflows). Each has id, label, description, formula in words, unit, null behaviour, permission, version. UI and exports only show registry definitions.
2. **Live queries, no pre-aggregation yet.** Metrics are computed from the source modules' tables at request time (tenant, time window, timezone, allowlisted dimensions and equality filters, max 8 metrics, 500 rows, 366 days). This keeps one source of truth and zero reconciliation drift at current volumes. Scaling plan: add daily aggregate tables per domain fed by the worker when query time exceeds the budget (each response returns `query_ms`). Freshness is shown as "live" with the computation time and last call time.
3. **Counting rules** are written in the module docstring (calls vs attempts, connected = provider answer, transfers, retries, reprocessing, executions vs steps, cohort conversion). Ratios are null on a zero denominator; totals always return one row (0, never "no rows").
4. **Comparison period** = the immediately preceding window of equal length.
5. **Permissions:** `analytics.view` (aggregates), `analytics.view_agent` (per-agent breakdowns and filters), `analytics.reports.manage`, `analytics.export`, `analytics.schedule`, `analytics.data_quality` (admins). Agents have no analytics access by default.
6. **Saved reports** are private or workspace-shared, versioned on every save, archived (not deleted). No public links.
7. **Exports** (CSV/JSON) are generated synchronously (≤5 MB), stored with a hashed token, expire after 24 h, audited on creation and download, formula-injection safe. Filenames carry no data.
8. **Scheduled reports** reuse the DST-aware workflow scheduler; recipients must be active members (no external recipients); at delivery each recipient's access is re-checked and anyone without it is skipped and counted. Delivery is an in-app notification (optionally email) that links into the app — no data in the message.
9. **Data quality:** eight checks (duplicate provider call ids, finished calls without end time, answered calls without duration, stuck unknown calls, attempts without call, stuck analyses, unprocessed workflow events, unknown disposition codes); issues open and resolve automatically; admin page.
