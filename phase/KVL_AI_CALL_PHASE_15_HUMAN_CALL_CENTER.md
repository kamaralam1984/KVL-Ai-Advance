# KVL AI CALL — PHASE 15: HUMAN CALL CENTER
## Detailed Developer Implementation Specification

**Phase:** 15 of 20  
**Prerequisite:** Phase 14 — Auto Dialing Engine formally signed off.  
**Goal:** Implement a unified, tenant-safe human-agent call-center workspace for inbound and outbound calls, CRM context, queues, agent presence, call controls, dispositions, follow-ups, supervisor operations and optional AI assistance.

---

## 1. Objective and Scope

Build the human call-center layer integrated with KVL AI CALL's existing CRM, campaign system, telephony adapters, AI runtime, knowledge base, realtime infrastructure and analytics.

The phase includes:
- Agent, senior agent, team lead, supervisor, call-center admin and tenant admin workflows.
- Inbound routing, queues and overflow/fallback rules.
- Outbound manual and click-to-call.
- Agent presence and availability.
- Call controls, transfers, consult and conference (provider-dependent).
- Contact context, notes, dispositions and follow-ups.
- Supervisor dashboard and authorized monitoring/coaching.
- Optional AI knowledge/script assistance.
- Recording/transcription policies and secure access.
- Reliability, security, audit, testing and sign-off.

**Scope boundaries:** Do not rebuild or bypass Phase 14's auto-dial execution engine. Phase 16 advanced call intelligence, Phase 17 workflow automation and Phase 18 analytics remain separate phases.

## 2. Completion Definition

Phase 15 is complete when the workspace, presence, inbound/outbound calls, queue routing, call controls, CRM context, wrap-up, follow-ups, supervisor functions and applicable recording/monitoring features are implemented; tenant isolation and permissions verified; provider integrations tested; failure recovery validated; and formal sign-off recorded.

## 3. Roles and Permissions

Roles:
- **Agent:** Handle assigned/queued calls, view permitted contact data, add notes/dispositions, schedule follow-ups.
- **Senior Agent:** Agent permissions plus approved escalation.
- **Team Lead:** Team visibility, coaching, workload and limited controls.
- **Supervisor:** Queue/routing controls, authorized monitoring and review.
- **Call Center Admin:** Configure queues, teams, routing, dispositions and call-center settings.
- **Tenant Admin:** Tenant configuration and permissions.
- **Platform Operator:** Operational support; no default access to tenant call content.

Suggested granular permissions:
`callcenter.workspace.view`, `callcenter.presence.manage`, `callcenter.call.inbound.handle`, `callcenter.call.outbound.initiate`, `callcenter.call.transfer`, `callcenter.call.hold`, `callcenter.call.recording.view`, `callcenter.call.recording.download`, `callcenter.call.monitor`, `callcenter.call.whisper`, `callcenter.call.barge`, `callcenter.queue.manage`, `callcenter.routing.manage`, `callcenter.team.view`, `callcenter.team.manage`, `callcenter.contact.view`, `callcenter.contact.edit`, `callcenter.disposition.manage`, `callcenter.reports.view`, `callcenter.settings.manage`.

Enforce permissions server-side. Monitoring, whisper, barge, playback and recording download must have separate permissions.

## 4. Workspace UX

Create a premium, practical operations console—clear, fast and accessible, not decorative.

Desktop layout:
- Left navigation rail: workspace, queues, follow-ups, history, team.
- Main area: incoming queue, assigned work, active call controls.
- Context panel: contact profile, CRM history, tasks, scripts/knowledge.
- Header: presence, provider/realtime health, notifications.

On smaller screens, use stacked/tabbed panels while keeping critical controls accessible.

Workspace sections:
1. My Workspace
2. Incoming Queue
3. Assigned Contacts
4. Active Calls
5. Team Dashboard (permission-gated)
6. Call History
7. Follow-ups
8. Quality Review (permission-gated)
9. Settings (permission-gated)

Widgets: presence control, connection status, queue position (only if reliable), active call timer/state, keypad, mute, hold, resume, transfer, hang-up, notes, disposition, follow-up scheduling, CRM context and recording/transcription indicators.

## 5. Agent Presence

