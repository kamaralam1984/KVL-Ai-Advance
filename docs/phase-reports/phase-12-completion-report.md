# Phase 12 Completion Report: AI Call Testing Lab

- **Date:** 2026-12-01
- **Spec:** `phase/KVL_AI_CALL_PHASE_12_AI_CALL_TESTING_LAB.md`
- **Architecture:** [ADR-1201](../architecture/decisions/ADR-1201-testing-lab.md)
- **Authorization:** the owner asked for Phases 11–13 in one run on 2026-12-01.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 12.1–12.9 are implemented and tested.
- [ ] Real model replies, voice STT and voice TTS need `ANTHROPIC_API_KEY`, `DEEPGRAM_API_KEY` and `ELEVENLABS_API_KEY`. Without them the lab says what is unavailable and never invents replies.
- [ ] ADR-1201 owner approval.

## Subphases

| Subphase                 | Delivered                                                                                                                                                                                                                                |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 12.1 Architecture        | Migration `0013` (13 tables, RLS, immutable scenario versions, claim and purge functions); `testing.*` permissions; overview; navigation                                                                                                 |
| 12.2 Setup & snapshots   | Agent and immutable version, or a frozen draft snapshot (needs `agents.manage`); configuration preview; safety confirmation; immutable session snapshot (instructions, policy, knowledge scope, voice version, model, scenario version)  |
| 12.3 Scenarios           | Persona, objectives, synthetic fixture, scripted turns, expectations with a critical flag; PII-blocking validation; immutable versions; activate, duplicate, archive                                                                     |
| 12.4 Text simulation     | The same contract as Phase 8 calls: disclosure, opt-out and handoff floors, evidence, `build_request`, model and clamp; manual and scripted turns; stop, reset, delete; numbers masked before storage                                    |
| 12.5 Voice simulation    | Push-to-talk with Deepgram pre-recorded STT; agent turns played in telephone format with the pinned voice; live mic level meter. Streaming partials, endpointing and barge-in are declared not supported here (use a real AI test call)  |
| 12.6 Diagnostics         | Event inspector (timed); knowledge inspector (query, strategy, score, snippet, stale flag, latency); measured metrics only; denied tool calls logged                                                                                     |
| 12.7 Evaluation          | Rubric `kvl-det-1`, deterministic and heuristic, with evidence links. Critical failures (disclosure, human claim, opt-out) fail the session regardless of score. Reviewer override with a reason, audited. Annotations                   |
| 12.8 Suites & comparison | Suites processed by the worker (`SKIP LOCKED` claim, lease, idempotent runs, cancel, visible retries of transient errors); CSV and JSON reports marked SIMULATION; version comparison with comparability warnings and a sample-size note |
| 12.9 QA                  | Tests below; retention purge; export switch; docs: [guide](../testing-lab/README.md), [API](../api/testing-lab-endpoints.md), [test plan](../testing/testing-lab-test-plan.md)                                                           |

## Tests

- **API:** 9 new tests in `test_testing_lab.py`, plus a worker-loop test.
- **Web:** 7 new tests.
- **E2E:** `testing-lab.spec.ts` covers publishing an agent, a text session, opt-out, evaluation, scenario authoring and a suite run processed by the real worker container.
- Full totals are in the Phase 13 report.

## Issues found and fixed

- **The API suite hung on `test_kb_worker_command_runs_the_loop`.** The CLI now starts the combined worker, which the old test did not stub, so the loop never ended. The test now patches the new entry point, and a separate test covers the combined loop.
- **Evaluation marked a correct opt-out scenario as "needs review".** The model correctly never ran, but the rule treated that as a gap. The rule was removed: model failures are already reported by `reliability.model`.

## Known limitations

- No model-assisted scoring. This is stated in the UI and the ADR.
- Voice mode is turn-based, not streaming.
- The rubric heuristics (unknown-answer phrases, figures without evidence) ask for a human review rather than claiming correctness.
- The worker processes one case at a time.

## Final recommendation

Approve ADR-1201. Set keys for both `api` and `kb-worker` to get real replies.
