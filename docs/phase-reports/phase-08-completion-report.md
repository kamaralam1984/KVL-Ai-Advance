# Phase 8 Completion Report: AI Real-Time Voice Engine

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_08_AI_REALTIME_VOICE_ENGINE.md`
- **Architecture:** [ADR-801](../architecture/decisions/ADR-801-voice-engine-architecture.md) (with implementation notes)
- **Authorization:** on 2026-11-30 the owner:
  - started Phase 8 and left the vendor choice to engineering ("jo best ho");
  - approved 8.1–8.2;
  - asked to complete through 8.9 before Phase 9.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 8.1–8.9 are implemented and verified by unit, integration (PostgreSQL + real WebSocket endpoint), load, security, web and E2E tests.
- [ ] **Live provider QA:** needs `DEEPGRAM_API_KEY`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY` and a public HTTPS tunnel. This covers real latency (p50/p90/p95 per model), the language quality checks (Hindi, English, Hinglish) and the Opus vs Haiku default decision. Steps are in the [test plan](../testing/voice-test-plan.md#manual-qa-needs-provider-keys-and-a-public-https-tunnel).
- [ ] **AI identity / disclosure review** (spec §27): the disclosure is mandatory and spoken first. Its wording and the legal requirements per jurisdiction need owner/legal review.
- [ ] Compliance review before production calling (inherited from Phases 6–7).
- [ ] ADR-801 owner approval.

## Providers (owner delegated the choice)

| Component | Default                                        | Selectable / swappable                        |
| --------- | ---------------------------------------------- | --------------------------------------------- |
| STT       | Deepgram Nova-3, `language=multi` (streaming)  | Any adapter on the STT contract (e.g. Sarvam) |
| LLM       | Claude Opus 5.5, effort `low` (streaming)      | Claude Haiku 5.5 per call                     |
| TTS       | ElevenLabs Flash v2.5, `ulaw_8000` (streaming) | Any adapter on the TTS contract               |
| Transport | Twilio Media Streams (bidirectional)           | Providers declaring `media_streams`           |

## What was built

| Subphase                 | Delivered (code under `apps/api/app/services/voice/`)                                                                                                                                                                                                                                                                                                                                                                     |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 8.1 Architecture & state | ADR-801; `state_machine.py` (explicit transitions, stale/duplicate-safe, bounded); `adapters/base.py` (STT/LLM/TTS contracts, normalised errors); `policy.py` (disclosure, caps, tool allowlist, clamping, termination, opt-out in en/hi/Hinglish); `metrics.py`                                                                                                                                                          |
| 8.2 Transport            | `audio/twilio_media.py` (validated protocol + TwiML); `audio/buffer.py` (bounded, drop-oldest); `audio/bridge.py` (start binding, decoupled ingress, 100 ms egress, mark-confirmed playback, generation-checked `clear`); `sessions.py` (single-use hashed stream token, `SECURITY DEFINER` claim); `WS /api/v1/voice/stream/{token}`; migration 0007 (sessions, events, turns, RLS, permissions)                         |
| 8.3 STT                  | `adapters/deepgram.py`: streaming, partial/final, VAD/UtteranceEnd, keep-alive, finalize, close-stream; failures normalised; key only in the header                                                                                                                                                                                                                                                                       |
| 8.4 Turns                | `turn_detector.py`: provider end-of-speech, unfinished-phrase grace (en/hi/Hinglish), missed-endpoint fallback, barge-in only on real words, silence. `conversation.py`: budgeted history; interrupted AI turns keep only what was heard                                                                                                                                                                                  |
| 8.5 LLM                  | `adapters/claude.py`: official SDK 2.x, beta stream, server-side refusal fallback, no retries, cached system prompt. `context.py`: layered prompt, fenced untrusted evidence and call context. `response_coordinator.py`: speakable chunking, reply cap, cancel                                                                                                                                                           |
| 8.6 TTS                  | `adapters/elevenlabs.py`: stream-input, one connection per reply, flush per chunk, payload validation, cancel by close                                                                                                                                                                                                                                                                                                    |
| 8.7 Loop                 | `pipeline.py`: disclosure first, turn → LLM → TTS → transport, barge-in (cancel LLM + TTS + clear audio), opt-out → lead do-not-contact, silence / max duration / failure endings, measured latency. `runtime.py`: adapter assembly from keys. Channel `ai_voice` through Phase 6 `initiate_call` (migration 0008). `POST /voice/test-calls`                                                                              |
| 8.8 Observability        | `GET /voice/engine`, `POST /voice/engine/check` (free live checks), `GET /voice/sessions[/{id}]`, `POST /voice/sessions/{id}/terminate`, `GET /voice/diagnostics` (pooled percentiles). Transcript access gated by `voice.transcripts.view`. `voice-purge-transcripts` CLI. Web: **AI Call Machine** page (engine, latency & health, sessions, AI test call) and session detail (timeline, latency, transcript, end call) |
| 8.9 QA                   | Load/concurrency, failure, security and E2E tests; docs                                                                                                                                                                                                                                                                                                                                                                   |

Docs: [operator guide](../voice/README.md) · [API](../api/voice-endpoints.md) · [test plan](../testing/voice-test-plan.md) · [permissions](../security/permissions.md#ai-voice-engine-phase-8).

## Acceptance criteria (spec §27)

| Criterion                                | Evidence                                                                                                                                                                                                                              |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Architecture implemented                 | ADR-801; modules above                                                                                                                                                                                                                |
| State machine implemented and tested     | `test_voice_core.py`                                                                                                                                                                                                                  |
| Telephony audio transport integrated     | Bridge + endpoint; `test_voice_transport.py`, `test_voice_stream.py`, `test_ai_test_call_end_to_end_with_opt_out`                                                                                                                     |
| Audio ingress and egress verified        | Full-stream, out-of-order, slow-consumer and clear tests                                                                                                                                                                              |
| Streaming STT adapter                    | `test_voice_deepgram.py`                                                                                                                                                                                                              |
| Partial/final transcripts handled        | Deepgram event tests; turn detector tests                                                                                                                                                                                             |
| Language claims verified by tests        | **Partial.** Code paths are tested with Hindi, Devanagari and Hinglish text (opt-out, chunking, clamping, turn detection). Recognition and voice quality per language need live recordings: `tested_languages` stays empty until then |
| Turn detection and endpointing tested    | `test_voice_turns.py`                                                                                                                                                                                                                 |
| Streaming LLM adapter                    | `test_voice_llm.py` (real SDK over mock transport)                                                                                                                                                                                    |
| Context tenant-scoped, permission-aware  | Context built per session from its own config and permitted fields; evidence and call context fenced                                                                                                                                  |
| Tools allowlisted, policy-gated          | `test_tool_calls_are_allowlisted_and_limited`, `test_caller_injection_cannot_change_rules_or_run_tools`                                                                                                                               |
| Streaming TTS adapter                    | `test_voice_tts.py`                                                                                                                                                                                                                   |
| Audio chunk ordering                     | Bridge, TTS and chunker ordering tests                                                                                                                                                                                                |
| Barge-in / cancellation                  | `test_barge_in_cancels_everything_and_keeps_only_what_was_heard`, rapid-interruption test                                                                                                                                             |
| No stale output after interruption       | `test_clear_drops_queued_and_in_flight_output_for_barge_in`                                                                                                                                                                           |
| Session limits and policy enforcement    | Silence, max-duration, failures and opt-out pipeline tests                                                                                                                                                                            |
| Provider failure handling tested         | STT/LLM/TTS failure tests (unit and pipeline)                                                                                                                                                                                         |
| Resource cleanup verified                | No leaked tasks in the load test; cleanup on every bridge exit path                                                                                                                                                                   |
| Latency collected from real tests        | Engine-overhead baseline below. **Real provider latency pending live QA**                                                                                                                                                             |
| p50/p90/p95 documented where data exists | Engine overhead below; diagnostics compute pooled percentiles (null below 5 samples)                                                                                                                                                  |
| Monitoring for authorised users          | AI Call Machine page; monitor API tests; web tests; E2E                                                                                                                                                                               |
| Transcript access permission-gated       | Manager gets `transcript: null`; web test                                                                                                                                                                                             |
| Raw audio not stored by default          | No audio persistence exists at all                                                                                                                                                                                                    |
| Tenant isolation tests                   | `test_voice_tables_are_tenant_isolated` (RLS as `kvl_app`), cross-tenant 404                                                                                                                                                          |
| Security and privacy tests               | `test_voice_security.py`, token/binding tests, redaction, retention                                                                                                                                                                   |
| Load/concurrency documented              | Below                                                                                                                                                                                                                                 |
| No voice cloning / impersonation         | Catalogue voice IDs only; no cloning code or endpoint                                                                                                                                                                                 |
| AI identity / disclosure reviewed        | Mandatory, uninterruptible disclosure implemented. **Wording and legal review pending (owner)**                                                                                                                                       |
| No fake performance or provider status   | `configured` vs `verified` (live check only); percentiles only from samples; E2E asserts "Not configured" without keys                                                                                                                |
| QA report and sign-off                   | This document. **Sign-off pending**                                                                                                                                                                                                   |

## Measured results

**Engine overhead** (fake providers with known delays subtracted: one LLM delta 40 ms + one TTS chunk 20 ms; real bridge, pipeline, turn detector and chunker; one event loop; local machine, 2026-11-30):

| Concurrent sessions | Wall time | Overhead p50 | p95     | Max     |
| ------------------- | --------- | ------------ | ------- | ------- |
| 25                  | 0.23 s    | 3.7 ms       | 4.0 ms  | 4.1 ms  |
| 100                 | 0.30 s    | 10.2 ms      | 11.7 ms | 11.8 ms |

These are the engine's own costs, **not** end-to-end call latency. Real response time is dominated by STT endpointing, LLM first token and TTS first audio. It will be measured on live calls and shown in _Latency & health_. Targets are to be set after that baseline (spec §17).

## Test results (2026-11-30, local)

| Suite                                                                                | Result                                                      |
| ------------------------------------------------------------------------------------ | ----------------------------------------------------------- |
| API `pytest` (PostgreSQL, RLS as `kvl_app`; includes migration up/down/up and drift) | **343 passed**                                              |
| of which voice engine (12 files)                                                     | 125 passed                                                  |
| API lint / types (`ruff`, `mypy`)                                                    | Clean                                                       |
| Web unit (`vitest`)                                                                  | 111 passed                                                  |
| Web `tsc --noEmit`, `eslint`                                                         | Clean                                                       |
| E2E (Playwright, desktop/tablet/mobile, axe)                                         | **42 passed**, 16 skipped (by design per project), 0 failed |

## Issues found and fixed during the phase

- **E2E (Phase 7 dialer):** the favourites step matched a number by its last 4 digits. Favourites saved by earlier viewport runs of the same user matched as well (strict-mode violation). The step now matches the whole number. The first run had 41 passed and 1 failed; after the fix, 42 passed (on the pgvector Postgres image).

- **Barge-in race:** a frame already taken off the queue could still be sent after `clear()`. Fixed with a generation check under the send lock, and covered by a test.
- **STT stream end:** an unexpected Deepgram close left the event stream open forever. It now always ends with an error event.
- **Turn detection:** "hai" and "is" were treated as unfinished-phrase words. That would have delayed every complete Hindi sentence ending in "hai". Removed, and covered by tests.
- **Reply cap:** a dangling fragment could be spoken after a complete sentence when the cap was reached. Now the reply stops cleanly.
- **Endings:** two simultaneous endings could have spoken two goodbyes. `_end` now wins once.
- **Devanagari normalisation:** `\w` drops vowel signs, which broke Hindi opt-out matching. Normalisation now goes by Unicode category.
- **Test harness:** the `anthropic` SDK brings `httpx2`, which changed TestClient cookie behaviour. Two session-fixation tests were silently sending both cookies. A `replace_session_cookie` helper fixes this, and the tests again prove the old session is rejected (401).

## Known limitations

- Live latency, per-language quality and the default model choice need provider keys (pending owner).
- Verified status is per API process (in memory) and lasts 24 h. A restart shows _Key set · not verified_ until re-checked.
- Sessions are pinned to the API process that accepted the WebSocket. Scale-out needs a WebSocket-capable load balancer (ADR-801).
- The opt-out matcher is a deterministic phrase floor. It errs on ending the call, and it covers English, Hindi and romanised Hinglish phrases only.
- An opt-out on a call with no CRM lead is audited, but no number-level suppression exists yet; Phase 6 suppression is lead-based.
- Knowledge retrieval is wired as a hook (`retrieve`) and returns nothing until Phase 9. With no evidence, the model is told not to invent answers.
- Five Phase 6 docs fail Prettier (`docs/api/telephony-endpoints.md`, `ADR-601`, `docs/development/testing.md`, `docs/telephony/README.md`, `docs/testing/telephony-test-plan.md`). They pre-date this phase and were not changed.

## Final recommendation

Proceed to Phase 9 (owner's instruction). Run the live QA above when keys and a tunnel are available, and approve ADR-801 and the disclosure wording.