Canonical statuses:
- `offline`
- `available`
- `busy`
- `on_call`
- `wrap_up`
- `break`
- `training`
- `meeting`
- `do_not_disturb`

Transitions must be server-authoritative. Active calls take precedence over incompatible manual status changes. Implement session conflict handling, heartbeat/lease expiry, stale-state reconciliation, presence history, configurable wrap-up duration and allowed transitions. Do not route new calls to ineligible agents.

## 6. Inbound Call Routing

Flow:
1. Receive provider callback.
2. Verify signature, timestamp and replay protection.
3. Normalize provider event.
4. Resolve tenant, number mapping and destination queue.
5. Validate routing, hours, capacity and fallback.
6. Select eligible agent or queue.
7. Notify agent(s) through secure realtime channel.
8. Atomically reserve assignment on acceptance.
9. Confirm provider bridge/connection.
10. Publish authoritative state.
11. On termination, begin wrap-up.

Routing strategies:
- Round robin.
- Longest idle, only with reliable idle data.
- Skill-based.
- Priority-based.
- Queue-first with overflow.
- Direct-agent routing.
- Business-hours routing.
- IVR destination (where supported).
- Configured fallback/voicemail (where lawful and enabled).

Queue safeguards: duplicate assignment prevention, eligibility checks, timeout/overflow, starvation prevention, bounded queue size, audit trail and no fabricated wait-time predictions.

Queue configuration includes name, team, strategy, skill requirements, priority policy, max wait, max size, business-hours schedule, overflow destination, fallback and wrap-up policy.

## 7. Outbound Human Calling

Initiation sources:
- Manual dial.
- CRM contact click-to-call.
- Assigned follow-up.
- Campaign-assigned task (do not bypass Phase 13/14).
- Callback.
- Supervisor-approved priority callback.

Preflight must check agent state, tenant/provider setup, destination policy, consent, DNC/opt-out, applicable hours, limits, authorized caller ID and task/campaign authorization. Use idempotency keys and avoid duplicate calls.

Click-to-call must show confirmed provider/backend states—not optimistic frontend claims. States include requested, connecting, ringing, connected, ended and failed.

## 8. Call State and Controls

Canonical call states:
`requested`, `queued`, `connecting`, `ringing`, `connected`, `held`, `transferring`, `ended`, `failed`, `cancelled`.

Controls where provider-supported:
- Mute/unmute.
- Hold/resume.
- Hang up.
- Blind transfer.
- Consult transfer.
- Conference.
- DTMF/keypad.
- Notes, disposition and follow-up.

Every control must validate permission, state and provider capability, be idempotent where feasible, audit actions, handle provider rejection and display pending/confirmed status accurately.

## 9. Transfer and Escalation

Support blind transfer, consult transfer, queue transfer, supervisor escalation and provider-supported conference.

Transfer sequence: validate state and permissions; resolve eligible target; create request; show pending state; invoke provider; reconcile result; restore or explain failure; record participant and transfer history.

Prevent transfer loops, unauthorized target exposure and excessive hops. Do not pretend unsupported provider features work.

## 10. CRM Context

Display authorized contact fields: name, phone/email, organization, lead status, source/funnel, owner, tags, consent status, recent interactions, call history, follow-ups and permitted notes.

Actions: open profile, edit allowed fields, add note/tag, create task/follow-up, escalate and open knowledge article.

Apply tenant scope, masking, auditing where required and careful handling of identity changes during active calls. Avoid leaking PII through realtime events or logs.

## 11. Dispositions and Wrap-Up

Configurable dispositions with stable categories:
- Connected—Interested.
- Connected—Not Interested.
- Callback Requested.
- Follow-up Required.
- Information Sent.
- Qualified.
- Unqualified.
- No Answer.
- Busy.
- Invalid Number.
- Voicemail.
- Wrong Number.
- Opt-Out / Do Not Call.
- Escalated.
- Other (note required).

Disposition configuration: code, label, category, note requirement, follow-up requirement, campaign-terminal behavior, enabled and ordering.

Wrap-up flow: call termination confirmation; summary/context; disposition; notes; required follow-up; CRM/task update; wrap-up completion; presence transition according to policy. Do not claim a call ended if provider state is unresolved.

## 12. Follow-Up Tasks

Fields: contact, linked call, owner, team, due date/time/timezone, reason, notes, status and reminder.

