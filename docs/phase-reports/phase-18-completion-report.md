# Phase 18 Completion Report: Analytics & Reports

- **Date:** 2026-12-02 · **Spec:** `phase/KVL_AI_CALL_PHASE_18_ANALYTICS_REPORTS.md` · **ADR:** [ADR-1801](../architecture/decisions/ADR-1801-analytics-reports.md) · **Guide:** [analytics](../analytics/README.md)

## Delivered

Migration `0022` (saved reports, schedules, exports, data-quality issues; RLS; 6 `analytics.*` permissions); metric registry (44 metrics, 9 domains) with written counting rules; live, permission-aware query engine (allowlisted dimensions/filters, timezone, comparison period); dashboard; report builder with 10 templates; saved/shared versioned reports; token-protected expiring CSV/JSON exports; scheduled delivery with access re-checked per recipient; 8 data-quality checks; `/analytics` UI with the new **panel peripherals** (7-segment KPIs, tower light, indicator lamps, LCD meters) also added to the supervisor floor, workflow monitor and design-system gallery.

## Tests (2026-12-02)

| Suite      | Result                                                    |
| ---------- | --------------------------------------------------------- |
| API pytest | **459 passed**, 0 failed (2 Phase 18 tests)               |
| Web vitest | 193 passed                                                |
| E2E        | analytics + smoke **22/22** (desktop/tablet/mobile + axe) |

## Issues found and fixed

- Totals without a breakdown returned no row on empty data (GROUP BY) → totals always return one row with zeros; ratios stay null.

## Not done

- Pre-aggregated tables (not needed at current volume; plan in the ADR). Schedule management UI is API-first (create/disable via API; listing in UI next).
