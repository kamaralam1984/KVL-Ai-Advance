# KVL AI CALL — PHASE 14
# Auto Dialing Engine
## Detailed Product, Architecture, Development, QA & Sign-Off Specification

**Project:** KVL AI CALL  
**Phase:** 14 of 20  
**Module:** Auto Dialing Engine  
**Status:** Specification / implementation blueprint  
**Dependency gates:** Phases 8–13 must be completed, tested and signed off: AI Real-Time Voice Engine, AI Brain & Knowledge Base, AI Personality & Agent Builder, Voice Design Studio, AI Call Testing Lab and Campaign Management.

---

## 1. Phase Objective

Build a robust, policy-driven **Auto Dialing Engine** that executes approved campaigns from Phase 13, dispatches eligible contacts through configured telephony providers, coordinates call sessions with the AI runtime, records call outcomes and supports safe execution controls.

The Auto Dialing Engine is the execution layer. It must consume approved campaign, audience, schedule, agent-version and attempt-policy snapshots; enforce eligibility and contact restrictions at execution time; and orchestrate dialing only through approved provider integrations.

### Primary outcomes
1. Execute approved campaigns according to their immutable campaign configuration and policies.
2. Manage eligible campaign contacts and execution jobs.
3. Provide controlled dial dispatch and worker orchestration.
4. Integrate with telephony provider adapters.
5. Connect calls to the Phase 8 runtime and approved Phase 10 agent/version.
6. Enforce consent, suppression, opt-out, time-zone/contact-window, rate and resource limits.
7. Track attempt state and call outcomes.
8. Handle retry policies and safe termination.
9. Provide pause, resume, cancel and emergency-stop controls.
10. Support configurable execution modes without bypassing compliance safeguards.
11. Provide real-time campaign execution status and operational monitoring.
12. Handle provider callbacks/webhooks, idempotency and reconciliation.
13. Provide tenant-scoped RBAC, audit, privacy and security.
14. Complete QA, reliability and sign-off before Phase 15.

**Important:** Auto dialing is not permission to contact any number. Campaign eligibility, consent/opt-out, applicable law, provider restrictions and contact-window policies must be enforced. The system must support a safe operational posture and be configurable for lawful use.

---

## 2. Scope & Boundaries

### Included
- Campaign execution service.
- Queue and dispatch architecture.
- Contact eligibility revalidation.
- Execution mode configuration.
- Provider adapter contracts.
- Call attempt lifecycle.
- Phase 8 runtime integration.
- Agent/version snapshot integration.
- Call result/disposition handling.
- Retry and cooldown policy enforcement.
- Campaign pacing/resource limits.
- Concurrency and tenant quotas.
- Provider callbacks/webhooks.
- Campaign execution dashboard.
- Live execution controls.
- Operational error handling.
- Reconciliation jobs.
- Audit logs.
- Security, privacy, compliance and QA.

### Out of scope (reserved for later phases)
- Full human operator/call-center workbench (Phase 15).
- Advanced call intelligence, scoring and transcription analysis (Phase 16).
- Workflow automation engine (Phase 17).
- Enterprise analytics/reporting suite (Phase 18).
- Billing and usage monetization (Phase 19).
- Final production launch and broad compliance/security certification (Phase 20).

Phase 14 may provide integration hooks for those modules but must not duplicate their primary functionality.

---

## 3. Execution Modes & Configuration

The engine should support configurable execution modes through provider capability declarations and tenant/campaign policy. Do not assume a mode is universally available or legally appropriate.

### Mode options (architecture support)
1. **Controlled Sequential Dispatch** — dispatch one eligible job at a time or within a small configured limit.
2. **Limited Parallel Dispatch** — dispatch a bounded number of concurrent attempts according to tenant, provider and campaign limits.
3. **Preview / Dry Run** — evaluate eligibility and queue configuration without placing calls.
4. **Test Sandbox Mode** — execute only against approved sandbox/test destinations and credentials.

Do not implement predictive dialing based on speculative human-answer estimation or attempt to evade regulatory limits. Any pacing or concurrency policy must be transparent, bounded, configurable, audited and subject to legal/provider constraints.

### Execution configuration
- Execution mode.
- Provider route / resource.
- Campaign-level max concurrency.
- Tenant-level concurrency ceiling.
- Provider-level concurrency ceiling.
- Campaign budget/cost limit where reliable usage data is available.
- Max execution duration.
- Maximum eligible attempts per contact.
- Contact-window enforcement.
- Retry policy.
- Pause/resume behavior.
- Graceful drain behavior.
- Queue priority.
- Approved agent version.
- Agent runtime configuration snapshot.

---

## 4. Campaign Execution Lifecycle

