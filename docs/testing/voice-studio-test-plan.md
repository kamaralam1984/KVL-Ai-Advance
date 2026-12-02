# Voice Studio test plan (Phase 11)

| Area                                      | Automated by                                                                       |
| ----------------------------------------- | ---------------------------------------------------------------------------------- |
| No key: nothing faked; capability registry (no pitch or lexicon); preview 503; validation warnings | `apps/api/tests/test_voice_studio.py::test_without_a_key_nothing_is_faked` |
| Catalog: premade-only (clone dropped), untrusted sample host dropped, filters and facets from real metadata, per-user favourites, proxied sample, TTL cache (one provider call), RBAC, key never in responses | `test_catalog_is_premade_only_with_real_filters` |
| Preview: telephone WAV and studio MP3, settings and language sent, no-store, quota 429, text cap, bounds, RBAC, usage rows hold no text, no telephony calls created | `test_preview_formats_quota_and_no_side_effects` |
| Provider failure reported and not counted against the quota | `test_provider_failure_is_reported_not_hidden` |
| Lifecycle: revision 409, `pitch` rejected, validate/publish RBAC, acknowledge warnings, capability snapshot, phone-format block, rollback as a new version, diff, immutable trigger, cross-tenant 404, disable/enable/archive | `test_profile_lifecycle_versions_and_rollback` |
| Workspace provider settings: narrowing models, unknown model refused, high-latency warning, disabled provider blocks validation and preview | `test_workspace_provider_settings` |
| Agent binding: pinned profile version supplies voice, model, settings and gain (overrides knobs); session pin column; newer version does not change the agent; ad-hoc `voice_profile_id`; disabled profile refuses calls (no fallback) | `apps/api/tests/test_voice_studio_runtime.py` |
| Language mismatch blocks agent publish; foreign version id blocked | `test_language_mismatch_blocks_agent_publish` |
| Migration up/down/up, permissions catalogue drift | `tests/test_database.py`, `tests/test_authorization.py` |
| Web: access gate, overview, catalog filters and favourites, no-key state, knobs only for declared controls (no pitch), save with revision, format compatibility, preview start/stop, disabled reasons | `apps/web/tests/voice-studio.test.tsx` |
| E2E (desktop/tablet/mobile + axe, no horizontal scroll): no-key catalog, profile create, knobs, compatibility, validation blocks without a voice, agent Voice tab | `apps/web/e2e/voice-studio.spec.ts` |

## Manual checks (need `ELEVENLABS_API_KEY`)

1. Open the Voice catalog. Premade voices appear. Play a provider sample.
2. Create a profile from a voice. Set Speed to 1.10 and Volume to +3 dB. Play a **Telephone** preview, then a **Studio** preview, and compare them.
3. Validate and publish. Bind the profile in an agent's Voice tab and publish the agent. Place an AI test call. The session detail and `runtime_config` show the pinned profile version.
4. Disable the profile. A new test call with that agent is refused with "Voice profile … is disabled".
