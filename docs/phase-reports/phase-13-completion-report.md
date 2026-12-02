# Phase 13 Completion Report: Campaign Management

- **Date:** 2026-12-01
- **Spec:** `phase/KVL_AI_CALL_PHASE_13_CAMPAIGN_MANAGEMENT.md`
- **Architecture:** [ADR-1301](../architecture/decisions/ADR-1301-campaigns.md)
- **Authorization:** the owner asked for Phases 11–13 in one run on 2026-12-01.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 13.1–13.9 are implemented and tested.
- [x] **No calls are placed.** Execution status says "not available until Phase 14" everywhere.
- [ ] ADR-1301 owner approval.

## Subphases

| Subphase                                   | Delivered                                                                                                                                                                                                                                                                      |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 13.1 Architecture                          | Migration `0014` (8 tables, RLS; triggers make versions, audience snapshots, records and approvals immutable); `campaigns.*` permissions; Campaign Manager navigation                                                                                                          |
| 13.2 Wizard & goals                        | Seven-step workspace: basics, goals and outcome categories, required fields; save with optimistic revision                                                                                                                                                                     |
| 13.3 Agent binding                         | Immutable agent version; readiness for voice (Phase 11), knowledge (Phase 9), engine keys (Phase 8), required fields and Testing Lab evidence (Phase 12, policy-controlled)                                                                                                    |
| 13.4 Audience                              | CRM filters or a CSV/XLSX file matched to the CRM; server eligibility (consent unknown never eligible, DNC, duplicates, suppression tags, overlap with live campaigns, time zone from the number or review); immutable snapshots; masked records view; formula-safe CSV report |
| 13.5 Schedule & policy                     | Dates, time-zone strategy, days, windows within platform and workspace hours, blackout dates; preview (calendar, per-zone windows, no estimates); attempt policy knobs, capped, with never-retry outcomes                                                                      |
| 13.6 Rules & validation                    | Qualification, handoff, escalation and follow-up rules; fixed safety list; readiness (blocked, warning, info); immutable version with config hash                                                                                                                              |
| 13.7 Approval & lifecycle                  | Server state machine; submit with warning acknowledgement; approve (no self-approval by default) or reject (reason required); invalidation on material change (confirmation, recorded); schedule, pause, resume, cancel, archive; activity timeline and audit                  |
| 13.8 Templates, monitor, Phase 14 contract | Templates without contact data, applied as drafts; monitor shows no fake metrics; `execution-contract` and `execution-status` endpoints                                                                                                                                        |
| 13.9 QA                                    | Tests below; docs: [guide](../campaigns/README.md), [API](../api/campaign-endpoints.md), [test plan](../testing/campaigns-test-plan.md), [permissions](../security/permissions.md#campaigns-phase-13)                                                                          |

## Test results: Phases 11–13 together (2026-12-01, local)

| Suite                                                                        | Result                                                                                                                                                                                                                                                                                                                   |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| API `pytest` (PostgreSQL, RLS as `kvl_app`, migrations up/down/up to `0014`) | **417 passed**, 0 failed                                                                                                                                                                                                                                                                                                 |
| API `ruff` / `mypy`                                                          | Clean                                                                                                                                                                                                                                                                                                                    |
| Web `vitest`                                                                 | **162 passed** (17 files)                                                                                                                                                                                                                                                                                                |
| Web `tsc --noEmit`, `eslint`                                                 | Clean                                                                                                                                                                                                                                                                                                                    |
| E2E (Playwright, desktop/tablet/mobile + axe)                                | Final full run: **58 passed**, 16 skipped (by design), **2 failed**. Both failures are the Phase 10 Voice Lab pitch test (tablet and mobile), which **passes 3/3 when run alone**. The fake-mic pitch detection is load-sensitive in the full parallel run. All new Phase 11–13 specs pass on desktop, tablet and mobile |

## Issues found and fixed

- **Audience snapshots failed to save.** The insert-then-update pattern was rejected by the immutability trigger (correct behaviour). Snapshots are now computed fully and inserted once.
- **One invalid phone number in an upload aborted the whole import.** The CRM normaliser raises for invalid numbers; those rows are now excluded as `invalid_phone`.
- **A test depended on the order of approval rows.** Two rows in one transaction share a timestamp, so the test now checks membership instead of order.

## E2E issues found and fixed

- **Campaign workspace jumped back to the first tab.** After each save or snapshot the editor remounted and the selected tab reset to "Basics". The tab state now lives in the parent component.
- **Testing Lab console showed "Not evaluated yet" after Evaluate.** The console preferred stale local state over the refreshed session. It now uses fresh server data.
- **Testing Lab E2E selector also matched a button.** "Caller turn 1" also matched the "Remove caller turn 1" button; the E2E now uses exact labels.

## Known limitations

- The audience can be built from CRM filters or a file. There is no "saved segment" object yet, and no synthetic test audience.
- Time zones that libphonenumber reports as more than one zone (for example some US numbers) go to review.
- Scheduling stores the plan only. Dispatch, queues, pacing and outcomes arrive in Phase 14.

## Final recommendation

Approve ADR-1101, ADR-1201 and ADR-1301. Phase 14 should consume only the `execution-contract`.
