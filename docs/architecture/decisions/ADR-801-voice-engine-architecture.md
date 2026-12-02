# ADR-801: Real-time voice engine architecture

- **Status:** Proposed (Phase 8.1), pending owner approval
- **Phase:** 8 (AI Real-Time Voice Engine)
- **Related:** [ADR-601](ADR-601-telephony-adapter-contract.md), [ADR-603](ADR-603-telephony-event-pipeline.md), [ADR-701](ADR-701-dialer-audio-channels.md), [ADR-005](ADR-005-realtime.md)

## Context

Phase 8 adds an AI that talks on live phone calls: it hears the caller (STT), decides what to say (LLM), and speaks (TTS), with turn-taking and barge-in. The spec (§4.3) requires the audio path to stay free of synchronous database and queue hops, every provider to sit behind an adapter (§15), policy that the model cannot override (§14), and latency figures that are measured, never claimed (§17).

On 2026-11-30 the owner asked for the best option for all languages and left the vendor choice to engineering.

## Decision

### Pipeline and process model

```text
Twilio call ──(Media Streams WebSocket, 8 kHz µ-law, bidirectional)──► API: /voice/stream/{token}
   ▲                                                                      │
   │ media (TTS audio) + clear (barge-in) + mark (playback confirmation)  ▼
   │                                                     ┌──── VoiceSession (one asyncio task group) ────┐
   │                                                     │ ingress → bounded queue → STT adapter (stream) │
   │                                                     │ STT events → TurnDetector → ResponseCoordinator │
   │                                                     │ Context+Policy → LLM adapter (stream, cancel)   │
   │                                                     │ text chunks → TTS adapter (stream, cancel)      │
   └──────────────────────────── egress ◄─ bounded queue ◄┘ metrics + events (in memory, flushed at end)   │
                                                         └────────────────────────────────────────────────┘
```

- **One asyncio session per call** inside the API process. The STT, LLM and TTS streams run concurrently, connected by bounded `asyncio.Queue`s for backpressure. Configuration, policy and permitted CRM context are loaded once before the stream opens. The database is written only at session start, on state milestones (in batches), and at the end.
- **Transport:** Twilio Media Streams (`<Connect><Stream>`), the bidirectional channel of the only Phase 6 adapter. The stream URL carries a single-use, short-lived signed token bound to tenant, call and session, so another party cannot join or hijack the stream. Providers without bidirectional audio declare `realtime_audio=False`, and the engine refuses to start on them.
- **Scaling:** a session is pinned to the process that accepted its WebSocket. Horizontal scale is more API replicas behind a WebSocket-capable load balancer. A Redis/queue layer is added only for cross-process monitoring fan-out, never in the audio path.

### Providers (adapters, swappable per tenant)

| Component | Default                                                        | Why                                                                                                                   | Alternatives (same contract)                                                   |
| --------- | -------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| STT       | Deepgram Nova-3, `language=multi`, streaming WebSocket         | Streaming partial/final results, Hindi–English code-switching, built-in endpointing/VAD, accepts 8 kHz µ-law directly | Sarvam (wider Indian-language coverage), Google                                |
| LLM       | Claude Opus 5.5 (`claude-opus-5-5`), streaming, effort `low`   | Most capable model. Low effort keeps time-to-first-token down; thinking cannot be disabled on this model              | Claude Haiku 5.5 (`claude-haiku-5-5`): fastest and cheapest, tenant-selectable |
| TTS       | ElevenLabs Flash v2.5, streaming WebSocket, `ulaw_8000` output | Low first-audio latency, multilingual catalogue voices, telephony-native output format                                | Sarvam Bulbul, Cartesia                                                        |

The default LLM is a starting point, not a performance claim. Subphase 8.5 measures time-to-first-token for both Claude models on the same test turns, and the owner chooses the default from those numbers.

**Languages:** each adapter lists the languages its vendor documents (`languages`) and, separately, the languages our own tests have verified (`tested_languages`). The UI and API advertise only `tested_languages` (spec §7, §11). Hindi, English and Hinglish are the first test targets.

### Contracts (`app/services/voice/adapters/base.py`)

- `SttAdapter.open(config) → SttSession` (`send_audio`, `events`, `flush`, `close`). Events are `speech_started`, `partial`, `final`, `speech_ended` and `error`, with sequence numbers and monotonic timestamps.
- `LlmAdapter.start(request) → LlmStream` (`deltas`, `cancel`). Deltas are `text`, `tool_call`, `done` (with `stop_reason` and usage) and `error`.
- `TtsAdapter.open(config) → TtsStream` (`send_text`, `audio`, `cancel`, `close`). Audio chunks carry strictly increasing sequence numbers.
- Every failure is normalised to `VoiceProviderError(component, code)`. Only `rate_limited`, `timeout` and `unavailable` are retryable, and only once (bounded). Capabilities stay `verified=False` until a live check passes.

### Session state machine (`state_machine.py`)

`created → initializing → ready → (speaking: disclosure) → listening ⇄ transcribing → processing → speaking → listening …`, with `interrupted` (barge-in), `recovering` (a provider failed, retrying or re-prompting), `ending`, and the terminal states `completed`/`failed`.

- Only the transitions listed in the table are allowed, and every live state can reach `ending`/`failed`.
- Duplicate or stale sequence numbers are ignored.
- History is bounded.
- `speaking` means audio was handed to the transport. Delivery counts only when Twilio confirms it with `mark` events.

### Policy (`policy.py`)

