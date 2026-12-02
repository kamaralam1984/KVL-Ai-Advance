# KVL AI CALL — Phase 11: Voice Design Studio

**Roadmap:** Phase 11 of 20  
**Prerequisites:** Phase 08 AI Real-Time Voice Engine and Phase 10 AI Personality & Agent Builder signed off.  
**Goal:** Provide a secure, capability-driven voice studio for browsing, previewing, configuring, validating, versioning, publishing and binding TTS voice profiles to AI Agents.

## 1. Objective & Scope
Build a dedicated Voice Design Studio. Users browse verified provider voices, filter by provider/language/locale/capabilities, audition sample audio, configure supported voice settings, create profiles, preview configurations, validate runtime compatibility, publish versions, and bind approved profiles to agents.

This is voice configuration—not unauthorized voice cloning or impersonation. Voice cloning, likeness imitation without authorization and deceptive impersonation are out of scope. Phase 12 is the formal Testing Lab; Phase 10 owns agent instructions/personality; Phases 13+ own campaigns/operations.

## 2. UI/UX Principles
- Premium, practical SaaS operations-console design; avoid generic AI visuals.
- Catalog, filters, voice cards, preview controls, configuration panel, saved profiles and version history.
- Responsive and accessible: keyboard navigation, labels, contrast, focus, loading, empty and error states.
- Preview is always user-triggered; no autoplay.
- Real capability/status data only; never invent samples, ratings, provider availability or metrics.
- Clearly distinguish preview from actual telephone runtime behavior.

## 3. Studio Workspace
Navigation:
- Voice Catalog
- Voice Profiles
- Preview Sandbox (limited preview—not Phase 12)
- Provider/Capability Settings (admin only)
- Profile Version History

Overview shows only measured/verified data: available catalog entries, saved profiles, provider status, recent changes, preview usage if measured and validation warnings.

## 4. Provider Registry & Capability System
Build provider-independent TTS adapter registry. Each provider/model must declare verified:
- Provider/model/version.
- Voice IDs and metadata.
- Supported languages/locales and accent descriptors (only if grounded).
- Supported preview capability.
- Streaming/non-streaming.
- Audio formats, sample rates and encoding.
- Rate/speed, pitch and style/emotion controls (only if supported).
- Runtime compatibility.
- Limits, quotas and error/availability state.

UI controls must be capability-driven. Hide or disable unsupported controls; do not assume parity between providers. Refresh capability metadata and handle provider failures safely.

Authorized admins may configure providers, default/allowed models, secret references, capability status and approved connectivity tests. Provider secrets must stay server-side and never appear in frontend responses, profile JSON or logs.

## 5. Voice Catalog
Catalog entries display verified voice name, provider/model, internal/provider voice ID, language/locale, accent metadata if supported, capability tags, preview availability and status.

Search/filter:
- Name/provider
- Language/locale
- Accent/region only where metadata supports it
- Provider/model
- Streaming support
- Supported style parameters
- Favorites

Voice cards include metadata, user-initiated play/stop, loading/error states, favorite and selection action. Do not fabricate ratings or claims about human qualities.

## 6. Preview Audio & Sandbox
- Preview text is controlled or user-entered within configured length limits.
- Use provider-approved preview mechanism.
- Play/stop/cancel where supported; no autoplay.
- Rate-limit preview generation and protect against cost/abuse.
- Label audio as generated preview; disclose differences from telephone runtime where applicable.
- Sandbox cannot trigger live calls, messages, CRM writes or other consequential actions.
- Preview storage is optional, permission-protected and subject to retention/deletion controls.
- No unauthorized cloning or impersonation.

## 7. Voice Profile Builder
Profile fields:
- Name, description and ownership.
- Provider/model and voice ID.
- Language/locale and metadata.
- Supported rate/speed, pitch, style/emotion/delivery parameters.
- Output format/streaming settings.
- Preview sample text.
- Draft/published status, version and timestamps.

### Rate/speed
Only if supported: provider-bounded range, units/default, slider/numeric control, server validation and preview. Avoid extreme unintelligible settings.

### Pitch
Only if supported: validated range, default, preview and capability-specific unit.

