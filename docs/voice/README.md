# AI Voice Engine: Operator Guide (Phase 8)

The engine lets an AI hold a live phone conversation. It **hears** the caller (Deepgram streaming STT), **decides** what to say (Claude), and **speaks** (ElevenLabs streaming TTS), over Twilio Media Streams. Design: [ADR-801](../architecture/decisions/ADR-801-voice-engine-architecture.md). API: [voice-endpoints](../api/voice-endpoints.md).

## Enable AI calls

1. **Provider keys.** Put them in the repo-root `.env` (server-side only; never in the web app):

   ```bash
   DEEPGRAM_API_KEY=...
   ANTHROPIC_API_KEY=...
   ELEVENLABS_API_KEY=...
   ```

   Then run `docker compose up -d --wait`. **AI Call Machine → Engine** shows each component as _Key set · not verified_ until a live check passes, or _Not configured_ with the missing variable.

2. **Public HTTPS/WSS.** Twilio must reach the API, both for status webhooks and for the media-stream WebSocket. Set `PUBLIC_API_BASE_URL` to a tunnel (e.g. `https://xyz.ngrok-free.app`). The stream URL is derived from it (`wss://…/api/v1/voice/stream/{token}`).
3. **Re-test the telephony provider** (Telecom → provider → Test). This records the `media_streams` capability. Providers tested before Phase 8 are refused for AI calls until re-tested.
4. **Live check.** AI Call Machine → Engine → enter an ElevenLabs voice ID → _Run live check_. It is free: nothing is spoken or generated. Verified status lasts 24 hours per API process.
5. **Test call.** AI Call Machine → _AI test call_. It needs the owner/admin role and calls through every Phase 6 policy check. The lead must have consent and no do-not-contact flag, and the caller number must be active.

## What happens on a call

- The AI speaks the **disclosure** first (required, cannot be interrupted).
- Caller speech is transcribed. The turn ends on the provider's end-of-speech; if the last words sound unfinished ("and", "lekin", "matlab", …), the engine waits a little longer.
- The reply streams from Claude in short spoken sentences, then to ElevenLabs, then to the caller. Replies are capped by the policy.
- **Barge-in:** if the caller says real words while the AI talks, the AI stops at once (model, voice and queued audio are all cancelled). Its memory keeps only what the caller actually heard. Noise alone does not interrupt.
- **Opt-out** ("don't call me", "call mat karo", "मेरा नंबर हटा दो", …) ends the call politely and marks the lead **do-not-contact**. This cannot be disabled.
- **Silence:** the AI re-prompts, then says goodbye. **Max duration:** goodbye. **Provider trouble:** the AI apologises and retries on the next turn, then ends politely after repeated failures.

## Privacy

- Raw audio is never stored.
- Transcripts are stored only if the call's policy enables it (off by default). Long digit runs (phone, card, OTP-like) are masked before storage. Reading transcripts needs `voice.transcripts.view` (owner, admin).
- Retention: `docker compose exec api python -m app.cli voice-purge-transcripts --days 30` (schedule it, e.g. daily).
- Logs and events hold reason codes and counters only, never transcript text or keys.

## Models and latency

- Default LLM: **Claude Opus 5.5** at effort `low`. **Claude Haiku 5.5** is selectable per test call and is faster. Compare their measured _Model first token_ and _Response_ rows in **Latency & health** after a few real calls.
- All latency figures are measured. Percentiles appear only after 5 samples.
- With fake providers, the engine's own overhead is about 4 ms p50 at 25 concurrent sessions and about 10 ms at 100 ([Phase 8 report](../phase-reports/phase-08-completion-report.md)). Real response time is dominated by STT endpointing, LLM first token and TTS first audio, and is measured on live calls.

## Languages

Deepgram (`nova-3`, `language=multi`) and ElevenLabs (`eleven_flash_v2_5`) document Hindi, English and many other languages. The engine advertises a language as **tested** only after our own recordings pass. The Phase 8 report lists what is pending.

## Troubleshooting

| Symptom                                           | Check                                                                                        |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| _AI test call_ disabled                           | The tooltip gives the reason: missing keys, missing permission, or no active provider/number |
| `capability_unsupported`                          | Re-test the telephony provider (step 3)                                                      |
| Session ends `engine_unavailable`                 | Keys were removed after the call was placed                                                  |
| Session ends `start_timeout` / `binding_mismatch` | Twilio could not open the stream with the right call (tunnel URL, or a stale/used link)      |
| Session ends `stt_unavailable` / `failures`       | Run the live check; the failing component shows its error code                               |
