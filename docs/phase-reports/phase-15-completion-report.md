# Phase 15 Completion Report: Human Call Center

- **Date:** 2026-12-01 (completed 2026-12-02)
- **Spec:** `phase/KVL_AI_CALL_PHASE_15_HUMAN_CALL_CENTER.md`
- **Architecture:** [ADR-1501](../architecture/decisions/ADR-1501-human-call-center.md)
- **Guides:** [call-center guide](../callcenter/README.md) · [API](../api/callcenter-endpoints.md)
- **Authorization:** the owner asked for Phase 15 on 2026-12-01. The Phase 14 sign-off named as the prerequisite is still pending (ADR-1401).

## Status

- [x] **Complete (automated scope), pending owner review.** Tested against an emulated Twilio with signed webhooks.
- [ ] **No real inbound call yet.** Needs a Twilio number, a public HTTPS `PUBLIC_API_BASE_URL`, an active provider.
- [x] **Completed 2026-12-02 (ADR-1501 amendment, migration `0019`):** conference rooms for every connected call — hold/resume, mute on any device, consult transfer (complete / 3-way / cancel), blind transfer to an agent via a new room, DTMF (phone keypad / softphone keypad), supervisor listen / whisper / barge (opt-in with caller disclosure, never covert), recording (workspace + per-queue policy, disclosure first, signed 5-minute playback links, separate download permission, audit, retention with provider deletion), outbound calls in a room (channel `conference`).
- [ ] Not built: transcription (optional in the spec; Phase 16), jurisdiction-specific recording rules.

## Delivered

| Area                 | Delivered                                                                                                                                                                                                                                                                                                                                                                           |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Data + permissions   | Migration `0018`: 11 tables with RLS, `inbound` call channel, `call_follow_ups.assigned_user_id`, `kvl_callcenter_active_tenants()`; 20 `callcenter.*` permissions (agent / manager / admin / owner)                                                                                                                                                                                |
| Presence             | Heartbeat lease (45 s, renewed every 15 s), versioned manual changes, locked during calls, supervisor override with reason (audited), history, stale → offline                                                                                                                                                                                                                      |
| Inbound + routing    | Signed inbound webhook (idempotent on provider retry), CRM caller match, business hours, pause, max size, max wait, overflow, closed/busy messages; strategies round robin / longest idle / skills / priority (with ageing) / direct; one offer at a time, expiry, decline; atomic accept → live call redirected to bridge phone or browser softphone; rollback on provider failure |
| Outbound             | Phase 7 dialer call with presence (blocked while on a call or holding an offer)                                                                                                                                                                                                                                                                                                     |
| Controls             | Hang up, blind transfer (agent / queue / number, max 3), softphone mute; capability matrix with reasons                                                                                                                                                                                                                                                                             |
| Wrap-up + follow-ups | Seeded disposition codes, required note / follow-up rules, Phase 7 outcome mapping, opt-out → do-not-contact, follow-ups with assignee (supervisor only for others)                                                                                                                                                                                                                 |
| Supervisor           | Floor counts, agents, waiting callers (real wait), active calls, today's outcomes, providers, alerts, queue pause/resume                                                                                                                                                                                                                                                            |
| AI assist            | Knowledge-base passages + queue script, labelled AI                                                                                                                                                                                                                                                                                                                                 |
| Realtime             | Cursor event feed with audiences; 2 s polling; stale indicator                                                                                                                                                                                                                                                                                                                      |
| Web                  | `/call-center`: My workspace, Supervisor, History, Follow-ups, Setup (settings knobs, teams, queues, outcomes); device-skin UI                                                                                                                                                                                                                                                      |

## Test results (2026-12-01, local)

| Suite                                                  | Result                                                                                                                                                     |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API `pytest`                                           | **443 passed**, 0 failed (12 Phase 15 tests, incl. conference controls, consult, monitoring, recording, unreachable agent, outbound room, legacy fallback) |
| API `ruff`, `ruff format --check`, `mypy app`          | Clean                                                                                                                                                      |
| Web `vitest`                                           | **187 passed** (3 new)                                                                                                                                     |
| Web `tsc`, `eslint`                                    | Clean                                                                                                                                                      |
| E2E full run (desktop/tablet/mobile + axe), 2026-12-02 | **78 passed**, 16 skipped (by design), **0 failed**                                                                                                        |

## Issues found and fixed

- Inline `useResource` fetchers caused a request storm (427 `dialer/config` calls) that exhausted the API DB pool → `useCcResource` with a stable fetcher.
- Contrast: page tabs and a ghost button on the dark shell; the empty state moved into a panel.
- Lambdas flagged by mypy in routing replaced with typed functions.
