# Permission Catalog (v3 — Phase 5)

Source of truth: `apps/api/app/core/permissions.py`. Migrations seed snapshots, and drift fails CI. Two scopes that never mix (ADR-303).

## Platform (operators)

| Permission                    | Meaning                                                      |
| ----------------------------- | ------------------------------------------------------------ |
| `users.read` / `users.manage` | View or manage user accounts platform-wide (manage reserved) |
| `roles.manage`                | Assign and remove platform roles                             |
| `security.events.read`        | Platform security log (`/security/events`)                   |
| `security.sessions.manage`    | Revoke any user's sessions                                   |
| `tenants.read`                | List workspaces: metadata and member counts only             |
| `tenants.manage`              | Suspend or reactivate workspaces (reason required)           |

| Role               | Permissions                                                                  |
| ------------------ | ---------------------------------------------------------------------------- |
| `platform_owner`   | all. Only platform owners grant this role, and the last one can't be removed |
| `platform_admin`   | all                                                                          |
| `platform_support` | `users.read`, `security.events.read`, `tenants.read`                         |

## Tenant (per workspace)

| Permission                  | owner | admin | manager | agent | viewer |
| --------------------------- | :---: | :---: | :-----: | :---: | :----: |
| `tenant.read`               |   ✓   |   ✓   |    ✓    |   ✓   |   ✓    |
| `dashboard.read`            |   ✓   |   ✓   |    ✓    |   ✓   |   ✓    |
| `tenant.settings.read`      |   ✓   |   ✓   |    ✓    |       |        |
| `tenant.settings.manage`    |   ✓   |   ✓   |         |       |        |
| `tenant.members.read`       |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `tenant.members.invite`     |   ✓   |   ✓   |         |       |        |
| `tenant.members.manage`     |   ✓   |   ✓   |         |       |        |
| `tenant.roles.read`         |   ✓   |   ✓   |    ✓    |       |        |
| `tenant.audit.read`         |   ✓   |   ✓   |         |       |        |
| `tenant.transfer_ownership` |   ✓   |       |         |       |        |
| `tenant.delete` (archive)   |   ✓   |       |         |       |        |

On top of permissions, rank rules apply (ADR-303). Admins manage only manager, agent and viewer members, and only owners manage owners. Module permissions (calls, leads, campaigns…) are added in their phases.

## CRM (Phase 5)

See the matrix in [ADR-503](../architecture/decisions/ADR-503-crm-permissions-consent.md). Viewers can read leads with masked contact details; agents create, edit their own leads and add notes; managers manage the pipeline, assignment, import and export; owners and admins also clear do-not-contact, record consent, delete archived leads and manage tags and custom fields.

## Telephony (Phase 6)

| Permission                     | owner | admin | manager | agent | viewer |
| ------------------------------ | :---: | :---: | :-----: | :---: | :----: |
| `telephony.providers.view`     |   ✓   |   ✓   |    ✓    |       |        |
| `telephony.providers.manage`   |   ✓   |   ✓   |         |       |        |
| `telephony.providers.test`     |   ✓   |   ✓   |         |       |        |
| `telephony.providers.activate` |   ✓   |   ✓   |         |       |        |
| `telephony.providers.disable`  |   ✓   |   ✓   |         |       |        |
| `telephony.numbers.view`       |   ✓   |   ✓   |    ✓    |       |        |
| `telephony.numbers.manage`     |   ✓   |   ✓   |         |       |        |
| `telephony.calls.view`         |   ✓   |   ✓   |    ✓    |       |        |
| `telephony.calls.initiate`     |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `telephony.calls.hangup`       |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `telephony.diagnostics.view`   |   ✓   |   ✓   |    ✓    |       |        |
| `telephony.webhooks.replay`    |   ✓   |   ✓   |         |       |        |

`telephony.calls.initiate` and `telephony.calls.hangup` were granted to managers and agents in Phase 7 for the manual dialer. Every call still passes the Phase 6 policy checks (consent, do-not-contact, caller number, rate limits). Without `numbers.manage` or `calls.initiate`, numbers and call destinations are masked. Details: [docs/api/telephony-endpoints.md](../api/telephony-endpoints.md).

## Dialer (Phase 7)

| Permission                 | owner | admin | manager | agent | viewer |
| -------------------------- | :---: | :---: | :-----: | :---: | :----: |
| `dialer.view`              |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.use`               |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.search_contacts`   |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.view_recent_calls` |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.manage_favorites`  |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.add_call_notes`    |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.edit_call_notes`   |   ✓   |   ✓   |    ✓    |       |        |
| `dialer.set_disposition`   |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `dialer.create_follow_up`  |   ✓   |   ✓   |    ✓    |   ✓   |        |

Agents see and act only on calls they placed. Roles with `telephony.calls.view` (owner, admin, manager) see every call in the workspace. Favorites are always private to their user. Details: [docs/api/dialer-endpoints.md](../api/dialer-endpoints.md).

## AI voice engine (Phase 8)

| Permission               | owner | admin | manager | agent | viewer |
| ------------------------ | :---: | :---: | :-----: | :---: | :----: |
| `voice.sessions.view`    |   ✓   |   ✓   |    ✓    |       |        |
| `voice.sessions.manage`  |   ✓   |   ✓   |    ✓    |       |        |
| `voice.transcripts.view` |   ✓   |   ✓   |         |       |        |
| `voice.config.manage`    |   ✓   |   ✓   |         |       |        |

