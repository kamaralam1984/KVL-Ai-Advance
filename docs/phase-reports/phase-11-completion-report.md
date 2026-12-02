# Phase 11 Completion Report: Voice Design Studio

- **Date:** 2026-12-01
- **Spec:** `phase/KVL_AI_CALL_PHASE_11_VOICE_DESIGN_STUDIO.md`
- **Architecture:** [ADR-1101](../architecture/decisions/ADR-1101-voice-studio.md)
- **Authorization:** on 2026-12-01 the owner asked to start Phase 11 and continue to Phases 12 and 13 "bina ruke" (without stopping). Per-phase sign-off is therefore still pending.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 11.1–11.9 are implemented and tested.
- [ ] Live provider check, real catalog and real previews: needs `ELEVENLABS_API_KEY`. The UI says so; nothing is faked.
- [ ] ADR-1101 owner approval.

## Subphases

| Subphase                               | Delivered                                                                                                                                                                                                                                                                                                                                                                          |
| -------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 11.1 Architecture & registry           | Code-owned capability registry (ElevenLabs Flash v2.5, Turbo v2.5, Multilingual v2; documented bounds; **no pitch**; pronunciation declared absent). Migration `0012`: profiles, immutable versions (trigger), workspace provider settings, favourites, preview usage, premade catalog cache. Permissions `voice_studio.*`                                                         |
| 11.2 Catalog                           | Premade voices only (cloned or generated voices never exposed); TTL cache; search; filters from real metadata (language, gender, accent); per-user favourites; provider samples proxied through an allow-listed host                                                                                                                                                               |
| 11.3 Preview & player                  | User-triggered; text cap; per-workspace 24 h quota; per-user rate limit; **telephone** mode (exact μ-law 8 kHz with gain, as WAV) and **studio** mode (MP3); cancel, pause, stop; live playback LED meter; audio never stored; usage rows hold no text                                                                                                                             |
| 11.4 Profile builder                   | Draft with optimistic revision; voice, model and language; lifecycle (validate, publish, disable, enable, archive, duplicate, delete-before-publish)                                                                                                                                                                                                                               |
| 11.5 Controls                          | Capability-driven knobs: speed, stability, similarity, style, plus server volume. No pitch knob; this is explained in the UI                                                                                                                                                                                                                                                       |
| 11.6 Format & compatibility            | Output format and transport checks; non-telephony formats are blocked from publishing                                                                                                                                                                                                                                                                                              |
| 11.7 Agent binding & runtime           | Agent config `voice: {profile_id, version_id}`. Agent validation checks existence, status, runtime compatibility, language and newer versions. The runtime resolver feeds voice, TTS model, settings and gain into Phase 8. `voice_sessions.voice_profile_version_id` pins the version. Disabled profiles refuse calls (**no fallback voice**). The AI test call can use a profile |
| 11.8 Validation, versions & publishing | Blocked, warnings and info; publish needs acknowledgement; immutable versions with capability snapshot; diff; rollback as a new version; audit events                                                                                                                                                                                                                              |
| 11.9 QA                                | Tests below; docs: [guide](../voice-studio/README.md), [API](../api/voice-studio-endpoints.md), [test plan](../testing/voice-studio-test-plan.md), [permissions](../security/permissions.md#voice-studio-phase-11)                                                                                                                                                                 |

## Tests (2026-12-01, local)

- **API:** 8 new tests in `test_voice_studio.py` and `test_voice_studio_runtime.py`. Full suite: see the Phase 13 report (417 passed, 0 failed).
- **Web:** 8 new tests in `voice-studio.test.tsx`.
- **E2E:** `voice-studio.spec.ts` on desktop, tablet and mobile with axe. All E2E results are in the Phase 13 report.

## Issues found and fixed

- **Preview audio would not play.** CSP had no `media-src`, so `blob:` audio was blocked. `media-src 'self' blob:` is now set on every route, because client-side navigation keeps the first document's policy.
- **Multilingual v2 rejected `language_code`.** The streaming adapter sent `language_code` to every model; it now sends it only to the v2.5 models.

## Known limitations

- No pronunciation lexicon: the runtime cannot attach one yet.
- Capabilities come from the documentation, not a live check, until a key is set.
- Hindi and Hinglish voice quality is unverified on live calls.

## Final recommendation

Approve ADR-1101. Add `ELEVENLABS_API_KEY` to try the catalog and previews. Phase 12 has been built at the owner's request.