Statuses: `pending`, `assigned`, `in_progress`, `completed`, `cancelled`, `overdue`.

Support filtering, assignment history, reminders, task completion and restriction revalidation at callback initiation. Tenant scope is mandatory.

## 13. Supervisor Console

Dashboard:
- Agents by presence.
- Active calls.
- Queue depth and waiting calls.
- Longest wait.
- Recent queue events.
- Provider health.
- Workload and team summaries.
- Operational alerts.

Permission-gated actions:
- Change agent status with reason.
- Reassign calls/tasks.
- Pause/resume queues.
- Adjust routing within authorized limits.
- Review call records.
- Coaching review.
- Authorized monitoring, whisper or barge if supported.

Monitoring must not be covert; apply local law, company policy, consent/disclosure settings and audit. Recording permission is not equivalent to monitoring permission.

## 14. Recording and Transcription

Recording policy must be configurable by tenant, queue, call type and applicable jurisdiction. Include disclosure/consent handling, visible recording state, secure storage, access audit, retention/deletion, signed time-limited playback and separate download permission.

Optional transcription must include policy checks, language metadata, processing status, access control and retention. Processing failures must not block call completion. Do not expose recording URLs in logs.

## 15. AI Agent Assistance

Integrate through prior-phase interfaces (Phase 9 knowledge, Phase 10 agent config and Phase 8 runtime where applicable). Phase 16 intelligence features remain deferred.

Optional panel:
- Relevant knowledge.
- Approved script prompts.
- Context summary.
- Suggested questions and next steps.
- Translation assistance.
- Draft follow-up message.
- Post-call summary preview.

Label AI suggestions. The human agent remains responsible. No unconfirmed external commitments or high-impact actions. Minimize sensitive data sent to AI and provide feedback/reporting.

## 16. Realtime Events

Use existing WebSocket/SSE infrastructure. Suggested events:
`agent.presence.updated`, `agent.presence.stale`, `queue.updated`, `queue.call.waiting`, `queue.call.assigned`, `queue.call.expired`, `call.requested`, `call.connecting`, `call.ringing`, `call.connected`, `call.held`, `call.transfer.started`, `call.transfer.completed`, `call.transfer.failed`, `call.ended`, `call.failed`, `call.wrapup.required`, `followup.created`, `followup.updated`, `supervisor.action`, `provider.health.updated`.

Tenant-scoped subscriptions, permission-filtered payloads, versioning, replay/reconnect, duplicate handling and authoritative reconciliation are required. Broad events must not contain unnecessary PII.

## 17. Proposed Data Model

Adapt to existing migrations and naming conventions. Tenant-owned records must include tenant scope.

### `callcenter_teams`
`id`, `tenant_id`, `name`, `description`, `enabled`, `created_at`, `updated_at`.

### `callcenter_team_members`
`id`, `tenant_id`, `team_id`, `user_id`, `role`, `skills JSONB`, `enabled`, timestamps.

### `callcenter_queues`
`id`, `tenant_id`, `team_id`, `name`, `routing_strategy`, `skill_requirements JSONB`, `max_wait_seconds`, `max_queue_size`, `overflow_queue_id`, `business_hours_id`, `enabled`, timestamps.

### `agent_presence`
`id`, `tenant_id`, `user_id`, `status`, `status_reason`, `session_id`, `lease_expires_at`, `version`, `last_seen_at`, timestamps.

### `agent_presence_history`
`id`, `tenant_id`, `user_id`, `from_status`, `to_status`, `reason`, `actor_user_id`, `created_at`.

### `callcenter_queue_entries`
`id`, `tenant_id`, `queue_id`, `contact_id`, `call_id`, `priority`, `status`, `entered_at`, `assigned_at`, `expired_at`, timestamps.

### `human_calls`
`id`, `tenant_id`, `contact_id`, `agent_user_id`, `queue_id`, `provider_id`, `provider_call_id`, `direction`, `canonical_status`, `caller_id_reference`, `started_at`, `connected_at`, `ended_at`, `duration_seconds`, `recording_reference`, `transcript_reference`, timestamps.

### `human_call_participants`
`id`, `tenant_id`, `call_id`, `participant_type`, `user_id`, `phone_reference`, `joined_at`, `left_at`.

