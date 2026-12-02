# Voice Studio (Phase 11)

Open **Voice Studio** in the sidebar (`/voice-studio`). Architecture: [ADR-1101](../architecture/decisions/ADR-1101-voice-studio.md). API: [voice-studio-endpoints](../api/voice-studio-endpoints.md).

## Sections

| Tab               | What it does                                                                                                                                                                                                                               |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Overview          | Measured facts only: catalog size, profiles by status, previews used in the last 24 h, provider key and live-check state, recent changes.                                                                                                  |
| Voice catalog     | ElevenLabs **premade** voices. Search, filters (language, gender and accent, only where the provider labels them), favorites (per user), and the provider's own sample clip. "Create profile with this voice" starts a draft. |
| Voice profiles    | Saved profiles with status and live version.                                                                                                                                                                                               |
| Provider settings | Admins (`voice_studio.settings`): enable or disable the provider for the workspace, choose allowed models and the default model, refresh the catalog. The key is referenced by name (`ELEVENLABS_API_KEY`) and never shown.                 |

## Profile builder (`/voice-studio/profiles/<id>`)

- **Voice, model and language.**
  - The voice comes from the catalog. The model comes from those the workspace allows.
  - The call language is Hinglish (auto), Hindi or English, which is what the Phase 8 runtime supports.
- **Voice controls (device).** These knobs appear only when the selected model declares them:
  - Speed (0.7–1.2×), Stability, Similarity and Style.
  - **Volume** (−12…+6 dB) is applied by our server to call audio.
  - There is **no pitch knob**, because ElevenLabs has no pitch control. Browser-only pitch shifting stays in the Voice Lab (`/voice/lab`).
- **Audio format and compatibility.** Phone calls need μ-law 8 kHz, streaming. Other formats show "Not compatible with phone calls" and publishing is blocked.
- **Preview sandbox.**
  - Previews are user-triggered and never autoplay.
  - **Telephone** mode plays exactly what callers hear: 8 kHz, with your volume setting. **Studio** mode is MP3 and sounds better than a call.
  - You can Cancel while it generates, and Pause, Resume or Stop while it plays. The LED meter measures the audio actually playing.
  - Previews use the current unsaved knob values. They count against the workspace quota and are never stored.
- **Validate → Publish.**
  - A blocked validation cannot be published. Warnings must be acknowledged before publishing.
  - Each publish is an immutable version with a capability snapshot. Version history offers diff against the draft and roll back (which publishes the old snapshot as a new version).
- **Lifecycle.**
  - Disable: new calls with this voice are refused with a clear error. There is no fallback voice.
  - You can also duplicate, archive, or delete a profile that was never published.

## Using a profile

- **Agents:** AI Agents → builder → **Voice** tab.
  - Pick a published profile. The agent pins that exact version.
  - When a newer profile version is published, validation warns you and the tab offers "Use vN". The live agent keeps its version until you republish it.
- **AI test call** (`/voice` → AI test call): choose a **Voice profile**, which uses its current version. The device knobs are hidden because the profile supplies those settings. If the agent has its own pinned voice, that voice wins.
- Each call records `voice_profile_version_id` and the resolved settings in its `runtime_config`.

## Configuration (`.env`)

| Setting                          | Default | Meaning                                         |
| -------------------------------- | ------- | ----------------------------------------------- |
| `ELEVENLABS_API_KEY`             | (empty) | Server-side only. Empty: no catalog or previews. |
| `VOICE_PREVIEW_ENABLED`          | `true`  | Turns previews off entirely.                    |
| `VOICE_PREVIEW_MAX_TEXT_LENGTH`  | `300`   | Characters per preview.                         |
| `VOICE_PREVIEW_MAX_REQUESTS`     | `100`   | Successful previews per workspace per 24 h.     |
| `VOICE_CATALOG_CACHE_TTL_S`      | `3600`  | Catalog refresh interval.                       |
| `VOICE_PROVIDER_ALLOWED_MODELS`  | (all)   | Platform-wide model allow-list (comma list).    |

Two rules from the spec are always on, not toggles:

- Publishing always requires validation.
- Calls are always pinned to a version.

The spec's `VOICE_PREVIEW_RETENTION` maps to retention 0: audio is never stored.

## Limits and honesty notes

- Capabilities come from the ElevenLabs docs as checked on 2026-11-30. The provider is "Verified" only after the live check on the AI Call Machine page passes.
- Hindi and Hinglish voice quality on live calls is unverified until calls run with keys.
- Only premade voices are offered. Voice cloning, likeness imitation and custom voice uploads are not available.
