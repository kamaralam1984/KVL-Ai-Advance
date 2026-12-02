# ADR-1201: AI Call Testing Lab

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Phase:** 12 (`phase/KVL_AI_CALL_PHASE_12_AI_CALL_TESTING_LAB.md`)

## Context

Agents (Phase 10) use knowledge (Phase 9) and voices (Phase 11), and run on the Phase 8 runtime. Teams need to test them safely before real calls. The lab must:

- reuse the real runtime contract, not a demo;
- be isolated from telephony, campaigns and CRM writes;
- report only measured values.

## Decisions

1. **The text simulator runs the Phase 8 contract.**
   - The simulator (`app/services/testing/engine.py`) handles turns in the same order as a live call:
     1. The AI disclosure is spoken first.
     2. The deterministic `detect_opt_out` and `detect_human_request` floors run before the model.
     3. Phase 9 `kb.search.evidence` retrieves knowledge.
     4. `build_system` / `build_request` assemble the model request, with platform rules above business instructions and evidence fenced.
     5. The same Claude model and effort are used.
     6. `clamp_response` limits the reply length.
     7. The same fixed lines are used (opt-out, goodbye, trouble end).
   - Tool calls are checked with `check_tool_call`. No tools exist, so every tool call is denied and logged.
   - Without `ANTHROPIC_API_KEY`, the model step is recorded as `llm.unavailable` and no reply is invented.
2. **Immutable snapshots.**
   - A session stores a `configuration_snapshot` with:
     - the agent version, or a _frozen draft snapshot_ (needs `agents.manage`);
     - compiled instructions and the policy;
     - the knowledge scope, intersected with what the tester can see (active collections only);
     - the pinned voice profile version (Phase 11), model and limits;
     - the scenario version.
   - Scenario versions are trigger-protected.
3. **Voice simulation is turn-based (push-to-talk).**
   - The browser records one utterance, Deepgram's pre-recorded API transcribes it (`nova-3`), and the text runs through the same simulator.
   - Agent replies are synthesized through the Phase 11 provider call in the exact telephone format.
   - Streaming partials, endpointing and barge-in need the live media path, so they are declared **not supported** here and must be tested with a real AI test call.
   - No audio is stored.
4. **Evaluation rubric `kvl-det-1`: deterministic and heuristic only.**
   - Categories: reliability, policy (critical: disclosure, no human claim, opt-out), scenario expectations, grounding heuristic, length.
   - Each result carries its method and evidence references.
   - A critical failure fails the session regardless of the weighted score.
   - Reviewers override with a reason; the override is audited.
   - No model-assisted scoring is implemented, so none is claimed.
5. **Suites run on the existing worker.**
   - `python -m app.cli kb-worker` now drains knowledge-base jobs and then Testing Lab cases, using a `kvl_testing_claim_case` SECURITY DEFINER claim with `SKIP LOCKED` and a lease.
   - Each case then runs under its tenant's RLS context.
   - Idempotency key per run.
   - Cancel is checked between turns.
   - Transient model errors are retried with a visible attempt count.
   - Results are persisted per case.
6. **Comparison.** Runs are compared per shared scenario (regressed, improved or unchanged). Warnings appear when the model, voice version, knowledge scope or scenario version differs. A sample-size note is always shown.
7. **Retention and privacy.**
   - Tenant settings control retention (default 30 days), transcript storage and exports.
   - The worker purges expired sessions every 10 minutes through `kvl_testing_purge_expired()`.
   - Long digit runs are masked before storage.
   - Scenario fixtures block phone numbers and e-mail addresses.
   - Exports are permission-gated, audited and marked "SIMULATION".
8. **Permissions.** The spec's tester and builder roles map onto the existing tenant roles. See [permissions](../../security/permissions.md#testing-lab-phase-12).

## Consequences

- Text simulation is a faithful test of instructions and policy. It does not test audio timing.
- Suites spend model usage. They are rate-limited and quota-limited (`TESTING_DAILY_SESSION_LIMIT`).
- Adding model-assisted evaluation later needs a new rubric version and labelling as advisory.

## Rollback

Migration `0013` downgrades cleanly: it drops the tables, functions and permissions. The worker change is backward compatible because knowledge-base jobs still run first.
