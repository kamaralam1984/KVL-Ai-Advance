# Phase 17 Completion Report: Workflow Automation

- **Date:** 2026-12-02 · **Spec:** `phase/KVL_AI_CALL_PHASE_17_WORKFLOW_AUTOMATION.md` · **ADR:** [ADR-1701](../architecture/decisions/ADR-1701-workflow-automation.md) · **Guide:** [workflows](../workflows/README.md)
- **Authorization:** the owner asked to build Phases 17-20 without stopping; Phase 16 sign-off is still pending.

## Delivered

Migration `0021` (10 tables, RLS, 14 `workflow.*` permissions); event outbox wired into CRM, calls, call center, campaigns and intelligence; tri-state condition engine; graph validation (paths, loops, missing context, sensitive actions); DST-aware schedules; durable engine with leases, idempotent steps, retries with jitter, dead letter, needs-attention, replay, cancel, timeouts and loop protection; approvals (no self-approval, reason to reject, expiry); signed inbound webhooks; SSRF-safe signed outbound endpoints; in-app notifications; `/workflows` (list, executions monitor, approvals, endpoints, notifications) and the structured builder with autosave, validation, test mode, publish, rollback and live rocker switch.

Also in this phase: the **gold machine-panel switch kit** (lever toggle, rocker, push button, selector, emergency stop, gold slide `Toggle` used site-wide).

## Tests (2026-12-02)

| Suite      | Result                                                                                                                   |
| ---------- | ------------------------------------------------------------------------------------------------------------------------ |
| API pytest | **457 passed** (6 Phase 17 tests)                                                                                        |
| Web vitest | 192 passed (incl. builder and switches)                                                                                  |
| E2E        | full run 84 passed / 16 skipped / 3 failed (one selector in the new spec, all viewports) → fixed; workflows spec **4/4** |

## Issues found and fixed

- Failed action attempts were rolled back with the transaction (attempt counter never reached the limit) → the attempt is committed before the action runs.
- A one-off schedule run early could run twice → one-off schedules disable after their run.
- Notification body was wrongly required → optional fields in the catalog.
- Replay erased attempt history → history kept; a replay is one more attempt.

## Not offered (documented)

Single AI-call requests from workflows (no approved Phase 14 single-call interface), SMS/WhatsApp to contacts (no consent-enforcing provider), custom code.
