# Voice Engine API (Phase 8)

Architecture: [ADR-801](../architecture/decisions/ADR-801-voice-engine-architecture.md). Operator guide: [docs/voice/README.md](../voice/README.md).

## Media stream (provider-facing)

`WS /api/v1/voice/stream/{token}` is called by the telephony provider (Twilio Media Streams), never by browsers.

- **Credential:** the path token. It is issued with the session (`secrets.token_urlsafe(32)`), and only its SHA-256 is stored.
- **Single use:** the token is claimed once, through the `kvl_voice_claim_stream()` database function, before the socket is accepted. It works only while unexpired (5 minutes) and only for a session still in `created`. A wrong, used or expired token is refused at the handshake (HTTP 403 / close 1008), and the reply does not say which.
- **Binding:** the stream's `start` message must carry the session's provider call SID, the provider account SID and the `session_id` custom parameter. Anything else closes the stream with `binding_mismatch`.
- **Format:** 8 kHz mono µ-law only. Messages are capped at 64 KB and inbound frames at 1 s of audio. A second `start`, or any malformed message, ends the stream with `protocol_error`.
- **Liveness:** the stream must start within 10 s, and Twilio sends audio continuously; 15 s without any inbound message ends it with `idle_timeout`.
- **Outbound:** AI audio goes out in 100 ms `media` frames. `mark` confirms playback. `clear` (barge-in) drops queued and in-flight audio, so stale audio is never sent.
- **Engine:** a session with a runtime config runs the full pipeline (STT → turn detection → LLM → TTS, with barge-in and policy). If provider keys are missing when the stream arrives, the session fails with `engine_unavailable` and the socket closes (1011).
- **Persistence:** the session row stores state, start and end times, termination reason, a safe error summary, counters and latency summary (with bounded samples). `voice_session_events` stores reason codes only, with no audio and no phone numbers. `voice_turns` stores transcript text only if the session's policy enables it; long digit runs are masked.

Termination reasons:

- Normal end, recorded as `completed`: `stream_stopped`, `transport_disconnected`, `closed_by_engine`, `opt_out`, `silence`, `max_duration`.
- Recorded as `failed`: `failures`, `stt_failure`, `stt_unavailable`, `engine_unavailable`, `start_timeout`, `binding_mismatch`, `protocol_error`, `idle_timeout`.

## Tenant API

Base: `/api/v1/tenants/{tenant_id}/voice`. Same rules as the other tenant APIs: session, membership, the listed permission, CSRF and trusted origin for writes, and the standard error schema.

| Method & path                   | Permission                                         | Notes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| ------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `GET /engine`                   | `voice.sessions.view`                              | `{ready, reason, components: {stt, llm, tts}}`. Each component has `provider`, `model`, `configured` (key set), `verified` (a live check passed in the last 24 h, on this server process) and `reason` (e.g. `DEEPGRAM_API_KEY is not set on the server.`). Keys are never returned                                                                                                                                                                                                                                            |
| `POST /engine/check`            | `voice.config.manage`                              | `{voice_id}`. Free live checks: Deepgram stream open/close, Claude model lookup (no tokens), ElevenLabs stream open for the voice, closed before any text. Returns `{stt\|llm\|tts: {ok, code, message}}`. 20/h per user. 503 `engine_unavailable` without keys                                                                                                                                                                                                                                                                |
| `POST /test-calls`              | `voice.config.manage` + `telephony.calls.initiate` | AI test call. Body: `{provider_id, from_number_id, to \| lead_id, idempotency_key, voice_id, language: multi\|hi\|en, instructions ≤ 4000, disclosure_text, llm_model: claude-opus-5-5\|claude-haiku-5-5, max_duration_s 30–600, persist_transcripts}`. Goes through Phase 6 `initiate_call` (consent, DNC, caller number, environment, rate limits, idempotency) on channel `ai_voice`. The provider must report `media_streams` (re-test older providers). 10/h per user, 50/day per workspace. Returns `{call, session_id}` |
| `GET /sessions`                 | `voice.sessions.view`                              | `?state=active\|completed\|failed&page&page_size≤100`, newest first. Rows include state, providers/models, duration, termination reason, safe error and response-time p50                                                                                                                                                                                                                                                                                                                                                      |
| `GET /sessions/{id}`            | `voice.sessions.view`                              | Session, redacted event timeline (≤ 500), latency percentiles (raw samples are never returned), counters, `transcript_stored`, and `transcript` (redacted turns, **only with `voice.transcripts.view`**, otherwise `null`)                                                                                                                                                                                                                                                                                                     |
| `POST /sessions/{id}/terminate` | `voice.sessions.manage`                            | Hangs up the provider call; the stream then stops and the session records its end. `voice_session_ended` if it already ended. Audited                                                                                                                                                                                                                                                                                                                                                                                          |
| `GET /diagnostics?hours=1..720` | `voice.sessions.view`                              | Sessions by state and reason, error counters, and latency percentiles **pooled from stored samples** (never an average of averages). Percentiles are `null` below 5 samples                                                                                                                                                                                                                                                                                                                                                    |

## Audit events

`voice.test_call.requested`, `voice.session.terminated`, `voice.opt_out`. Call placement and blocks are audited by Phase 6. Details never include transcript text, numbers or keys.

## Operator CLI

`python -m app.cli voice-purge-transcripts --days 30` deletes stored transcript turns older than the window, across all tenants. Session metadata, events and latency are kept.