### Style/emotion/delivery
Expose only verified parameters, with clear labels, bounded values and preview. Do not imply controls exist where provider does not support them or use manipulative/deceptive styles.

### Pronunciation lexicon (optional)
Only if provider/runtime supports it: phrase, pronunciation representation, language, scope, validation, preview, versioning and conflict handling. No arbitrary script execution.

### Output format
Only compatible values: format/codec, sample rate, channels, streaming mode and transport. Prevent publishing incompatible combinations.

## 8. Voice-to-Agent Binding (Phase 10)
- Select authorized saved voice profile for agent draft.
- Validate language compatibility.
- Validate provider/model and Phase 08 runtime compatibility.
- Validate output format and transport.
- Bind profile/version to agent draft.
- Published agent pins validated voice profile/version.
- Profile changes do not silently mutate published agents or active sessions.
- Revalidate after changes.
- Fallback behavior must be explicit and tested; no assumed fallback.
- If incompatible/unavailable, publishing must be blocked or report actionable error.

## 9. Phase 08 Runtime Integration
Server-side resolver:
1. Resolve tenant, agent and immutable agent version.
2. Resolve pinned voice profile/version.
3. Verify provider/model is enabled.
4. Validate locale, format and capabilities.
5. Apply platform limits and policies.
6. Pass structured settings to Phase 08 TTS adapter.
7. Handle failures and approved fallback.
8. Pin configuration to the session.
9. Record sanitized telemetry.

Runtime settings include provider/model reference (server-resolved), voice ID, locale, supported parameters, lexicon reference if available, audio format/streaming settings and version IDs. Never expose credentials.

## 10. Profile Lifecycle & Versioning
Lifecycle: draft → validated → published; additionally disabled and archived.

- Immutable published snapshots.
- Version number, change summary, capability snapshot and validation report.
- Publish confirmation.
- Rollback by publishing a previous snapshot as a new current version.
- Session pinning.
- Audit trail.
- Retention/deletion rules.

## 11. APIs (Illustrative)
Adapt to existing conventions; enforce tenant scope, RBAC, rate limits and validation.

**Catalog/providers**
- `GET /api/v1/voice-studio/catalog`
- `GET /api/v1/voice-studio/catalog/{voice_id}`
- `GET /api/v1/voice-studio/providers`
- `GET /api/v1/voice-studio/providers/{provider_id}/capabilities`

**Preview**
- `POST /api/v1/voice-studio/preview`
- `POST /api/v1/voice-studio/preview/{preview_id}/cancel` (if asynchronous)

**Profiles**
- `GET /api/v1/voice-studio/profiles`
- `POST /api/v1/voice-studio/profiles`
- `GET /api/v1/voice-studio/profiles/{profile_id}`
- `PATCH /api/v1/voice-studio/profiles/{profile_id}`
- `POST /api/v1/voice-studio/profiles/{profile_id}/validate`
- `POST /api/v1/voice-studio/profiles/{profile_id}/publish`
- `POST /api/v1/voice-studio/profiles/{profile_id}/archive`
- `POST /api/v1/voice-studio/profiles/{profile_id}/disable`

**Versions**
- `GET /api/v1/voice-studio/profiles/{profile_id}/versions`
- `GET /api/v1/voice-studio/profiles/{profile_id}/versions/{version_id}`
- `POST /api/v1/voice-studio/profiles/{profile_id}/rollback`

Provider-admin routes follow existing patterns; secrets never returned.

## 12. Suggested Database Schema
Adapt migrations and naming to existing architecture:
- `voice_providers`: id, provider_key, display_name, status, configuration_reference, timestamps.
- `voice_provider_models`: id, provider_id, model_key, capability_metadata, status, timestamps.
- `voice_catalog_cache`: id, provider_id, model_id, voice_id, metadata, verified_at, status.
- `voice_profiles`: id, tenant_id, name, description, status, draft_revision, published_version_id, created_by, timestamps, archived_at.
- `voice_profile_drafts`: id, tenant_id, profile_id, configuration_json, revision, updated_by, updated_at.
- `voice_profile_versions`: id, tenant_id, profile_id, version_number, configuration_snapshot, capability_snapshot, validation_report, change_summary, published_by, published_at, created_at.
- `voice_preview_jobs` (optional): id, tenant_id, profile_id, status, provider/model reference, sanitized settings, audio storage key (if retained), expiry, timestamps.
- `voice_studio_audit_events`: id, tenant_id, actor_id, action, target_type, target_id, sanitized_details, created_at.

