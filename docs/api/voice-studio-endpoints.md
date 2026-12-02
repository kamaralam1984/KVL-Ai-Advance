# Voice Studio API (Phase 11)

Base path: `/api/v1/tenants/{tenant_id}/voice-studio`.

- Requests need a session cookie. State-changing requests also need the CSRF header and a trusted origin.
- Tenant isolation is enforced by RLS. A profile in another workspace returns 404.
- Errors use the standard `{error: {code, message, details}}` shape.

| Method & path                                                                         | Permission              | Notes                                                                                                                                                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------- | ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /overview`                                                                       | `voice_studio.view`     | Counts, providers, preview usage, recent profiles                                                                                                                                                                                                                                                                     |
| `GET /providers`                                                                      | `voice_studio.view`     | Registry capabilities and workspace settings. `secret_reference` is a setting **name**, never a value.                                                                                                                                                                                                                |
| `GET /providers/{key}/capabilities`                                                   | `voice_studio.view`     | Same, one provider                                                                                                                                                                                                                                                                                                    |
| `PUT /providers/{key}/settings`                                                       | `voice_studio.settings` | `{enabled, allowed_models[], default_model}`. Cannot widen the platform allow-list.                                                                                                                                                                                                                                   |
| `GET /catalog`                                                                        | `voice_studio.view`     | `q, language, model, gender, accent, favorites`. Refreshes the cache when it is stale. Premade voices only.                                                                                                                                                                                                           |
| `POST /catalog/refresh`                                                               | `voice_studio.settings` | Forces a refresh (rate-limited)                                                                                                                                                                                                                                                                                       |
| `GET /catalog/{voice_id}`                                                             | `voice_studio.view`     | One voice                                                                                                                                                                                                                                                                                                             |
| `GET /catalog/{voice_id}/sample`                                                      | `voice_studio.view`     | Provider sample (`audio/mpeg`), proxied                                                                                                                                                                                                                                                                               |
| `PUT / DELETE /catalog/{voice_id}/favorite`                                           | `voice_studio.view`     | Per-user favourite                                                                                                                                                                                                                                                                                                    |
| `POST /preview`                                                                       | `voice_studio.preview`  | Body: `{text, output: telephone\|studio, profile_id? \| provider, model, voice_id, language, settings, gain_db}`. Returns audio (`audio/wav` or `audio/mpeg`) with headers `X-Preview-Id` and `X-Preview-Remaining`. Error codes: 429 `voice_preview_quota`; 503 `voice_provider_unconfigured` and `voice_preview_*`. |
| `GET /preview/usage`, `GET /preview/jobs`                                             | `voice_studio.view`     | Quota and recent usage. No text or audio.                                                                                                                                                                                                                                                                             |
| `GET/POST /profiles`                                                                  | view / manage           | List (`status`, `q`) / create `{name, description?, configuration?}`                                                                                                                                                                                                                                                  |
| `GET/PATCH /profiles/{id}`                                                            | view / manage           | Detail, rename                                                                                                                                                                                                                                                                                                        |
| `PUT /profiles/{id}/configuration`                                                    | `voice_studio.manage`   | `{revision, configuration}`. Returns 409 `voice_profile_revision_conflict` when stale.                                                                                                                                                                                                                                |
| `POST /profiles/{id}/validate`                                                        | `voice_studio.manage`   | Stores the report for the current revision                                                                                                                                                                                                                                                                            |
| `POST /profiles/{id}/publish`                                                         | `voice_studio.publish`  | `{revision, acknowledge_warnings}`                                                                                                                                                                                                                                                                                    |
| `POST /profiles/{id}/rollback`                                                        | `voice_studio.publish`  | `{version_id}`. Publishes the old snapshot as a new version.                                                                                                                                                                                                                                                          |
| `POST /profiles/{id}/disable · enable · archive · duplicate`, `DELETE /profiles/{id}` | manage                  | `DELETE` works only before the first publish                                                                                                                                                                                                                                                                          |
| `GET /profiles/{id}/versions[/{version_id}]`                                          | `voice_studio.view`     | Immutable versions with `capability_snapshot`                                                                                                                                                                                                                                                                         |
| `GET /profiles/{id}/diff?from=&to=`                                                   | `voice_studio.view`     | `to` omitted = the current draft                                                                                                                                                                                                                                                                                      |
| `GET /bindable`                                                                       | `voice_studio.view`     | Published profiles with their current version (for agents)                                                                                                                                                                                                                                                            |

## Profile configuration

```json
{
  "schema_version": 1,
  "provider": "elevenlabs",
  "model": "eleven_flash_v2_5",
  "voice_id": "…",
  "voice_name": "…",
  "language": "multi|hi|en",
  "settings": { "speed": 1.0, "stability": 0.5, "similarity_boost": 0.75, "style": 0.0 },
  "gain_db": 0.0,
  "output": { "format": "ulaw_8000", "transport": "twilio_media_streams", "streaming": true },
  "preview_text": ""
}
```

Unknown keys are rejected. That includes `pitch`, which does not exist.

## Related changes

- `POST /tenants/{t}/voice/test-calls` accepts `voice_profile_id`, and `voice_id` became optional:
  - When a profile resolves, it supplies the voice, model, settings and gain, and the knobs in the request are ignored.
  - An agent's pinned binding always wins.
  - If the profile is unavailable, the call is refused with 400 `voice_profile_unavailable`.
- The agent configuration gained `voice: {profile_id, version_id}`.