### Campaign execution states
- `prepared`
- `queued`
- `starting`
- `running`
- `pausing`
- `paused`
- `draining`
- `stopping`
- `completed`
- `cancelled`
- `failed`
- `needs_attention`

### Contact job states
- `eligible`
- `queued`
- `reserved`
- `dispatching`
- `provider_pending`
- `ringing` (only if provider supplies this status)
- `connected` (provider-confirmed)
- `runtime_starting`
- `in_call`
- `completed`
- `retry_pending`
- `excluded`
- `failed`
- `cancelled`
- `expired`

State transitions must be centralized and validated server-side. Provider statuses may differ; map them into the platform's canonical states while retaining a safe provider status reference.

---

## 5. Execution Workflow

### Step 1 — Campaign Execution Readiness
Before execution:
- Campaign is approved.
- Approved campaign version exists.
- Audience snapshot exists.
- Agent version is immutable and approved.
- Required Phase 12 test evidence is present according to tenant policy.
- Provider integration is configured and healthy enough for execution.
- Provider capabilities and limitations are verified.
- Campaign schedule and contact windows are valid.
- Attempt policy is validated.
- Suppression and consent sources are available.
- Tenant and campaign limits are configured.
- Cost/budget guardrails are configured if supported.
- Campaign has not been cancelled or materially changed.

### Step 2 — Execution Preview / Dry Run
Show:
- Campaign version.
- Audience snapshot.
- Total records.
- Currently eligible records.
- Excluded records and reasons.
- Missing consent or eligibility data.
- Unknown time zones.
- Provider route.
- Agent/version.
- Execution mode.
- Limits and guardrails.
- Schedule.
- Estimated resources only if based on a defensible calculation; label estimates.

Dry-run must not initiate any telephony call.

### Step 3 — Start Authorization
- User with permission confirms start.
- Start request includes an idempotency key.
- Execution snapshot is created.
- Start action is audited.
- Engine begins dispatch only after all checks succeed.
- If checks fail, display blocking errors.

### Step 4 — Queue Creation
- Generate contact execution jobs from the approved audience snapshot.
- Revalidate eligibility.
- Apply deduplication.
- Exclude suppression, opt-out, invalid or ineligible records.
- Preserve campaign ordering/prioritization policy.
- Create queue records and counts.
- Queue creation must be transactional or recoverable.

### Step 5 — Dispatch
- Worker reserves an eligible job.
- Revalidates eligibility and contact window immediately before dispatch.
- Checks concurrency, quotas, provider health, campaign status and emergency-stop state.
- Creates an idempotent attempt record.
- Dispatches through the selected provider adapter.
- Updates state and records provider correlation ID.
- Never bypass last-moment eligibility checks.

### Step 6 — Call Session Integration
- Provider confirms call status through callbacks/events.
- Runtime session starts only at the appropriate provider-confirmed state and supported call topology.
- Connect approved agent version and configuration.
- Apply consent, disclosure, opt-out, policy and runtime constraints.
- Record safe events and outcome.

### Step 7 — Outcome & Disposition
- Collect provider outcome.
- Collect runtime/session outcome when available.
- Store disposition and required fields.
- Mark attempt complete.
- Update contact's campaign execution state.
- Determine retry eligibility using policy and suppression.
- Reconcile inconsistencies.

### Step 8 — Campaign Completion
Campaign may complete when:
- No eligible jobs remain queued/reserved for dispatch, and
- Active attempts have completed or been handled under the drain policy, and
- Remaining jobs are explicitly expired, excluded or cancelled according to policy.

Do not silently drop queued or active jobs.

---

## 6. Queue & Job Management

### Queue requirements
- Tenant-aware queues or equivalent isolation.
- Campaign and provider resource limits.
- Fairness across tenants.
- Bounded concurrency.
- Priority policy.
- Idempotent dispatch.
- Job lease/reservation mechanism.
- Lease expiry and recovery.
- Retry classification.
- Dead-letter/error queue for repeated non-recoverable failures.
- Queue observability.
- Pause and drain controls.

### Contact job fields
- Job ID.
- Tenant ID.
- Campaign ID/version.
- Audience snapshot ID.
- CRM record reference.
- Contact eligibility snapshot/reference.
- Execution priority.
- Job state.
- Attempt count.
- Next eligible time.
- Reserved worker.
- Lease expiry.
- Idempotency key.
- Created/updated timestamps.

### Reservation and concurrency
- Workers must reserve jobs atomically.
- Avoid double-dispatch under concurrent workers.
- Use a lease or transactional locking strategy.
- Recover orphaned reservations.
- Respect campaign, tenant, provider and global limits.
- Concurrency limit changes must be auditable and take effect safely.

---

## 7. Contact Eligibility & Compliance Revalidation

Revalidate at queue creation and again immediately before dispatch.

