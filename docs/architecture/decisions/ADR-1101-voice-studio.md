# ADR-1101: Voice Design Studio

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Phase:** 11 (`phase/KVL_AI_CALL_PHASE_11_VOICE_DESIGN_STUDIO.md`)

## Context

Phase 8 calls speak through ElevenLabs. Until now a call needed a raw voice id plus
hand-set knobs. Phase 11 adds a studio to browse voices, preview them, save validated
voice profiles with immutable versions, and pin them to agents (Phase 10) and calls.

## Decisions

1. **Provider registry in code, not the database.**
   - `app/services/voice_studio/registry.py` declares every provider and model with its documented capabilities: languages, streaming, runtime compatibility, setting bounds, output formats, pitch and pronunciation.
   - Code review is the approval step.
   - The database stores only workspace choices (`voice_studio_settings`).
   - Capabilities are taken from the ElevenLabs docs as checked on 2026-11-30.
   - "Verified" comes only from the Phase 8 live check.
2. **Only declared controls exist.**
   - ElevenLabs offers speed (0.7–1.2), stability, similarity and style. There is **no pitch** control and none is offered.
   - Pronunciation dictionaries exist at the provider, but the streaming runtime does not attach them, so the capability is declared absent.
   - Our own server-side **volume** (μ-law gain, −12…+6 dB) is a platform control, labelled as such.
3. **Catalog = provider premade voices only.**
   - The catalog uses `GET /v2/voices?voice_type=default`, filtered to `category == "premade"`, and is cached platform-wide with a TTL (`VOICE_CATALOG_CACHE_TTL_S`).
   - The platform key is shared, so cloned or generated voices on that account are never exposed. Voice cloning is out of scope.
   - Metadata is normalised from what the provider returns; nothing is invented.
   - Provider sample URLs stay server-side and are proxied after a host allow-list check.
4. **Preview is synchronous and never stored.**
   - Each preview is one `POST /v1/text-to-speech/{voice_id}` call.
   - Text is capped (`VOICE_PREVIEW_MAX_TEXT_LENGTH`). Previews have a per-workspace 24 h quota (`VOICE_PREVIEW_MAX_REQUESTS`) and per-user rate limits.
   - "Telephone" mode returns the exact live format (μ-law 8 kHz) with the profile's gain, wrapped as PCM WAV.
   - "Studio" mode returns MP3 and is labelled as not what callers hear.
   - Only a usage row is stored (`voice_preview_jobs`: no text, no audio).
   - Cancel means the browser aborts the request. There is no async job, so no cancel endpoint.
5. **Profiles mirror the Phase 10 agent lifecycle.**
   - Each profile has one draft with an optimistic revision.
   - Validation results are `blocked`, `warnings` or `info`. Publishing requires validation of the current revision and acknowledgement of any warnings.
   - Published versions are immutable (DB trigger) and carry a `capability_snapshot`.
   - Rollback re-publishes an old snapshot as a new version.
   - Disable stops new calls; archive hides the profile.
   - The spec's separate `voice_profile_drafts` table is folded into `voice_profiles`, as Phase 10 did.
6. **Binding pins a version.**
   - `AgentConfig.voice = {profile_id, version_id}`.
   - Agent validation checks that the profile exists and is usable, that the version belongs to it, runtime compatibility, language compatibility, and whether a newer version exists.
   - A published agent freezes its voice version, so a newer profile version never changes it.
7. **Runtime resolver, no fallback.**
   - `voice_studio.runtime.resolve()` checks, in order: profile and version → status → provider enabled → model allowed → format and transport → setting bounds.
   - The result supplies voice id, TTS model, settings and gain to the Phase 8 `RuntimeConfig`.
   - `voice_sessions.voice_profile_version_id` and `runtime_config` pin the result.
   - If anything fails, the call is **refused** with an actionable message. There is no silent fallback voice.
8. **Audit** uses the existing tenant audit log (`voice_profile.*` and `voice_studio.*` events) rather than a separate table.

## Consequences

- Adding a provider means a reviewed registry entry plus an adapter. The UI follows the registry automatically.
- A provider capability change (for example, ElevenLabs adding pitch) needs a registry update before it appears.
- Without `ELEVENLABS_API_KEY`:
  - The catalog is empty and says why.
  - Profiles can be drafted but are blocked until a catalog voice is chosen.
  - Previews return 503 with the reason.

## Rollback

Migration `0012` downgrades cleanly: it drops the tables, policies, trigger, permissions and the `voice_sessions` column. Existing calls keep working without profiles because voice id and knobs are still accepted.
