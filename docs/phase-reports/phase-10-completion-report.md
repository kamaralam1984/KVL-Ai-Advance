# Phase 10 Completion Report: AI Personality & Agent Builder

- **Date:** 2026-12-01
- **Spec:** `phase/KVL_AI_CALL_PHASE_10_AI_PERSONALITY_AGENT_BUILDER.md`
- **Architecture:** [ADR-1001](../architecture/decisions/ADR-1001-agent-builder.md)
- **Authorization:** the owner asked on 2026-11-30 for Phase 9 through 9.9 and then Phase 10, and on 2026-12-01 to start Phase 10.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 10.1–10.9 are implemented. Unit, integration (PostgreSQL + RLS), web and E2E tests cover them.
- [ ] **Live AI call with a published agent:** needs provider keys (Deepgram, Anthropic, ElevenLabs) and a public HTTPS tunnel, as in Phase 8.
- [ ] ADR-1001 owner approval.

## What was built

| Area          | Delivered                                                                                                                                                                                                                    |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Data model    | Migration 0011: `ai_agents` (draft + revision), `ai_agent_versions` (immutable, enforced by a DB trigger), RLS, `agents.view/manage/publish`; voice sessions record `agent_id` + `agent_version_id`                          |
| Configuration | Strict, size-capped pydantic schema: identity, instructions, personality (fixed reviewed mappings), language (en/hi/Hinglish), stages, goals and data fields, knowledge, tools (none yet), policy, handoff                   |
| Compiler      | Deterministic instructions below the platform rules; the platform rules (disclosure, opt-out, no human claims, no fake transfers) cannot be overridden                                                                       |
| Validation    | `passed` / `warnings` / `blocked`: required identity and disclosure (must mention AI), sensitive-data fields, human-claim and transfer-claim conflicts, knowledge scope, limits; honest "conflict detection is partial" note |
| Lifecycle     | Explicit save with optimistic revision (409 on conflict), validate, publish (warnings acknowledged), immutable versions, diff, rollback as a new version, disable/enable, duplicate, archive, delete (never-published only)  |
| Preview       | Assembled system prompt and real (read-only) knowledge evidence; one sample reply only when an Anthropic key is set; no calls, tools or CRM writes                                                                           |
| Runtime       | Resolver returns the published version; disabled or archived agents refuse new calls; AI test calls accept `agent_id` and pin the version; deterministic handoff (caller asks for a person → polite end + lead flagged)      |
| UI            | **AI Agents** list (status filter, create) and builder (9 tabs, save/validate/publish, validation panel, preview, versions with diff/rollback, lifecycle); agent picker in the AI test call dialog; CRM label for handoff    |

Docs: [guide](../agents/README.md) · [API](../api/agents-endpoints.md) · [test plan](../testing/agents-test-plan.md) · [permissions](../security/permissions.md#ai-agents-phase-10).

## Test results (2026-12-01, local)

| Suite                                                   | Result                                          |
| ------------------------------------------------------- | ----------------------------------------------- |
| API `pytest` (PostgreSQL, RLS as `kvl_app`, migrations) | **391 passed**, 0 failed                        |
| API lint / types (`ruff`, `mypy`)                       | Clean                                           |
| Web unit (`vitest`)                                     | **126 passed** (10 new for agents)              |
| Web `tsc --noEmit`, `eslint`                            | Clean                                           |
| E2E (Playwright, desktop/tablet/mobile, axe)            | **48 passed**, 16 skipped (by design), 0 failed |

## Issues found and fixed during the phase

- **Preview returned 500 when `.env` had `ANTHROPIC_API_KEY=` (empty).** The empty key was treated as set. It now counts as unset, and the preview says it is showing the configuration only. A regression test covers this.
- **Builder overflowed horizontally on phones.** The header toolbar could not wrap and the grid column took its content width. Both are fixed, and the E2E test now asserts there is no horizontal scroll at any viewport.
- **The assembled-prompt viewer was not keyboard scrollable (axe).** It is now focusable and labelled.
- **Phase 8 test fake lacked the new `on_handoff` hook.** The fake is updated.
- **Phase 5 dashboard test failed when run within 10 minutes after local midnight.** It inserted a "future" event. The test now stays in the past.

## Known limitations

- No tools yet. The builder says so and the catalogue returns none.
- Handoff ends the call and flags it. Live transfer comes with the call-center phase.
- Validation can find only the conflicts it knows about, so a human should still review instructions.
- Hindi/Hinglish call quality is unverified until live calls run with keys.

## Final recommendation

Approve ADR-1001. Add provider keys and a tunnel to run a live call with a published agent. Proceed to Phase 11 (Voice Studio). Its device-style controls have been started: the knob, the meters and the Voice Lab.