### Eligibility checks
- Consent and permitted purpose.
- Opt-out/DNC/suppression.
- Contact status and validity.
- Campaign-specific exclusions.
- Duplicate active attempts.
- Maximum attempts.
- Minimum interval/cooldown.
- Daily attempt cap.
- Contact local time/contact window.
- Campaign schedule.
- Tenant policy.
- Provider/region restrictions.
- Agent/campaign approval validity.
- Campaign active state.
- Emergency stop.
- Budget/resource limits.

### Exclusion reasons
Use structured codes, for example:
- `NO_VALID_CONSENT`
- `OPTED_OUT`
- `DNC_SUPPRESSED`
- `INVALID_CONTACT`
- `UNKNOWN_TIMEZONE`
- `OUTSIDE_CONTACT_WINDOW`
- `MAX_ATTEMPTS_REACHED`
- `COOLDOWN_ACTIVE`
- `DUPLICATE_ACTIVE_ATTEMPT`
- `CAMPAIGN_NOT_APPROVED`
- `CAMPAIGN_PAUSED`
- `PROVIDER_LIMIT`
- `TENANT_LIMIT`
- `POLICY_BLOCK`
- `CONTACT_NOT_ELIGIBLE`

Use explicit policy to handle unknown/missing data; never infer consent.

---

## 8. Provider Integration Architecture

### Provider adapter contract
Provider adapters should expose normalized operations where supported:
- Capability discovery.
- Health/status.
- Initiate call.
- Retrieve call status.
- Terminate call.
- Receive and verify callbacks.
- Map provider statuses.
- Map provider errors.
- Usage/cost data where supported.
- Test/sandbox mode.
- Provider resource and rate limits.

### Capability registry
Each provider/resource should declare and verify:
- Outbound call support.
- Inbound call support (if relevant).
- Call status events.
- Callback/webhook support.
- Termination support.
- Audio bridge topology.
- Streaming audio support.
- Runtime connection compatibility.
- DTMF support (if needed).
- Transfer/handoff support (future or provider-specific).
- Call recording availability and permissions.
- Regional restrictions.
- Test/sandbox capability.
- Rate/concurrency limits.
- Authentication type.
- Capability verification timestamp.

Do not assume capability parity across providers. Unsupported features must be disabled or clearly marked.

### Provider adapter isolation
- Provider-specific SDK and payloads remain in adapters.
- Engine uses canonical provider interface.
- Credentials remain server-side.
- Adapter errors must map to safe canonical errors.
- Provider secrets must never be returned in frontend responses or logs.

---

## 9. Attempt Lifecycle & Call State

### Attempt states
- `created`
- `dispatching`
- `provider_pending`
- `ringing` (only if verified)
- `answered` (provider-confirmed)
- `runtime_connecting`
- `in_call`
- `terminating`
- `completed`
- `failed`
- `cancelled`
- `unknown`

### Attempt record
- Attempt ID.
- Tenant.
- Campaign and version.
- Job ID.
- CRM record reference.
- Provider/resource.
- Provider call ID.
- Agent version.
- Runtime session ID.
- Attempt number.
- Started/ended timestamps.
- Duration metrics (verified).
- Status.
- Outcome/disposition.
- Safe error code.
- Correlation IDs.
- Retry decision.
- Consent/eligibility check references.
- Configuration snapshot reference.

### State reconciliation
- Provider callbacks can be delayed, duplicated or reordered.
- Apply event timestamp and sequence/correlation logic where supported.
- Make updates idempotent.
- Reconcile periodically with provider status where API capability exists.
- Detect orphaned attempts.
- Never let late events restart cancelled campaigns or jobs.

---

## 10. Runtime Integration (Phase 8)

### Integration contract
- Start runtime only when call topology and provider state permit.
- Bind immutable Phase 10 agent version.
- Bind Phase 11 voice profile through agent snapshot.
- Use Phase 9 knowledge collection configuration.
- Pass only necessary contact/campaign context.
- Use structured context, not arbitrary database dumps.
- Apply runtime session limits.
- Handle runtime startup failures.
- Terminate runtime when call ends.
- Coordinate provider and runtime state.
- Store correlation IDs.

### Runtime failure policy
If runtime fails:
- Apply campaign policy for safely terminating, retrying or transferring only where configured and supported.
- Do not leave a call unattended or indefinitely connected.
- Ensure termination controls and timeout behavior.
- Record failure and safe diagnostics.
- Avoid automatic retries for policy-sensitive failures unless explicitly allowed.

---

## 11. Retry, Cooldown & Disposition Policy

Retries are policy-driven, bounded and compliance-aware.

