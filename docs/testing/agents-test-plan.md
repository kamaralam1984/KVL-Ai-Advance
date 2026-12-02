# AI agent builder: test plan (Phase 10)

| Area                  | Automated coverage                                                                                                                                 |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Schema & compile      | `test_agents.py`: defaults, strict schema, compiled sections, personality mapping, disclosure/AI-word rule, sensitive-field and human-claim blocks |
| Draft concurrency     | Stale revision → 409; UI keeps edits (`tests/agents.test.tsx`)                                                                                     |
| Validation & publish  | Blocked refuses; warnings need acknowledgement; unvalidated/changed draft refuses; versions immutable (DB trigger)                                 |
| Rollback & diff       | Rollback creates a new version; diff vs draft                                                                                                      |
| Runtime               | `test_agents_runtime.py`: resolver, disabled/archived refuse calls, version pinned on the session, handoff ends + flags, knowledge scope           |
| Preview               | No side effects (no calls/sessions/turns); empty or missing key → configuration only; with a key → one clamped reply                               |
| Permissions & tenancy | Viewer read-only; manager cannot publish; other tenant sees 404                                                                                    |
| Web                   | 10 vitest cases: list, create, save/conflict, validation, publish acknowledgement, read-only, preview honesty, versions/diff, tools empty state    |
| E2E                   | `e2e/agents.spec.ts` on desktop/tablet/mobile: create → blocked → fix → publish → preview → diff, axe clean, no horizontal scroll                  |

**Manual (needs keys + tunnel):** place an AI test call with a published agent; confirm the disclosure, language, a knowledge answer, and a "talk to a human" request. The request should end the call and flag the lead.