The policy is deterministic and server-side, and it never appears in the model's instructions as something the model can change. It covers:

- a mandatory AI disclosure spoken first;
- maximum call duration and reply length (replies are clamped at a sentence boundary);
- a tool allowlist with per-turn and per-session limits, so a model-requested tool runs only if the policy allows it;
- silence re-prompts, then a polite end;
- ending after repeated provider failures;
- opt-out detection on final transcripts (English, Hindi, romanised Hinglish). This ends the call and flags the lead for the Phase 5 do-not-contact flow. It cannot be disabled.

Tenants may tighten the platform caps, never loosen them. Consent, DNC and eligibility are checked by Phase 6 `initiate_call` before any AI call is placed.

### Telemetry (`metrics.py`)

Per-session monotonic measurements: STT partial/final latency, endpointing delay, LLM first-token and completion time, TTS first-audio time, egress time, end-to-end response time, interruption detection and cancellation time, plus frame, byte, drop and error counters.

- Samples are bounded per key.
- Each session writes one aggregate row at the end; there are no per-frame writes.
- p50/p90/p95 are reported only with at least 5 samples. Below that, the field is `null`.

### Data and privacy

- No raw audio is stored.
- Transcripts are not persisted unless the tenant's policy enables it (`persist_transcripts`, default off). Partial transcripts are never stored.
- Viewing transcripts needs a separate permission.
- Events and logs carry reason codes and counters, never transcript text or credentials.
- Provider API keys use the Phase 6 vault (ADR-602).
- Tenant audio and transcripts are not used for training.

### Out of scope here

Voice cloning or impersonation (not offered at all), agent/personality builder (Phase 10), voice design (Phase 11), test lab (Phase 12), campaigns and auto-dialing (Phases 13–14).

## Consequences

- An AI call needs a provider that supports Media Streams, plus valid Deepgram, Anthropic and ElevenLabs credentials. Without them the engine reports itself unavailable with the reason and never fakes a session.
- Local development cannot receive Twilio's WebSocket without a public HTTPS/WSS tunnel. Automated tests drive the full pipeline with in-process fake adapters and a fake Twilio stream.
- Latency targets are set only after 8.9 baseline measurements (spec §17).

## Subphase plan

| Subphase | Deliverable                                                                                         |
| -------- | --------------------------------------------------------------------------------------------------- |
| 8.1      | This ADR, state machine, adapter contracts, policy, metrics (+ unit tests)                          |
| 8.2      | Media Streams bridge, stream tokens, bounded audio buffers, session tables (migration), permissions |
| 8.3      | Deepgram streaming STT adapter                                                                      |
| 8.4      | Turn detector / endpointing, conversation state                                                     |
| 8.5      | Claude streaming LLM adapter, context builder, response chunker, tool policy                        |
| 8.6      | ElevenLabs streaming TTS adapter                                                                    |
| 8.7      | Barge-in and the full end-to-end loop                                                               |
| 8.8      | Diagnostics, session monitor UI, transcript permission, retention                                   |
| 8.9      | Load/concurrency, failure and security tests, latency baseline, sign-off                            |

## Implementation notes (8.2–8.9)

Decisions made while building, recorded so reviewers can approve or change them:

- **Provider protocols** were checked against the vendors' official docs on 2026-11-30 (Deepgram live `v1/listen`, ElevenLabs `stream-input`, Anthropic Python SDK 2.x). Items the docs leave open are handled defensively in code and noted in each adapter: ElevenLabs error frames and close codes; Deepgram close codes.
- **One TTS connection per AI reply.** Barge-in closes it, so audio from a cancelled reply can never leak into a later one. The connect time is inside the measured _Voice first audio_; pre-warming is a possible later optimisation if measurements show the need.
- **Barge-in clear is generation-checked.** `clear()` bumps a generation number that egress checks under the send lock. A frame already taken off the queue is dropped too, so no stale audio is sent. This race was found by a test.
- **What the caller heard** after an interruption is estimated from transport-confirmed playback bytes (`mark` echoes) and cut at a word boundary. It is an estimate because audio is not aligned to text.
- **Claude requests:** SDK 2.x, beta stream with `fallbacks: "default"` (server-side refusal fallback; a no-op on models without it). `max_retries=0` (a voice turn cannot wait for backoff). Cached, stable system prompt. Knowledge evidence goes in the user turn, fenced as untrusted data. A refusal is treated as a failed turn (apology), never as an answer.
- **Tools:** none are allowlisted in Phase 8. A model-requested tool call is counted as `tool_calls_denied` and never executed.
- **Opt-out** is a deterministic phrase floor (English, Hindi, romanised Hinglish) applied to final transcripts. It ends the call and sets the lead `do_not_contact`, which makes its computed eligibility _restricted_, so Phase 6 blocks further calls.
- **Latency storage:** each session keeps up to 200 raw samples per metric, so diagnostics compute true pooled percentiles rather than an average of averages. This is still bounded, with no per-frame rows.
- **Readiness vs verification:** _configured_ means a key is set; _verified_ means a free live check passed within 24 h on this API process. Neither is assumed.
- **AI calls** use the Phase 6 `initiate_call` with channel `ai_voice` (migration 0008). The voice session and its single-use stream token are created after the call row is stored and before the provider is contacted. The provider must report the `media_streams` capability.
- **Test tooling note:** the `anthropic` SDK installs `httpx2`, and Starlette's TestClient then prefers it. Two cookie-override tests were updated (`replace_session_cookie`) because httpx2 keeps a domain-less cookie as a second cookie. Production code is unaffected.