### Retry policy configuration
- Maximum attempts per contact.
- Attempt interval.
- Daily limit.
- Retryable outcomes.
- Non-retryable outcomes.
- Cooldown period.
- Contact-window rules.
- Campaign expiration.
- Stop on opt-out.
- Stop on consent invalidation.
- Stop after successful outcome.
- Stop after manual review.
- Retry decision audit.

### Outcome categories (configurable)
- No answer.
- Busy.
- Provider failure.
- Voicemail outcome (only if detection capability is verified; avoid unsupported assumptions).
- Answered/connected.
- Completed goal.
- Not interested.
- Follow-up requested.
- Invalid number.
- Opt-out.
- Do-not-contact.
- Wrong contact.
- Escalation/handoff.
- Technical failure.
- Unknown.

Outcome definitions must be tenant-configurable with validated mappings. Opt-out/DNC and consent-related outcomes must be non-retryable by default and suppress future attempts.

### Retry decision service
- Input: attempt outcome, policy snapshot, eligibility state, current campaign state.
- Output: retry/no retry, reason, next eligible time.
- Persist decision.
- Enforce revalidation at next dispatch.
- Prevent unlimited retries.

---

## 12. Pacing, Limits & Resource Guardrails

Pacing is a bounded operational policy, not an optimization that bypasses contact or provider restrictions.

### Guardrails
- Campaign maximum concurrent attempts.
- Tenant maximum concurrent attempts.
- Provider/resource maximum concurrency.
- Global emergency limit.
- Campaign max attempts.
- Contact max attempts.
- Campaign execution duration.
- Provider rate limit.
- Queue depth limit.
- Resource/cost budget where measurable.
- Per-region restrictions.
- Contact windows.
- Pause/stop behavior.

### Guardrail behavior
- Stop or pause dispatch when a limit is reached.
- Keep active attempts governed by configured drain/termination policy.
- Alert authorized operators.
- Record limit events.
- Never automatically increase limits to overcome throttling.
- Use provider retry/backoff guidance where applicable.
- No bypass or evasion of provider/regulatory controls.

---

## 13. Pause, Resume, Stop & Emergency Controls

### Campaign controls
- Pause dispatch.
- Resume dispatch.
- Drain queue.
- Cancel campaign.
- Stop selected attempt only if permissions and provider capability allow.
- Emergency stop.

### Pause behavior
- Stop new job dispatch.
- Keep active calls under configured policy.
- Display active attempt count.
- Allow safe drain or terminate based on explicit policy and capability.
- Persist pause reason and actor.

### Resume behavior
- Revalidate campaign, audience eligibility, schedule, provider health and limits.
- Resume only after authorized action.
- No automatic resume after emergency stop unless specifically authorized.

### Cancel behavior
- Stop dispatch.
- Mark queued jobs cancelled or retain them according to explicit cancellation policy.
- Handle active calls safely.
- Record cancellation reasons.
- Do not allow late provider callbacks to requeue cancelled jobs.

### Emergency stop
- Tenant-level and platform-level capability as authorized.
- Stop new dispatch immediately.
- Trigger configured handling for active attempts.
- Clear, auditable status.
- Require explicit authorized recovery action.
- Protect against accidental UI activation with confirmation and role checks.

---

## 14. Campaign Execution Dashboard

### Campaign execution view
- Campaign name/version.
- Execution state.
- Agent version.
- Provider route.
- Queue status.
- Eligible / excluded / queued / active / completed / failed / retry-pending counts.
- Active attempt count.
- Concurrency usage.
- Limit status.
- Provider health.
- Runtime health.
- Recent events.
- Pause/resume/stop controls.
- Time elapsed.
- Last update time.
- Execution errors and warnings.

### Real-time updates
Use WebSocket, SSE or established realtime architecture:
- Execution state.
- Queue changes.
- Attempt status.
- Limit events.
- Provider errors.
- Runtime errors.
- Campaign controls.
- Summary metrics.

Realtime connection failures should degrade gracefully to polling; do not show stale data as live.

### Contact attempt list
Display permission-controlled, redacted data:
- Contact reference.
- Attempt number.
- State.
- Outcome.
- Last update.
- Retry status.
- Exclusion/error reason.
- Call/provider reference where permitted.

---

## 15. Execution Reports & Outcomes (Operational)

Phase 14 may display operational counts based on real execution records, but advanced analytics remain Phase 16/18.

### Operational summary
- Total jobs created.
- Eligible jobs.
- Excluded jobs.
- Dispatched attempts.
- Provider-confirmed outcomes.
- Completed attempts.
- Failed attempts.
- Cancelled attempts.
- Retry-pending jobs.
- Opt-out events.
- Limit events.
- Campaign duration.
- Provider/runtime error counts.

Metrics must define their meaning, distinguish attempt count from contact count, and avoid double-counting callbacks or retries.

