# Auto dialer test plan (Phase 14)

Automated: `apps/api/tests/test_execution.py` (PostgreSQL with RLS, Twilio emulated with signed callbacks), `apps/web/tests/execution.test.tsx`, `apps/web/e2e/execution.spec.ts`.

| Area                                                                                                                                                                                          | Covered by                                          |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| State machine, contact windows (local time, weekends, blackout, workspace hours, unknown zone, schedule end), retry decision, outcome mapping, live lead revalidation codes                   | Unit tests (no DB)                                  |
| Dry run never dials; blocked without a route; sandbox blocked with production credentials                                                                                                     | `test_preview_start_dispatch_outcomes_and_controls` |
| Start: confirmation, warnings acknowledgement, idempotent repeat, second start blocked (one live run)                                                                                         | same                                                |
| Queue from the approved snapshot; DNC set after start → excluded right before dispatch, never called                                                                                          | same                                                |
| Dispatch with the pinned agent and voice version; caller first name only; Twilio TwiML stream                                                                                                 | same                                                |
| Signed callbacks (ringing, no-answer, duplicate) → attempt state, outcome, bounded retry                                                                                                      | same                                                |
| Answered → runtime connected → opt-out → no retry; provider-reported duration only                                                                                                            | same                                                |
| Pause/resume; workspace emergency stop (manager cannot clear; no auto resume); cancel; late callback does not reopen a cancelled job                                                          | same                                                |
| Append-only event log; audit events; unauthenticated and unknown campaign access                                                                                                              | same                                                |
| Limits RBAC, bounds, optimistic version; concurrency cap validation                                                                                                                           | `test_lease_recovery_ambiguous_and_limits`          |
| Ambiguous provider result → `unknown`, never re-sent, still occupies a slot                                                                                                                   | same                                                |
| Expired lease → requeued; mid-dispatch crash with no call → not re-sent blindly                                                                                                               | same                                                |
| Campaign emergency stop                                                                                                                                                                       | same                                                |
| Console UI: dry run before start, real-call confirmation, warnings acknowledgement, live meters, audited controls, permission-disabled controls; limits knobs and the stop reason requirement | `execution.test.tsx`                                |
| Real stack: dry run reports real blockers (not approved, no provider, no voice keys), 0 calls; limits knobs persist; axe (WCAG 2 AA); no horizontal overflow; desktop, tablet and mobile      | `execution.spec.ts`                                 |

## Manual, with real credentials (owner)

1. Add Twilio **test or sandbox** credentials as a sandbox provider and set `PUBLIC_API_BASE_URL` to a public HTTPS tunnel.
2. Add your own phone under the sandbox destinations. Run a sandbox campaign with one consented lead whose number is yours.
3. Answer: the AI must disclose first. Say "mujhe call mat karo": the call ends, the lead becomes do-not-contact, and the attempt shows an opt-out with no retry.
4. Do not answer: no-answer, with a retry scheduled after the interval. Then try pause, emergency stop and clear.