Use tenant-scoped constraints/indexes, immutable snapshots, safe revision handling, provider integrity and preview-retention rules. Never store provider secrets in profile JSON.

## 13. Frontend Structure (Suggested)
```text
app/(workspace)/voice-studio/
  page.tsx
  catalog/page.tsx
  profiles/page.tsx
  profiles/new/page.tsx
  profiles/[profileId]/page.tsx
  profiles/[profileId]/preview/page.tsx
  profiles/[profileId]/versions/page.tsx
  settings/page.tsx
components/voice-studio/
  voice-studio-shell.tsx
  voice-catalog.tsx
  voice-card.tsx
  voice-filters.tsx
  preview-player.tsx
  voice-profile-form.tsx
  voice-settings-panel.tsx
  pronunciation-lexicon.tsx
  preview-sandbox.tsx
  capability-summary.tsx
  validation-panel.tsx
  version-history.tsx
  publish-dialog.tsx
services/voice-studio/
  api.ts
  types.ts
  validation.ts
  capability-map.ts
```

## 14. Backend Structure (Suggested)
```text
voice_studio/
  api/catalog.py
  api/profiles.py
  api/preview.py
  api/providers.py
  api/versions.py
  services/catalog_service.py
  services/provider_registry.py
  services/capability_service.py
  services/profile_service.py
  services/preview_service.py
  services/validation_service.py
  services/publishing_service.py
  services/runtime_resolver.py
  services/version_service.py
  adapters/tts/base.py
  adapters/tts/provider_adapter.py
  schemas/profile.py
  schemas/capability.py
  schemas/preview.py
  schemas/runtime.py
  tests/
```
Follow existing architecture rather than duplicating service layers.

## 15. Configuration
Use established config/secret management:
- `VOICE_PREVIEW_ENABLED`
- `VOICE_PREVIEW_MAX_TEXT_LENGTH`
- `VOICE_PREVIEW_MAX_REQUESTS`
- `VOICE_PREVIEW_RETENTION`
- `VOICE_PROFILE_PUBLISH_REQUIRES_VALIDATION=true`
- `VOICE_CATALOG_CACHE_TTL`
- `VOICE_PROVIDER_ALLOWED_MODELS`
- `VOICE_RUNTIME_SESSION_PINNING=true`

Enforce limits server-side. Secrets never reach browser.

## 16. Observability
Measure actual:
- Catalog refresh status.
- Provider availability/errors.
- Preview request counts, duration, failure and usage.
- Validation outcomes.
- Publish/version events.
- Runtime config resolution outcomes.
- Provider latency where measured.
- Compatibility errors.
- Preview deletion/cleanup.

Do not log full preview text/audio by default. Minimize retention.

## 17. Security & Privacy
- Tenant isolation for profiles, preview jobs and versions.
- RBAC for catalog/provider settings, editing, publishing and disabling.
- Server-side credentials.
- Secure preview storage and short-lived access if retained.
- Quotas, rate limits and abuse protection.
- Audio retention/deletion controls.
- No unauthorized voice cloning/impersonation.
- Authorization for custom voice assets.
- Appropriate AI identity disclosure.
- Sandbox isolation from live actions.
- Audit trail, sanitized logs and provider data-retention review.
- Capability validation and safe fallback.

## 18. QA & Testing

**Unit tests**
- Capability registry and adapters.
- Catalog normalization.
- Profile schema and parameter bounds.
- Language validation.
- Format compatibility.
- Preview quotas/input validation.
- Snapshot immutability.
- Publish/rollback and runtime resolver.

**Integration**
- Catalog retrieval.
- Preview generation/cancellation in sandbox.
- Create/edit/validate/publish profiles.
- Rollback/versioning.
- Phase 10 agent binding.
- Phase 08 TTS runtime integration.
- Provider timeout/throttle/error recovery.
- Tenant A cannot access Tenant B profile/audio.
- Disabled provider/model cannot be used for new sessions.