### `human_call_events`
`id`, `tenant_id`, `call_id`, `event_type`, `event_version`, `event_payload JSONB`, `actor_user_id`, `created_at`.

### `human_call_transfers`
`id`, `tenant_id`, `call_id`, `transfer_type`, `source_agent_id`, `target_reference`, `status`, `provider_reference`, `created_at`, `completed_at`.

### `call_dispositions`
`id`, `tenant_id`, `code`, `label`, `category`, `requires_note`, `requires_follow_up`, `terminal_for_campaign`, `enabled`, timestamps.

### `human_call_wrapups`
`id`, `tenant_id`, `call_id`, `agent_user_id`, `disposition_id`, `notes`, `completed_at`, timestamps.

### `callcenter_followups`
`id`, `tenant_id`, `contact_id`, `call_id`, `assigned_user_id`, `assigned_team_id`, `due_at`, `status`, `reason`, `notes`, timestamps.

### `callcenter_monitoring_sessions`
`id`, `tenant_id`, `call_id`, `supervisor_user_id`, `mode`, `status`, `started_at`, `ended_at`, `audit_reference`.

### `callcenter_routing_rules`
`id`, `tenant_id`, `queue_id`, `rule_type`, `rule_config JSONB`, `priority`, `enabled`, timestamps.

### `callcenter_audit_log`
`id`, `tenant_id`, `actor_user_id`, `action`, `resource_type`, `resource_id`, `metadata JSONB`, `created_at`.

## 18. API Contracts (Suggested)

**Presence**
- `GET /api/v1/callcenter/presence/me`
- `PATCH /api/v1/callcenter/presence/me`
- `GET /api/v1/callcenter/presence/team`
- `POST /api/v1/callcenter/presence/{user_id}/override`

**Queues**
- `GET/POST /api/v1/callcenter/queues`
- `GET/PATCH /api/v1/callcenter/queues/{queue_id}`
- `POST /api/v1/callcenter/queues/{queue_id}/pause`
- `POST /api/v1/callcenter/queues/{queue_id}/resume`
- `GET /api/v1/callcenter/queues/{queue_id}/members`
- `POST /api/v1/callcenter/queues/{queue_id}/members`

**Inbound**
- `POST /api/v1/callcenter/inbound/route`
- `POST /api/v1/callcenter/inbound/{call_id}/accept`
- `POST /api/v1/callcenter/inbound/{call_id}/decline`

**Outbound and call state**
- `POST /api/v1/callcenter/calls/outbound`
- `GET /api/v1/callcenter/calls/{call_id}`
- `POST /api/v1/callcenter/calls/{call_id}/hangup`

**Controls**
- `POST /api/v1/callcenter/calls/{call_id}/mute`
- `POST /api/v1/callcenter/calls/{call_id}/unmute`
- `POST /api/v1/callcenter/calls/{call_id}/hold`
- `POST /api/v1/callcenter/calls/{call_id}/resume`
- `POST /api/v1/callcenter/calls/{call_id}/transfer`
- `POST /api/v1/callcenter/calls/{call_id}/consult`
- `POST /api/v1/callcenter/calls/{call_id}/conference`
- `POST /api/v1/callcenter/calls/{call_id}/dtmf`

**Wrap-up and follow-ups**
- `POST /api/v1/callcenter/calls/{call_id}/wrapup`
- `GET/POST /api/v1/callcenter/dispositions`
- `PATCH /api/v1/callcenter/dispositions/{disposition_id}`
- `GET/POST /api/v1/callcenter/followups`
- `PATCH /api/v1/callcenter/followups/{followup_id}`
- `POST /api/v1/callcenter/followups/{followup_id}/complete`

**Supervisor and history**
- `GET /api/v1/callcenter/supervisor/dashboard`
- `POST /api/v1/callcenter/calls/{call_id}/monitor`
- `POST /api/v1/callcenter/monitoring/{session_id}/stop`
- `POST /api/v1/callcenter/calls/{call_id}/whisper`
- `POST /api/v1/callcenter/calls/{call_id}/barge`
- `GET /api/v1/callcenter/history`
- `GET /api/v1/callcenter/history/{call_id}`
- `GET /api/v1/callcenter/history/{call_id}/events`

All endpoints must enforce tenant and permission scope, validate provider capability and state, rate-limit sensitive actions and emit audit events.