---

## 16. Webhooks & Provider Callbacks

### Callback requirements
- Signature verification where provider supports it.
- Timestamp/replay protection.
- Idempotency.
- Safe parsing and validation.
- Provider event mapping.
- Tenant/campaign correlation.
- Callback audit.
- Rate limiting.
- Retry behavior.
- Error isolation.

### Callback flow
1. Receive callback.
2. Verify signature and source.
3. Validate payload.
4. Resolve provider call ID/correlation ID.
5. Deduplicate event.
6. Map event to canonical state.
7. Update attempt/job/campaign.
8. Trigger runtime orchestration where applicable.
9. Publish realtime event.
10. Store safe event record.

Callbacks must not accept arbitrary tenant identifiers as authority. Resolve tenant context from server-side records and verified provider identifiers.

---

## 17. APIs (Proposed)

All endpoints must be tenant-scoped, RBAC-enforced, audited as appropriate, rate-limited and idempotent.

### Execution
```text
POST   /api/v1/campaigns/{campaign_id}/execution/preview
POST   /api/v1/campaigns/{campaign_id}/execution/start
GET    /api/v1/campaigns/{campaign_id}/execution
POST   /api/v1/campaigns/{campaign_id}/execution/pause
POST   /api/v1/campaigns/{campaign_id}/execution/resume
POST   /api/v1/campaigns/{campaign_id}/execution/drain
POST   /api/v1/campaigns/{campaign_id}/execution/cancel
POST   /api/v1/campaigns/{campaign_id}/execution/emergency-stop
GET    /api/v1/campaigns/{campaign_id}/execution/events
GET    /api/v1/campaigns/{campaign_id}/execution/summary
```

### Jobs and attempts
```text
GET    /api/v1/campaigns/{campaign_id}/jobs
GET    /api/v1/campaigns/{campaign_id}/jobs/{job_id}
POST   /api/v1/campaigns/{campaign_id}/jobs/{job_id}/cancel
GET    /api/v1/campaigns/{campaign_id}/attempts
GET    /api/v1/attempts/{attempt_id}
POST   /api/v1/attempts/{attempt_id}/terminate
```

### Provider management
```text
GET    /api/v1/telephony/providers/capabilities
GET    /api/v1/telephony/resources
POST   /api/v1/telephony/resources/{resource_id}/validate
GET    /api/v1/telephony/resources/{resource_id}/health
```

### Callbacks
```text
POST   /api/v1/webhooks/telephony/{provider_key}
```

Callback URLs must be provider-specific, verified and protected. The path above is illustrative; actual webhook security must be implemented.

### Limits
```text
GET    /api/v1/execution/limits
GET    /api/v1/campaigns/{campaign_id}/execution/limits
```

Use established API patterns, response envelopes, pagination and error handling. Do not duplicate existing provider or campaign endpoints.

---

## 18. Proposed Database Schema

Adapt to existing migrations and established entities.

### `campaign_execution_runs`
- `id`
- `tenant_id`
- `campaign_id`
- `campaign_version_id`
- `audience_snapshot_id`
- `agent_version_id`
- `provider_resource_id`
- `execution_mode`
- `status`
- `execution_config` (JSONB)
- `limit_snapshot` (JSONB)
- `started_by`
- `started_at`
- `paused_at`
- `ended_at`
- `created_at`
- `updated_at`

### `campaign_execution_jobs`
- `id`
- `tenant_id`
- `execution_run_id`
- `campaign_id`
- `crm_record_id`
- `audience_record_id`
- `status`
- `priority`
- `attempt_count`
- `next_eligible_at`
- `reserved_worker_id`
- `lease_expires_at`
- `idempotency_key`
- `exclusion_reason`
- `created_at`
- `updated_at`

### `call_attempts`
- `id`
- `tenant_id`
- `execution_run_id`
- `campaign_id`
- `job_id`
- `crm_record_id`
- `attempt_number`
- `provider_resource_id`
- `provider_call_id`
- `agent_version_id`
- `runtime_session_id`
- `status`
- `outcome`
- `safe_error_code`
- `started_at`
- `ended_at`
- `duration_ms` nullable
- `retry_decision` (JSONB)
- `eligibility_snapshot` (JSONB)
- `correlation_id`
- `created_at`
- `updated_at`

### `provider_events`
- `id`
- `tenant_id`
- `provider_resource_id`
- `provider_event_id` nullable
- `provider_call_id`
- `event_type`
- `canonical_status`
- `occurred_at`
- `received_at`
- `safe_payload` (JSONB)
- `signature_verified`
- `deduplication_key`

### `execution_event_log`
- `id`
- `tenant_id`
- `execution_run_id`
- `campaign_id`
- `attempt_id` nullable
- `job_id` nullable
- `event_type`
- `actor_id` nullable
- `safe_metadata` (JSONB)
- `occurred_at`
- `correlation_id`