**UX**
- Search/filters, preview states, controls, validation, history/diff.
- Responsive, accessible and keyboard tests.
- No autoplay and clear preview/live distinction.

**Security**
- Cross-tenant ID probing and RBAC bypass.
- Secret exposure.
- Preview access/retention and rate-limit tests.
- Unauthorized cloning/impersonation paths.
- Preview side-effect isolation.
- Unsafe configuration values and audit access.

## 19. Phase 11 Subphases
### 11.1 Voice Studio Architecture & Provider Registry
Provider adapter contracts, capability registry, secret-safe settings, data model and migrations.

### 11.2 Voice Catalog & Discovery
Catalog UI, verified metadata, search, filters, favorites, capability-driven cards and refresh diagnostics.

### 11.3 Voice Preview & Audio Player
User-triggered preview, player states, cancel, quota, sandbox and retention.

### 11.4 Voice Profile Builder
Create/edit profiles, provider/model/voice/locale, metadata, draft saving and lifecycle.

### 11.5 Voice Controls & Pronunciation
Supported speed, pitch, style/delivery and optional lexicon, validation and preview.

### 11.6 Audio Format & Runtime Compatibility
Streaming, sample rate, formats, transport compatibility and diagnostics.

### 11.7 Agent Binding & Runtime Integration
Phase 10 binding, profile version pinning and Phase 08 resolver/fallback validation.

### 11.8 Validation, Versioning & Publishing
Validation, immutable snapshots, history, rollback, audit and publish workflow.

### 11.9 QA, Security, Reliability & Sign-Off
Provider, end-to-end, UX, accessibility, privacy, security and runtime tests; document limitations and obtain sign-off.

## 20. Acceptance Criteria
- Catalog shows verified supported voices.
- Search and filters operate on actual metadata.
- Preview is user-triggered with correct player states and quotas.
- Authorized users can create/manage voice profiles.
- Controls reflect actual provider capabilities.
- Language, format and runtime compatibility are validated.
- Pronunciation controls appear only if supported.
- Profiles can be validated, versioned, published and rolled back.
- Phase 10 binding uses validated profile/version.
- Phase 08 runtime resolves pinned settings.
- Preview causes no live calls or consequential side effects.
- Security, privacy, accessibility and QA tests pass.
- Documentation and sign-off are complete.

## 21. Developer Execution Rules
1. Work strictly within Phase 11.
2. Inspect repo, Phase 08 runtime, Phase 10 agent builder and architecture before coding.
3. Do not implement Phase 12 or campaign/auto-dialer modules.
4. Never claim unsupported provider capabilities.
5. No unauthorized voice cloning or impersonation.
6. Keep provider secrets server-side.
7. Preview must not trigger real calls or consequential actions.
8. Use migrations, validation and rollback plans.
9. Enforce tenant isolation.
10. Run lint, type-check, tests, build and security checks.
11. Report limitations and actual test evidence honestly.
12. Complete all 9 subphases and obtain sign-off before Phase 12.

## 22. Developer Completion Report
```text
KVL AI CALL — Phase 11 Completion Report

Status: Complete / Partial / Blocked
Environment/Commit:
Date:

11.1 Architecture & Provider Registry:
11.2 Voice Catalog:
11.3 Voice Preview & Player:
11.4 Voice Profile Builder:
11.5 Voice Controls & Pronunciation:
11.6 Audio Format & Compatibility:
11.7 Agent Binding & Runtime:
11.8 Validation, Versioning & Publishing:
11.9 QA, Security, Reliability & Sign-Off:

Tests:
- Unit:
- Integration:
- Security:
- UX/accessibility:
- Runtime/provider:
- Build/lint/type-check:

Known limitations:
Outstanding issues:
Migration/rollback notes:
Evidence/screenshots/log references:

Final recommendation:
Proceed to Phase 12 / Hold
```

**Phase 11 sign-off gate:** Do not start Phase 12 — AI Call Testing Lab until Phase 11 has been fully implemented, tested, documented and approved.