## 19. Provider Adapter Contract

Keep provider-specific code out of the call-center domain. Capability registry may include inbound/outbound, caller ID, mute, hold, transfer, consult, conference, DTMF, recording, monitoring, whisper, barge and callbacks.

Adapter interface (where supported):
`capabilities()`, `initiate_outbound()`, `accept_inbound()`, `reject_inbound()`, `hangup()`, `mute()`, `unmute()`, `hold()`, `resume()`, `transfer()`, `consult()`, `conference()`, `send_dtmf()`, `start_monitoring()`, `stop_monitoring()`, `verify_webhook()`, `normalize_event()`.

Unsupported functions must be disabled and explained, never simulated.

## 20. Security and Compliance

- Strict tenant isolation at API, query, event and storage layers.
- Server-side RBAC.
- Encryption at rest and in transit.
- Secret manager/env injection; never commit credentials.
- Webhook signature validation and replay protection.
- Consent, DNC/opt-out and calling-window checks.
- Recording disclosure and jurisdictional configuration.
- Secure recording/transcript storage.
- Mask PII in logs.
- Audit recording access and supervisory actions.
- Retention and deletion workflows.
- Rate limiting and concurrency limits.
- No covert monitoring.
- Clearly document tenant responsibility for legal configuration.

## 21. Observability

Metrics: inbound calls, routed calls, answered calls, abandoned calls (defined calculation), queue wait percentiles, agent occupancy (documented formula), transfers and failures, outbound initiation success, provider callback latency, realtime health, wrap-up completion, overdue follow-ups and recording/transcription errors.

Structured logs must include correlation IDs, tenant ID where safe, call IDs, provider event IDs and state transitions, without secrets or unnecessary PII.

Alerts: provider outage, queue saturation, callback lag, realtime degradation, stale presence, recording pipeline failure, transfer failures and abnormal call-initiation volume.

## 22. Suggested Frontend Structure

```text
src/app/(app)/call-center/
  workspace/page.tsx
  queues/page.tsx
  team/page.tsx
  history/page.tsx
  followups/page.tsx
  supervisor/page.tsx
  settings/page.tsx

src/components/call-center/
  AgentPresence.tsx
  DialPad.tsx
  ActiveCallPanel.tsx
  IncomingCallToast.tsx
  QueueList.tsx
  ContactContextPanel.tsx
  CallNotes.tsx
  DispositionSelector.tsx
  FollowUpScheduler.tsx
  TransferDialog.tsx
  ConsultTransferDialog.tsx
  SupervisorDashboard.tsx
  MonitoringControls.tsx
  CallHistoryTable.tsx
  ProviderStatus.tsx
  AIAssistPanel.tsx

src/hooks/
  useAgentPresence.ts
  useCallState.ts
  useRealtimeCallCenter.ts
  useQueue.ts
  useFollowups.ts

src/lib/callcenter/
  api.ts
  state-machine.ts
  permissions.ts
  provider-capabilities.ts
  event-normalizer.ts
```

Adapt to the repository; reuse existing auth, tenant middleware, UI and tokens.

## 23. Suggested Backend Structure

```text
backend/callcenter/
  routes/ presence.py queues.py inbound.py outbound.py calls.py transfers.py wrapups.py followups.py supervisor.py history.py
  services/ presence_service.py routing_service.py queue_service.py call_service.py transfer_service.py wrapup_service.py followup_service.py monitoring_service.py crm_context_service.py
  adapters/ base.py registry.py provider_adapter.py
  events/ publisher.py consumer.py schemas.py
  models/ team.py queue.py presence.py call.py participant.py transfer.py disposition.py followup.py audit.py
  tests/
```

## 24. Testing

**Unit:** Presence transitions, routing, queue timeout, transfers, disposition, follow-up, permissions, normalization, idempotency, tenant scoping.

**Integration:** Provider sandbox, webhook signature/replay, queue assignment, call controls, realtime events, CRM context, recording access.

**Functional:** Login/presence, inbound accept, outbound click-to-call, mute/hold/resume, transfer, overflow, wrap-up, follow-up, supervisor dashboard and authorized monitoring.

**Security:** Cross-tenant access, unauthorized monitoring, recording restrictions, DNC/opt-out, forged/replayed callbacks, rate limits, PII leakage and session conflicts.

