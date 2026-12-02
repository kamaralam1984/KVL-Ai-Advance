# Call center API (Phase 15)

Base: `/api/v1/tenants/{tenant_id}/call-center`. Session cookie + CSRF on writes. See [ADR-1501](../architecture/decisions/ADR-1501-human-call-center.md).

| Method | Path | Permission | Notes |
| --- | --- | --- | --- |
| GET | `/workspace` | `callcenter.workspace.view` | Presence, offers, current call (caller, CRM context, script, capabilities), my queues, channel, settings, event cursor |
| POST | `/presence/heartbeat` | workspace.view | `{session_id}`; renews the 45 s lease |
| PUT | `/presence` | `callcenter.presence.manage` | `{session_id, status, reason?, version?}`; 409 `presence_conflict` / `presence_on_call` |
| GET | `/events?cursor=N` | workspace.view | Events after the cursor for audiences all / me / supervisors |
| POST | `/offers/{entry_id}/accept` | `callcenter.call.inbound.handle` | Atomic; 409 when expired/taken; provider failure → back in queue |
| POST | `/offers/{entry_id}/decline` | inbound.handle | The entry is not offered to you again |
| POST | `/softphone/token?provider_id=` | inbound.handle | Voice token with incoming calls allowed |
| POST | `/calls` | `callcenter.call.outbound.initiate` | Phase 7 dialer call; 409 if you are on a call or hold an offer |
| POST | `/calls/{id}/hangup` | workspace.view | Your call only |
| POST | `/calls/{id}/transfer` | `callcenter.call.transfer` | `{target_type: agent|queue|number, target_ref}`; blind; max 3 per call |
| POST | `/calls/{id}/wrap-up` | workspace.view | `{disposition_code_id, notes?, follow_up_at?, follow_up_timezone?, follow_up_note?, follow_up_assignee?}`; call must have ended; opt-out → lead do-not-contact |
| POST | `/calls/{id}/assist` | workspace.view | `{question}` → knowledge-base passages (labelled AI) |
| GET | `/history` | workspace.view | Own calls; all with `callcenter.reports.view` |
| GET/PATCH | `/follow-ups`, `/follow-ups/{id}` | workspace.view | Assigned to me (or created by me, unassigned) |
| GET | `/supervisor` | `callcenter.team.view` | Agents, waiting, active calls, today's counts, providers, alerts, queues |
| PUT | `/agents/{user_id}/presence` | `callcenter.team.manage` | `{status, reason}` (reason required, audited) |
| PUT | `/queues/{id}/paused` | `callcenter.queue.manage` | `{paused}` |
| GET/PUT | `/settings` | view / `callcenter.settings.manage` | Versioned; recording / monitoring need a disclosure (see below) |
| GET/POST/PUT | `/teams`, `/teams/{id}`, `/teams/{id}/members` | team.manage for writes | DELETE `/teams/{id}/members/{member_id}` |
| GET/POST/PUT | `/queues`, `/queues/{id}` | queue.manage (+ routing.manage to change routing) | Saving configures the numbers' inbound webhook; returns `number_problems` |
| GET/POST/PUT | `/dispositions`, `/dispositions/{id}` | disposition.manage for writes | Defaults seeded on first read |
| GET | `/capabilities` | workspace.view | Supported / unsupported controls with reasons |
| POST | `/calls/{id}/hold` | `callcenter.call.hold` | `{on}`; customer hold music; idempotent |
| POST | `/calls/{id}/mute` | workspace.view | `{on}`; your line in the room (phone or browser) |
| POST | `/calls/{id}/consult` | `callcenter.call.transfer` | `{action: start|three_way|complete|cancel, target_type?: agent|number, target_ref?}` |
| PUT | `/calls/{id}/monitor` | team.view + `callcenter.call.monitor|whisper|barge` | `{mode: listen|whisper|barge|null}`; needs monitoring enabled; agent is notified |
| GET | `/calls/{id}/recordings` | `callcenter.call.recording.view` | Own calls, or all with reports.view |
| POST | `/recordings/{id}/link?download=` | recording.view (+ `.download`) | 5-minute signed, user-bound URL |
| GET | `/recordings/{id}/audio?exp&dl&sig` | recording.view (+ `.download`) | MP3 stream, audited, `no-store` |
| DELETE | `/recordings/{id}` | settings.manage | Deletes at the provider |

Provider webhooks (Twilio signature required): `…/{provider_key}/{provider_id}/inbound` → TwiML (hold, closed, busy); `…/conference` (room / participant events) and `…/recording` (recording status) → 204.

Settings also take `recording_policy` (`off|all`), `recording_disclosure`, `recording_retention_days` (1–3650) and `monitoring_enabled`; recording or monitoring without a disclosure → 400 `callcenter_disclosure_required`. Queues take `recording` (`inherit|off|all`).