### `execution_limits`
- `id`
- `tenant_id` nullable (platform/tenant scope)
- `scope_type`
- `scope_id` nullable
- `limits_config` (JSONB)
- `version`
- `updated_by`
- `updated_at`

### `execution_control_requests`
- `id`
- `tenant_id`
- `execution_run_id`
- `action`
- `requested_by`
- `reason`
- `status`
- `created_at`
- `completed_at`

### Schema requirements
- Tenant isolation.
- Foreign keys and indexes.
- Idempotency and deduplication.
- State-transition audit.
- Transactional job reservation.
- Snapshot references.
- Sensitive payload redaction.
- Retention and deletion policy.
- RLS where platform architecture uses it.

---

## 19. Frontend Architecture (Suggested)

```text
frontend/
  app/
    campaigns/
      [campaignId]/
        execution/
          page.tsx
          events/page.tsx
          jobs/page.tsx
          attempts/page.tsx
  components/execution/
    ExecutionPreview.tsx
    ExecutionStartConfirmation.tsx
    CampaignExecutionConsole.tsx
    ExecutionStatusHeader.tsx
    ExecutionQueueSummary.tsx
    ExecutionLimitsPanel.tsx
    ProviderHealthPanel.tsx
    RuntimeHealthPanel.tsx
    CampaignControlBar.tsx
    PauseConfirmation.tsx
    CancelConfirmation.tsx
    EmergencyStopConfirmation.tsx
    ExecutionEventTimeline.tsx
    CampaignJobsTable.tsx
    AttemptDetailPanel.tsx
    AttemptOutcomeBadge.tsx
    ExecutionRealtimeProvider.tsx
    ExecutionReportSummary.tsx
    ExecutionErrorPanel.tsx
```

### UX requirements
- Premium operational console.
- Clear distinction between paused, running, draining, stopping and failed.
- Confirmation for high-impact controls.
- Real-time status with last-updated indicator.
- No fake live data.
- Clear error and stale-data states.
- Responsive and accessible.
- Contact data redacted according to permissions.
- Clear active-call handling policy during pause/stop.

---

## 20. Backend Architecture (Suggested)

```text
backend/
  execution/
    routes/
      execution.py
      jobs.py
      attempts.py
      providers.py
      webhooks.py
    services/
      campaign_execution_service.py
      execution_preview_service.py
      queue_service.py
      job_reservation_service.py
      dispatch_service.py
      eligibility_revalidation_service.py
      attempt_service.py
      retry_policy_service.py
      execution_control_service.py
      reconciliation_service.py
      callback_service.py
      limit_service.py
      provider_health_service.py
      runtime_orchestration_service.py
    workers/
      dispatch_worker.py
      callback_worker.py
      reconciliation_worker.py
      retry_scheduler.py
    adapters/
      telephony/
        base.py
        provider_a.py
        provider_b.py
    policies/
    models/
    schemas/
    repositories/
```

### Backend requirements
- Reuse Phase 13 campaign snapshots and audience.
- Reuse Phase 8 runtime contracts.
- Reuse Phase 10 agent snapshots.
- Reuse Phase 11 voice binding through agent config.
- Reuse Phase 9 knowledge base.
- Tenant isolation.
- Idempotent dispatch.
- Atomic reservation.
- Reconciliation.
- Queue/worker monitoring.
- Structured logs.
- Provider-specific code isolated.
- Secrets server-side.
- Execution policy enforced in backend.

---

## 21. Reliability & Failure Handling

### Failure scenarios
- Provider API unavailable.
- Provider throttling.
- Provider callback delayed.
- Callback duplicate.
- Callback missing.
- Worker crash.
- Queue broker outage.
- Runtime startup failure.
- STT/LLM/TTS failure.
- Campaign paused while jobs are reserved.
- Contact eligibility changes before dispatch.
- Attempt state conflict.
- Provider status unknown.
- Reconciliation mismatch.
- Tenant or provider limit reached.

### Reliability rules
- Use idempotency keys for dispatch where supported.
- Do not retry non-idempotent provider requests blindly.
- Classify errors.
- Apply provider-specific backoff.
- Persist state before and after external operations using recoverable patterns.
- Use transactional outbox where appropriate.
- Reconcile uncertain attempts.
- Avoid duplicate calls during recovery.
- Use circuit breakers where appropriate.
- Fail closed for missing consent/eligibility and unsafe state.
- Keep active call state recoverable.
- Provide explicit unknown state instead of falsely marking completed.
- Ensure emergency stop has high priority and verified propagation.

---

## 22. Security, Privacy & Compliance

