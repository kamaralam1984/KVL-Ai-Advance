# Testing Lab test plan (Phase 12)

| Area | Automated by |
| --- | --- |
| Safety confirmation, RBAC (agent role view-only, viewer none), disclosure first, number masking, request assembly (business instructions under platform rules), event order, opt-out floor ends the session, ended-session guard, evaluation passed, reviewer override (RBAC + audit), immutable snapshot after a new agent version, export marked simulation, no telephony or voice sessions created, delete restricted | `apps/api/tests/test_testing_lab.py::test_text_simulation_runs_the_runtime_contract` |
| Human-claim critical failure; handoff floor | `test_critical_failures_and_handoff` |
| Model errors reported (consecutive failures end the session); missing key gives `llm_unavailable`, never a fake reply | `test_model_failures_are_reported_not_faked` |
| Draft snapshot needs `agents.manage`, frozen at creation; configuration preview | `test_draft_snapshot_needs_manage_and_is_frozen` |
| Scenario RBAC, PII block, version conflict 409, immutable versions (trigger), scripted run to `script_complete`, expectation evaluation | `test_scenarios_versions_scripted_runs` |
| Suite: idempotent start, worker claim + per-case evaluation, CSV report, version comparison (regression detected), cancel | `test_suites_worker_compare_cancel` |
| Transient model error retried with a visible attempt count | `test_transient_model_errors_are_retried_visibly` |
| Tenant isolation, settings RBAC, export switch, retention purge | `test_isolation_retention_and_settings` |
| Voice push-to-talk: no key returns 503; Deepgram request (model, auth), transcript turn, confidence event; no voice bound returns a clear error; capabilities list unsupported features | `test_voice_push_to_talk` |
| Web: access gate, overview capabilities, safety-gated launch with the pinned version, console turn, unavailable model message, critical failures and override reason, voice disabled reason, run view | `apps/web/tests/testing-lab.test.tsx` |
| E2E (desktop/tablet/mobile + axe): publish agent → text session → opt-out → evaluate → events; scenario authoring and activation; suite run processed by the real worker | `apps/web/e2e/testing-lab.spec.ts` |

## Manual (needs keys)

1. With `ANTHROPIC_API_KEY` set for both `api` and `kb-worker`, run a text session. Real replies appear with first-token and total timings.
2. With `DEEPGRAM_API_KEY` set, start a voice session, hold **Record caller** and speak in Hinglish. The transcript turn and `stt.completed` (with confidence) appear.
3. With `ELEVENLABS_API_KEY` set and a voice profile bound to the agent, press "Play voice" on an agent turn. You hear 8 kHz telephone audio.
