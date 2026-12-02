# ADR-1501: Human Call Center

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Phase:** 15 (`phase/KVL_AI_CALL_PHASE_15_HUMAN_CALL_CENTER.md`)

## Context

Phase 15 adds human agents: inbound queues, presence, offers, the live call, transfer, wrap-up, follow-ups and a supervisor view. Phases 6 and 7 already provide the telephony adapter, signed webhooks, the call lifecycle, the manual dialer (phone bridge and browser softphone), dispositions and follow-ups. Phase 14 must not be bypassed.

## Decisions

1. **Reuse the Phase 6/7 call records.**
   - Every human call is a `telephony_calls` row. Inbound calls use the new channel `inbound` (direct channel: one provider call); outbound calls go through Phase 7 `dialer.place_call` unchanged.
   - The spec's `human_calls`, `human_call_participants` and `human_call_events` tables are therefore not created. Provider events stay in `telephony_webhook_events` / `telephony_call_events`.
   - Wrap-up writes the Phase 7 `call_dispositions` outcome as well (category → code mapping), so CRM and dialer history keep one vocabulary. Follow-ups are Phase 7 `call_follow_ups` with a new `assigned_user_id`.
2. **New tables** (migration `0018`, RLS on all): `callcenter_settings`, `callcenter_teams`, `callcenter_team_members` (role, skills), `agent_presence` (+ `agent_presence_history`), `callcenter_queues`, `callcenter_queue_entries`, `callcenter_disposition_codes`, `callcenter_wrapups`, `callcenter_transfers`, `callcenter_events` (cursor feed). 20 `callcenter.*` permissions; agent / manager / admin / owner grants.
3. **Call topology: a simple `<Dial>`.**
   - Inbound: the number's Voice URL is our signed webhook `…/webhooks/telephony/{key}/{provider_id}/inbound` (set automatically when a queue is saved). The caller hears the greeting and hold music while a queue entry waits.
   - Accept: the entry is reserved atomically (row lock, status, offer owner, expiry), then the live call is redirected with Twilio "modify call" (inline TwiML) to `<Dial><Number>` (bridge phone) or `<Dial><Client>` (browser softphone). A provider error puts the entry back in the queue and the agent is never shown as on a call.
   - **Consequences:** hold, consult, warm transfer, conference, monitor, whisper and barge need a conference bridge and are **not offered**. The workspace lists them as unsupported with that reason. Blind transfer (agent, queue or number) works by redirecting the caller. Monitoring is never covert.
4. **Presence = heartbeat lease.** The browser renews a 45 s lease every 15 s. A lapsed lease is shown and routed as offline (history row "Connection lost"). Manual changes carry a version (409 on conflict); the status cannot be changed by hand during a call; supervisor overrides need a reason and are audited.
5. **Routing.** Eligible agent = enabled member of the queue's team, has the required skills, effectively available, no current call, an audio channel, the `callcenter.call.inbound.handle` permission, not already holding an offer, has not declined this entry. Strategies: round robin, longest idle, best skill match, priority across queues (with wait-time ageing so nobody starves), direct. One offer at a time per entry; offers expire after the configured timeout. Business hours, pause, max size, max wait and overflow are enforced; when there is nowhere to go the caller hears the closed message and the call is released.
6. **Worker.** The shared worker runs a call-center tick for tenants with open entries or agents not offline (`kvl_callcenter_active_tenants()`): end agents' calls the provider reports finished (→ wrap-up), expire offers, enforce max wait / overflow, mark abandoned callers, offer waiting entries, end timed wrap-ups, expire stale leases. Single worker process today; multiple workers would need a per-tenant lock as in Phase 14.
7. **Realtime = cursor polling.** Events are rows in `callcenter_events` (audience: all, supervisors, or one user). The browser polls every 2 s and reloads the workspace on change; the snapshot shows its age and is labelled stale after 10 s. No WebSocket server is added.
8. **Recording off.** `recording_policy` is fixed to `off`; enabling it is refused until consent prompts and secure storage exist (Phase 16).
9. **AI assist** searches the workspace knowledge base (Phase 9) and shows passages labelled "AI suggestion: check before you say it" next to the queue script. It never speaks to the caller.
10. **Softphone inbound.** A separate token endpoint for agents adds the Voice grant `incoming.allow = true`; the Phase 7 dialer token stays outgoing-only. The browser answers automatically only within 30 s of the agent accepting that offer; otherwise it rings with Answer / Reject.

## Amendment (2026-12-02): conference topology, monitoring, recording

Decision 3 is superseded for providers that report `conference` (Twilio, after a provider re-test):

1. **Every connected human call is a conference room** (`callcenter_conferences`, `callcenter_participants`, migration `0019`). Inbound accept redirects the caller into a room (`startConferenceOnEnter=false`, hold music until an agent joins, `endConferenceOnExit=true`) and dials the agent in with the Participants API. Outbound call-center calls use the new direct channel `conference`: `initiate_call` runs every Phase 6/7 policy check, dials the customer into the room, then the agent. Providers without the capability keep the plain `<Dial>`, and the UI says to re-test the provider.
2. **Controls (provider-confirmed):** hold/resume the customer (participant `Hold`); mute the agent on any device (participant `Muted`); consult transfer (customer held, colleague or number dialled in with `endConferenceOnExit=false`), then _complete_ (their `endConferenceOnExit` → true, yours → false, you are removed), _3-way_ (unhold), or _cancel_; blind transfer to an agent opens a new room. DTMF: the agent's phone keypad, or the softphone keypad (`sendDigits`).
3. **Monitoring:** listen (muted participant), whisper (`Coaching` + `CallSidToCoach`) and barge, for `callcenter.call.monitor|whisper|barge`. Off by default; enabling it needs a caller disclosure. Never covert: the agent's workspace shows who is on the line and how, and an event is sent to the agent. Audited.
4. **Recording:** policy `off|all` per workspace, overridable per queue (`inherit|off|all`). Enabling needs a disclosure, spoken before the caller joins the room. Recording metadata in `callcenter_recordings`; audio stays at the provider and is streamed through a 5-minute HMAC-signed, user-bound link (separate permission for download, every play/download audited, `Cache-Control: no-store`, provider URL never returned or logged). Retention 1–3650 days; the worker deletes expired recordings at the provider. Admins can delete a recording.
5. **Callbacks:** `…/webhooks/telephony/{key}/{provider_id}/conference` (room and participant events, participant call status) and `…/recording`, both Twilio-signed. A dialled agent who does not answer is set _busy_ ("Did not answer an accepted call") and the caller goes back to the queue; a failed consult un-holds the customer.

## Not done / follow-ups

- Transcription (optional in the spec) — Phase 16 call intelligence.
- Jurisdiction-specific recording rules (policy is per workspace / queue; the disclosure text is the admin's responsibility).
- Live verification with a real Twilio number and public HTTPS URL.