- Tenant isolation.
- RBAC and server-side authorization.
- Consent, opt-out and DNC checks at queue and dispatch time.
- Contact-window and applicable legal restrictions.
- Provider webhook signature validation.
- Replay and duplicate protection.
- Rate limits.
- Secure secret storage.
- Encryption at rest/in transit.
- PII minimization and redaction.
- Call recording controls and permissions.
- Retention policy.
- Audited exports.
- Emergency stop.
- Campaign/tenant/global limits.
- Test and production credential separation.
- No attempt to evade provider/regulatory restrictions.
- Protect against malicious provider callbacks.
- Secure worker access.
- Restrict administrative controls.
- Do not log full sensitive payloads by default.
- Comply with applicable telecom, privacy, recording, marketing and AI-disclosure laws.

---

## 23. Observability & Operational Metrics

Track real execution data:
- Execution runs started/completed/failed.
- Queue depth.
- Eligible jobs.
- Excluded jobs.
- Reserved jobs.
- Dispatch success/failure.
- Active attempts.
- Provider-confirmed outcomes.
- Runtime session success/failure.
- Callback delay.
- Callback deduplication.
- Retry count.
- Reconciliation mismatch.
- Pause/stop/emergency-stop events.
- Provider health and errors.
- Concurrency utilization.
- Limit events.
- Actual usage/cost only where provider data supports reliable calculation.

### Monitoring
- Structured logs.
- Correlation IDs.
- Traces.
- Queue/worker health.
- Provider adapter health.
- Runtime health.
- Alerts for unusual error rates, callback failures, reconciliation issues and limits.
- Avoid misleading success indicators when provider state is unknown.

---

## 24. QA & Testing Plan

### Unit tests
- Execution state machine.
- Job reservation atomicity.
- Eligibility revalidation.
- Suppression.
- Retry policy.
- Idempotency.
- Provider event mapping.
- Callback deduplication.
- Limit enforcement.
- Control actions.
- Tenant permissions.
- Reconciliation logic.

### Integration tests
- Phase 13 approved campaign snapshots.
- Audience snapshot.
- Provider sandbox adapter.
- Phase 8 runtime.
- Phase 10 agent version.
- Phase 11 voice configuration.
- Callback verification.
- Queue/worker.
- Retry scheduler.
- Reconciliation.
- Realtime dashboard.

### Functional tests
- Dry-run preview.
- Start execution in approved sandbox.
- Queue creation.
- Dispatch through sandbox provider.
- Provider callback handling.
- Runtime start/end.
- Attempt outcome.
- Retry decision.
- Pause/resume.
- Drain.
- Cancel.
- Emergency stop.
- Limit enforcement.
- Execution report.

### Security tests
- Cross-tenant access.
- Unauthorized campaign execution.
- Unauthorized control actions.
- Webhook spoofing.
- Replay attacks.
- Duplicate dispatch.
- Consent/DNC bypass.
- Contact-window bypass.
- Production/test credential isolation.
- PII exposure.
- Secret leakage.
- Worker authorization.
- Emergency stop privilege.

### Reliability tests
- Worker crash recovery.
- Queue outage.
- Provider timeout.
- Callback loss/duplication.
- Runtime failure.
- Concurrent start requests.
- Campaign pause during dispatch.
- Cancellation during active attempts.
- Reconciliation of unknown states.
- Load testing within approved sandbox constraints.

### UX/accessibility
- Responsive console.
- Keyboard navigation.
- Accessible status announcements.
- Confirmation controls.
- Stale realtime data.
- Error states.
- Clear active call counts.
- Safe emergency controls.

---

## 25. Phase 14 Subphases — Sequential Implementation

### 14.1 Execution Architecture & State Machine
- Execution state machine.
- Campaign execution snapshots.
- Attempt/job models.
- APIs.
- Tenant/RBAC.
- **Deliverable:** execution foundation.

### 14.2 Queue, Job Reservation & Worker Framework
- Queue architecture.
- Atomic reservation.
- Worker leases.
- Recovery.
- Tenant fairness and bounded concurrency.
- **Deliverable:** reliable execution queue.

### 14.3 Eligibility Revalidation & Guardrails
- Consent/suppression.
- DNC/opt-out.
- contact windows.
- Attempt limits.
- Provider/tenant/campaign limits.
- **Deliverable:** dispatch eligibility and policy service.

### 14.4 Telephony Provider Adapter & Dispatch
- Provider capability registry.
- Adapter contract.
- Sandbox dispatch.
- Idempotency and error mapping.
- **Deliverable:** controlled provider dispatch.

### 14.5 Call Attempt & Phase 8 Runtime Integration
- Provider status lifecycle.
- Runtime orchestration.
- Agent/version binding.
- Session termination.
- **Deliverable:** integrated test call execution in approved sandbox.

