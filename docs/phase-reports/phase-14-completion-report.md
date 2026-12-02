# Phase 14 Completion Report: Auto Dialing Engine

- **Date:** 2026-12-01
- **Spec:** `phase/KVL_AI_CALL_PHASE_14_AUTO_DIALING_ENGINE.md`
- **Architecture:** [ADR-1401](../architecture/decisions/ADR-1401-auto-dialer.md)
- **Guides:** [operator guide](../execution/README.md) · [API](../api/execution-endpoints.md) · [test plan](../testing/execution-test-plan.md) · [permissions](../security/permissions.md#campaign-execution--auto-dialer-phase-14)
- **Authorization:** the owner asked for Phase 14 on 2026-12-01. The Phase 8–13 sign-offs named as gates in the spec are still pending owner approval (ADR-1001, ADR-1101, ADR-1201, ADR-1301).

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 14.1–14.9 are implemented and tested against an emulated provider.
- [ ] **No real call has been placed yet.** That needs a Twilio account, a public HTTPS URL and the voice engine keys (see "Not verified").
- [ ] ADR-1401 owner approval and Phase 14 sign-off.

## Subphases

| Subphase                                | Delivered                                                                                                                                                                                                                                                                                                                                                                                 |
| --------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 14.1 Architecture and state machine     | Migration `0015`: 6 tables with RLS; append-only event log (trigger); `campaigns.execution.*` permissions; run, job and attempt state machines; execution snapshot; idempotent start; one live run per campaign (partial unique index)                                                                                                                                                    |
| 14.2 Queue, reservation, workers        | Dialer tick in the shared worker; `kvl_dialer_live_runs()`; per-tenant advisory lock on a dedicated connection; `SKIP LOCKED` reservation with a durable lease; lease recovery; one dispatch per run per tick (tenant fairness)                                                                                                                                                           |
| 14.3 Eligibility and guardrails         | Live CRM revalidation before every dispatch (consent granted, DNC, opt-out, phone unchanged, eligibility); contact-local windows within workspace and platform hours, blackout dates and schedule bounds; maximum attempts, cooldown, per-day and campaign daily cap; duplicate active call; sandbox allowlist; campaign, workspace, provider, platform and rate limits; structured codes |
| 14.4 Provider adapter and dispatch      | Capability checks (outbound, media streams, callbacks, hangup) and the environment matched to the mode; `place_system_call` reuses the Phase 6 lifecycle (row persisted before the provider; ambiguous → `unknown`, never re-sent); circuit breaker; signed Phase 6 webhooks                                                                                                              |
| 14.5 Attempt and runtime                | Phase 8 voice session issued per call with the pinned agent and voice versions (only the contact's first name is passed); provider-confirmed status mapping; runtime safety hang-ups                                                                                                                                                                                                      |
| 14.6 Retry, disposition, reconciliation | Outcome mapping (provider plus session plus Phase 7 disposition); bounded retry decisions persisted with reasons; provider reconciliation of stale or unknown calls; orphan recovery without double dispatch; late callbacks never reopen jobs                                                                                                                                            |
| 14.7 Controls and live monitor          | Pause (let finish or hang up), resume (revalidated), drain, cancel, campaign emergency stop, workspace emergency stop (admin clear, no auto resume), skip a contact, end a call; console polled every 3 s with an explicit stale state                                                                                                                                                    |
| 14.8 Limits, reporting, observability   | Versioned workspace limits with knobs; platform env guardrails; summary counting contacts and attempts separately with definitions; usage meters; waiting reason (logged on change); event log; audit events; structured worker logs                                                                                                                                                      |
| 14.9 QA and documentation               | Tests below; ADR, guide, API, test plan and permissions docs                                                                                                                                                                                                                                                                                                                              |

## Test results (2026-12-01, local)

| Suite                                                           | Result                                                                                                                                                                                                                                                                         |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| API `pytest` (PostgreSQL, RLS, migrations up/down/up to `0015`) | **423 passed**, 0 failed (final full run, after all fixes)                                                                                                                                                                                                                     |
| Phase 14 API tests                                              | 6/6: 4 policy unit tests plus 2 end-to-end flows against emulated Twilio with signed callbacks                                                                                                                                                                                 |
| API `ruff check .`, `ruff format --check .`, `mypy`             | Clean                                                                                                                                                                                                                                                                          |
| Web `vitest`                                                    | **168 passed** (18 files)                                                                                                                                                                                                                                                      |
| Web `tsc --noEmit`, `eslint`                                    | Clean                                                                                                                                                                                                                                                                          |
| E2E (Playwright, desktop/tablet/mobile + axe)                   | Full run: **65 passed**, 16 skipped (by design), **1 failed**: the Phase 10 Voice Lab pitch test on mobile, the same load-sensitive fake-mic test seen in Phase 13. After the final rebuild, execution, campaigns and Voice Lab specs: **13/13 passed** on all three viewports |

## Issues found and fixed

- **Phase 8 bug: AI-call status callbacks took the wrong path.** `ai_voice` calls were processed as bridge "agent legs". A completed AI call could end up `cancelled` with "ended before the customer was dialled". AI calls are now direct-leg calls in webhook processing, hangup and reconcile.
- **Advisory lock leak (found by the tests).** The per-tenant lock was taken through the ORM session, which returns its connection to the pool on commit. The unlock then ran on a different connection, the lock leaked, and that workspace stopped being processed. The lock now lives on a dedicated connection.
- **Unknown calls did not occupy a slot.** A call whose provider result was ambiguous may still be live, but it was not counted against concurrency. It now counts for 30 minutes.
- **The dry run hid blockers.** When the campaign was not approved, the provider, voice and stop checks were skipped. All blockers are now listed together (found by E2E).
- **The worker could not dial in Docker.** The `kb-worker` service lacked the telephony key, `PUBLIC_API_BASE_URL` and voice keys. They are now passed through.
- **Contrast:** the console freshness line failed WCAG AA on the dark shell (found by axe).
- **CI lint:** unused `noqa` headers in migrations `0013`/`0014` (from Phases 12–13) failed `ruff check .`, which CI runs. They are fixed; earlier reports checked only `app`/`tests`.

## Not verified (needs the owner)

- **A real call end to end**, with a Twilio sandbox or test account, a public HTTPS tunnel, voice keys and your own phone (steps in the [test plan](../testing/execution-test-plan.md#manual-with-real-credentials-owner)). Provider behaviour is verified only against Twilio's documented response shapes.
- Load and soak behaviour with real providers (spec §24 reliability tests ran against the emulated provider only).
- Legal review of contact hours, consent sources and AI disclosure for your markets.

## Known limitations

- Realtime is 3-second polling (marked stale after 10 s without a successful refresh), not SSE or WebSocket.
- Voicemail detection is not used, so a voicemail counts as an answered call.
- The platform concurrency ceiling can be exceeded briefly by (worker processes − 1). Limits are exact per workspace.
- Cost and duration estimates are intentionally absent (no defensible data before real calls).

## Sign-off

| Item                            | Status                                         |
| ------------------------------- | ---------------------------------------------- |
| Security review                 | Pending (owner)                                |
| Tenant isolation review         | Automated tests pass; owner review pending     |
| Consent and suppression review  | Automated tests pass; owner review pending     |
| Reliability review              | Emulated provider only; pending a real sandbox |
| QA review                       | Pending (owner)                                |
| Product sign-off                | Pending (owner)                                |
| Approved to proceed to Phase 15 | Pending (owner)                                |