Session views show status, timeline, latency and counters only. Stored transcripts (off by default) need `voice.transcripts.view`. Raw audio is never stored. See [ADR-801](../architecture/decisions/ADR-801-voice-engine-architecture.md).

## Knowledge base (Phase 9)

| Permission       | owner | admin | manager | agent | viewer |
| ---------------- | :---: | :---: | :-----: | :---: | :----: |
| `kb.view`        |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `kb.manage`      |   ✓   |   ✓   |    ✓    |       |        |
| `kb.diagnostics` |   ✓   |   ✓   |         |       |        |

`kb.view` holders search and read only collections open to all members, or restricted collections they are members of. See [ADR-901](../architecture/decisions/ADR-901-knowledge-base-architecture.md).

## AI agents (Phase 10)

| Permission       | owner | admin | manager | agent | viewer |
| ---------------- | :---: | :---: | :-----: | :---: | :----: |
| `agents.view`    |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `agents.manage`  |   ✓   |   ✓   |    ✓    |       |        |
| `agents.publish` |   ✓   |   ✓   |         |       |        |

Managers can edit, validate and preview drafts but cannot make them live. Publishing and rollback need `agents.publish`. Choosing an agent for an AI test call also needs `voice.config.manage`. See [ADR-1001](../architecture/decisions/ADR-1001-agent-builder.md).

## Voice Studio (Phase 11)

| Permission              | owner | admin | manager | agent | viewer |
| ----------------------- | :---: | :---: | :-----: | :---: | :----: |
| `voice_studio.view`     |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `voice_studio.preview`  |   ✓   |   ✓   |    ✓    |       |        |
| `voice_studio.manage`   |   ✓   |   ✓   |    ✓    |       |        |
| `voice_studio.publish`  |   ✓   |   ✓   |         |       |        |
| `voice_studio.settings` |   ✓   |   ✓   |         |       |        |

- Previews spend provider characters, so they need `voice_studio.preview`. They are also limited by a per-workspace 24 h quota.
- Provider settings and catalog refresh need `voice_studio.settings`.
- Provider keys live only in server settings and are never returned.
- Using a profile in an AI test call also needs `voice.config.manage`.

See [ADR-1101](../architecture/decisions/ADR-1101-voice-studio.md).

## Testing Lab (Phase 12)

| Permission                 | owner | admin | manager | agent | viewer |
| -------------------------- | :---: | :---: | :-----: | :---: | :----: |
| `testing.view`             |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `testing.run`              |   ✓   |   ✓   |    ✓    |       |        |
| `testing.scenarios.manage` |   ✓   |   ✓   |    ✓    |       |        |
| `testing.review`           |   ✓   |   ✓   |    ✓    |       |        |
| `testing.export`           |   ✓   |   ✓   |    ✓    |       |        |
| `testing.delete`           |   ✓   |   ✓   |         |       |        |

The spec's "Agent Builder" and "Tester" roles map onto managers.

- **Testing a draft:** creating a frozen draft snapshot also needs `agents.manage`.
- **Delete and settings:** deleting test data and changing retention or export settings is limited to owners and admins.
- **Telephony:** none of these permissions grants telephony access. The lab has no call path.

See [ADR-1201](../architecture/decisions/ADR-1201-testing-lab.md).

## Campaigns (Phase 13)

| Permission           | owner | admin | manager | agent | viewer |
| -------------------- | :---: | :---: | :-----: | :---: | :----: |
| `campaigns.view`     |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `campaigns.manage`   |   ✓   |   ✓   |    ✓    |       |        |
| `campaigns.approve`  |   ✓   |   ✓   |         |       |        |
| `campaigns.operate`  |   ✓   |   ✓   |    ✓    |       |        |
| `campaigns.export`   |   ✓   |   ✓   |    ✓    |       |        |
| `campaigns.settings` |   ✓   |   ✓   |         |       |        |

- Managers build and run campaigns but cannot approve them. By default, nobody can approve their own submission.
- Audience phone numbers are masked unless the user also has `crm.leads.contact_details`.

See [ADR-1301](../architecture/decisions/ADR-1301-campaigns.md).

## Campaign execution — auto dialer (Phase 14)

| Permission                   | owner | admin | manager | agent | viewer |
| ---------------------------- | :---: | :---: | :-----: | :---: | :----: |
| `campaigns.execution.view`   |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `campaigns.execute`          |   ✓   |   ✓   |    ✓    |       |        |
| `campaigns.emergency_stop`   |   ✓   |   ✓   |    ✓    |       |        |
| `campaigns.execution.limits` |   ✓   |   ✓   |         |       |        |

- `campaigns.execute` starts, pauses, resumes, drains and cancels runs, skips queued contacts and ends single calls. Starting places real calls.
- Anyone who can stop dialing has `campaigns.emergency_stop`, but only `campaigns.execution.limits` (owner and admin) can **clear** the workspace emergency stop. Runs never resume automatically.
- Contact phones in jobs and attempts are always masked. Telephony call and voice session links appear only with `telephony.calls.view` / `voice.sessions.view`.
- The worker acts on behalf of the user who started the run (`started_by`). Provider callbacks are authenticated by signature, never by a tenant id in the request.

See [ADR-1401](../architecture/decisions/ADR-1401-auto-dialer.md).