### 14.6 Retry, Disposition & Reconciliation
- Outcome mappings.
- Retry scheduler.
- Cooldown.
- Callback reconciliation.
- Orphan recovery.
- **Deliverable:** reliable attempt lifecycle.

### 14.7 Execution Controls & Live Monitor
- Pause/resume.
- Drain.
- Cancel.
- Emergency stop.
- Realtime monitor.
- **Deliverable:** operational campaign console.

### 14.8 Limits, Reporting & Operational Observability
- Limits.
- Queue and attempt summaries.
- Provider/runtime health.
- Logs, traces and alerts.
- **Deliverable:** operational diagnostics.

### 14.9 Security, Reliability, QA & Sign-Off
- Security.
- Privacy.
- Compliance review.
- Tenant isolation.
- Load/reliability tests in sandbox.
- Documentation.
- Resolve blocker/critical defects.
- **Deliverable:** Phase 14 sign-off.

---

## 26. Acceptance Criteria

- [ ] Phase 13 approved campaign snapshots can be consumed.
- [ ] Execution preview/dry-run does not place calls.
- [ ] Start authorization and execution snapshot are implemented.
- [ ] Queue and job reservation prevent duplicate dispatch.
- [ ] Eligibility is revalidated before dispatch.
- [ ] Consent, suppression, DNC and opt-out are enforced.
- [ ] Contact-window and attempt policy are enforced.
- [ ] Provider adapter capability validation is implemented.
- [ ] Sandbox provider dispatch integration works.
- [ ] Provider callbacks are verified, deduplicated and mapped.
- [ ] Phase 8 runtime integration works in approved sandbox.
- [ ] Immutable agent version is used.
- [ ] Attempt states are recoverable and auditable.
- [ ] Retry policy is bounded and revalidated.
- [ ] Pause/resume/drain/cancel controls work.
- [ ] Emergency stop is tested and permission-controlled.
- [ ] Tenant/provider/campaign limits are enforced.
- [ ] Reconciliation handles uncertain states.
- [ ] Execution dashboard displays real data and freshness.
- [ ] Tenant isolation and RBAC tests pass.
- [ ] Webhook security and replay tests pass.
- [ ] Reliability tests pass.
- [ ] No unresolved blocker/critical defects remain.
- [ ] Phase 14 sign-off documented before Phase 15 begins.

---

## 27. Developer Execution Rules

1. Implement **14.1 → 14.9 sequentially**.
2. Inspect and reuse Phases 8–13 before implementation.
3. Do not duplicate CRM, campaign, agent, KB, voice or runtime modules.
4. Use approved campaign, audience and agent snapshots.
5. Test telephony integration using provider-approved sandbox resources first.
6. Enforce consent, opt-out, suppression and contact windows at dispatch time.
7. Never assume missing consent means permission.
8. Keep dispatch idempotent and job reservation atomic.
9. Do not retry uncertain/non-idempotent provider calls blindly.
10. Enforce campaign, tenant, provider and global limits.
11. Ensure pause, cancel and emergency stop are reliable and audited.
12. Verify provider capabilities; do not assume feature parity.
13. Use real provider/runtime data in production UI.
14. Run unit, integration, functional, security and reliability tests per subphase.
15. Document schema, APIs, workers, queues, secrets, provider configuration and operational procedures.
16. Maintain progress logs and test evidence.
17. Resolve blocker/critical defects and obtain sign-off.
18. Do not start Phase 15 until Phase 14 acceptance criteria are verified.

---

## 28. Phase 14 Sign-Off Template

**Phase:** 14 — Auto Dialing Engine  
**Implementation status:** Pending / In Progress / Complete  
**Subphases:** 14.1–14.9  
**Build / commit:**  
**Environment:**  
**Provider sandbox:**  
**Test evidence location:**  
**Known limitations:**  
**Critical / blocker defects:**  
**Security review:** Pass / Fail / Pending  
**Tenant isolation review:** Pass / Fail / Pending  
**Consent/suppression review:** Pass / Fail / Pending  
**Reliability review:** Pass / Fail / Pending  
**QA review:** Pass / Fail / Pending  
**Product sign-off:** Pass / Fail / Pending  
**Approved to proceed to Phase 15:** Yes / No

---

## 29. Final Expected Outcome

The completed Phase 14 will provide a controlled, recoverable and policy-driven execution engine for approved campaigns. It will manage dispatch queues, eligibility checks, provider integration, AI runtime sessions, call attempts, outcomes, bounded retries, campaign controls and operational monitoring.

The engine must prioritize reliable state management, consent and suppression enforcement, safe recovery, provider compatibility and clear operational controls. It must not bypass applicable legal, provider or tenant restrictions.