**Reliability:** Provider timeout, realtime reconnect, duplicate/out-of-order events, stale presence, worker restart, transfer failure, reconciliation and queue races.

## 25. UX Acceptance Criteria

- Agent can identify presence and connection health.
- Incoming call details are permission-scoped.
- Call controls are accessible and keyboard-operable.
- Pending controls are clearly labelled.
- Call state is not falsely presented as confirmed.
- CRM context is available without unnecessary navigation.
- Wrap-up is clear and efficient.
- Follow-up timezone is explicit.
- Supervisor view is permission-scoped.
- Unsupported capabilities are explained.
- Monitoring and recording indicators are consistent with policy.
- Responsive layout preserves essential call controls.

## 26. Subphase Breakdown

### 15.1 — Architecture and Domain Contracts
Review Phase 14; define state machines, permissions, adapters and migration plan.  
**Gate:** Contracts and permission model reviewed.

### 15.2 — Teams, Membership and Presence
Teams, membership, presence state machine, lease/heartbeat, stale reconciliation and UI.  
**Gate:** Presence tests pass.

### 15.3 — Queues and Routing Configuration
Queue CRUD, routing strategy, skills, business hours, overflow and fallback.  
**Gate:** Routing simulations pass.

### 15.4 — Inbound Routing and Acceptance
Webhook validation, queue resolution, agent eligibility, assignment, notifications and reconciliation.  
**Gate:** Sandbox inbound scenarios pass.

### 15.5 — Workspace and Outbound Dialer
Workspace, CRM context, keypad, click-to-call, state, controls and history.  
**Gate:** Agent workflow passes.

### 15.6 — Transfer and Consultation
Blind/consult transfer, conference where supported, recovery and history.  
**Gate:** Provider capability matrix tested.

### 15.7 — Disposition, Wrap-Up and Follow-Ups
Disposition settings, notes, wrap-up and callback task lifecycle.  
**Gate:** CRM/task lifecycle verified.

### 15.8 — Supervisor Console and AI Assist
Team view, queue controls, authorized monitoring/coaching and knowledge/script assistance.  
**Gate:** Permissions and audit verified.

### 15.9 — Recording, Observability, Security and QA
Recording/transcription policies, access, metrics, alerts, end-to-end QA, documentation and sign-off.  
**Gate:** Phase 15 sign-off.

## 27. Developer Execution Rules

1. Do not skip subphases.
2. Do not implement Phase 16 scope prematurely.
3. Do not bypass Phase 14 controls.
4. Do not create a parallel call-state engine.
5. Never fabricate provider capabilities.
6. Do not leak PII in broad events or logs.
7. Do not silently enable recording or monitoring.
8. No production rollout without QA/security/sign-off.
9. Update migrations, tests, API documentation and operational notes.
10. Inspect repository architecture before file changes.
11. Reuse existing components, tokens and tenant middleware.
12. Make operations idempotent or recoverable.
13. Validate, deduplicate and reconcile provider events.
14. Audit all supervisor actions.
15. Phase 16 is blocked until Phase 15 sign-off.

## 28. Final Sign-Off Checklist

- [ ] Phase 14 integration reviewed
- [ ] Roles and permissions verified
- [ ] Teams and presence verified
- [ ] Presence recovery verified
- [ ] Queue and routing verified
- [ ] Inbound call scenarios pass
- [ ] Outbound calling scenarios pass
- [ ] Call controls pass
- [ ] Transfer paths pass
- [ ] CRM context and tenant isolation verified
- [ ] Disposition/wrap-up verified
- [ ] Follow-ups verified
- [ ] Supervisor console verified
- [ ] Monitoring/recording policy verified
- [ ] AI-assist disclosure and permissions verified
- [ ] Realtime security verified
- [ ] Webhook security verified
- [ ] Reliability/performance tests pass
- [ ] Security review completed
- [ ] Documentation updated
- [ ] Formal Phase 15 sign-off recorded

## 29. Sign-Off Record

- Phase: 15 — Human Call Center
- Reviewer:
- Date:
- Build/commit:
- Provider/environment:
- Test report:
- Security review:
- Open issues:
- Approved: Yes / No
- Notes:

**Phase 16 — Call Intelligence may begin only after Phase 15 is formally approved.**
