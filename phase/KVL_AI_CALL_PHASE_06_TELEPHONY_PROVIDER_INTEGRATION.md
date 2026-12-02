# KVL AI CALL — PHASE 06
# TELEPHONY & PROVIDER INTEGRATION
**Implementation Specification | Developer Execution Document**

---

## 1. Phase Objective

Build a secure, provider-agnostic telephony integration layer for KVL AI CALL. This phase connects the SaaS platform to approved telephony providers and makes it possible to configure, validate, monitor and manage telephony capabilities without coupling the core product to one vendor.

**Phase 6 is an integration foundation.** It does not implement the full AI conversation engine, autonomous campaign dialer, campaign orchestration, or call-center workflows planned in later phases. It should provide reliable telephony APIs, provider configuration, event handling, call lifecycle tracking and a test console that later phases can use.

### Completion principle
Do not mark Phase 6 complete until all subphases, integration tests, security checks, documentation, failure handling and sign-off criteria in this document are completed.

---

## 2. Product & UX Design Direction

Design the telephony screens as a **professional telecom operations console**—inspired by real network operations and call-routing equipment, not a generic AI dashboard.

- Structured panels, dense but readable operational information and clear hierarchy.
- Purposeful animations for connection state, signal/status indicators and live event updates.
- Restrained colors; avoid excessive gradients, glow effects, glassmorphism and decorative AI imagery.
- Clearly distinguish configured, connected, degraded, disconnected, test-failed and disabled states.
- Use real provider data. Never simulate a successful connection or invent call status.
- Accessible keyboard controls, responsive layout, clear labels and confirmation for sensitive actions.

---

## 3. Scope

### Included
- Telephony provider adapter architecture.
- Tenant-scoped provider configuration.
- Provider credential handling and secrets management.
- Provider capability discovery / configuration.
- Provider connectivity test.
- Approved phone-number/DID management metadata.
- Outbound call initiation API foundation (permission and eligibility checks).
- Inbound call event processing foundation.
- Call lifecycle/event state management.
- Webhook validation and replay/idempotency protection.
- Call status tracking and provider event normalization.
- Provider error handling and retry policy for safe operations.
- Call records and basic provider usage metadata.
- Provider integration diagnostics and logs.
- Test console / sandbox testing where provider permits.
- Admin permissions, audit logs, tenant isolation and documentation.

### Not included in Phase 6
- AI live voice/conversation engine (Phase 8).
- Full AI Agent builder or voice-personality system (Phases 10–11).
- Full AI call testing lab (Phase 12).
- Campaign orchestration (Phase 13).
- Predictive/automatic dialer or queue logic (Phase 14).
- Full human call-center workspace (Phase 15).
- Advanced call intelligence and analysis (Phase 16).
- Workflow automation (Phase 17).
- Full analytics/reporting (Phase 18).
- Billing and monetization engine (Phase 19).

---

## 4. Telephony Architecture

### 4.1 Recommended architecture

```text
Frontend / Admin Console
        |
        v
KVL AI CALL API Gateway
        |
        +--> Tenant & RBAC Validation
        |
        +--> Telephony Service
        |       |
        |       +--> Provider Registry
        |       +--> Provider Adapter Interface
        |       +--> Number/DID Registry
        |       +--> Call Lifecycle Service
        |       +--> Event Normalizer
        |       +--> Webhook Validator
        |       +--> Usage Metadata
        |
        +--> PostgreSQL
        +--> Redis (locks, short-lived state, rate limits)
        +--> Queue (provider event processing)
        +--> WebSocket / Realtime event delivery
        |
        v
Approved Telephony Provider / SIP Infrastructure
```

### 4.2 Integration design requirements
- Provider-specific logic must be isolated inside adapters.
- Core business logic must not directly call provider SDKs.
- Provider credentials must not be exposed to the browser.
- Provider selection must be tenant-aware and permission-checked.
- Use normalized internal states, error codes and events.
- Store provider-specific raw event payloads only as required for troubleshooting, with retention controls and sensitive-field redaction.
- Avoid placing secrets, full phone numbers or sensitive payloads in application logs.
- Do not permit unauthorized provider switching or cross-tenant provider-resource access.

---

## 5. Provider Adapter Interface

Create a stable interface that each provider adapter implements.

### Core operations
- `validateCredentials()`
- `getCapabilities()`
- `getAccountStatus()`
- `listNumbers()` (only if supported and authorized)
- `getNumberDetails()` (only if supported)
- `initiateCall()` (only after all policy and eligibility checks)
- `getCallStatus()`
- `hangupCall()` (when supported and permitted)
- `processWebhookEvent()`
- `normalizeProviderError()`

### Adapter rules
- Return normalized data structures.
- Use explicit provider capability flags; do not assume every vendor supports every feature.
- Include timeouts and bounded retries.
- Never retry a call-initiation request blindly if the provider outcome is ambiguous; reconcile by idempotency key or provider query before retrying.
- Use a provider sandbox or test destination where available.
- Do not claim a provider is connected based only on saved credentials.

---

## 6. Provider Registry & Configuration

Create a tenant-scoped provider registry.

### Provider configuration fields
- Provider ID.
- Tenant ID.
- Provider type / adapter name.
- Display name.
- Configuration status.
- Credential reference (secret-store key; not plaintext).
- Enabled capabilities.
- Environment (sandbox / production).
- Connection-test result and timestamp.
- Last event received timestamp.
- Created by / updated by.
- Created at / updated at.
- Provider-specific configuration stored in a validated, versioned schema.

### Provider status
- `not_configured`
- `configured`
- `testing`
- `connected`
- `degraded`
- `disconnected`
- `disabled`
- `error`

Status must reflect verified information and must not be manually set to `connected` without a successful validation process.

---

## 7. Provider Setup UI

Build a dedicated **Telephony → Providers** section.

### Screens and panels
1. Provider list and status cards.
2. Add provider wizard.
3. Provider configuration form.
4. Credential entry and secure save.
5. Connection test.
6. Capability summary.
7. Provider diagnostics.
8. Recent provider events.
9. Edit / disable / remove provider actions.
10. Audit history.

### Add provider wizard
- Step 1: Choose supported provider/adapter.
- Step 2: Select sandbox or production environment.
- Step 3: Enter required configuration.
- Step 4: Save credentials securely.
- Step 5: Run connectivity validation.
- Step 6: Review returned capabilities.
- Step 7: Confirm activation.

Show clear error messages and next-step guidance. Do not display secrets after saving; use masked fields and explicit rotation/update flows.

---

## 8. Credential & Secrets Security

- Store secrets in a dedicated secrets manager where available.
- If a secrets manager is not available in the deployment environment, use a documented secure encrypted storage approach with encryption keys kept outside the database.
- Encrypt credentials at rest and protect them in transit.
- Do not include credentials in frontend state, API responses, logs, analytics or error traces.
- Support credential rotation.
- Restrict secret access to the telephony service and authorized administrators.
- Audit credential creation, replacement and deletion—but never log credential values.
- Validate tenant authorization for every credential-related operation.
- Prevent credentials from being exported with tenant data.

---

## 9. Phone Numbers / DID Registry

Implement a tenant-scoped inventory of numbers or telephony resources that the provider exposes and the tenant is authorized to use.

### Number metadata
- Internal resource ID.
- Tenant ID.
- Provider ID.
- Provider resource ID.
- E.164-formatted number, where applicable.
- Display label.
- Number type, if supplied by provider.
- Inbound capability.
- Outbound capability.
- Verification / provisioning state.
- Region / country metadata, if provided.
- Assigned purpose (optional).
- Status.
- Last verified timestamp.
- Created / updated timestamps.

### Rules
- Do not assume numbers are owned, usable or compliant just because they appear in a configuration screen.
- Validate provider-side status when supported.
- Numbers may be hidden or masked according to permissions.
- Restrict assignment and usage by tenant, provider and capability.
- Do not support number spoofing or unauthorized number use.
- Follow applicable carrier, provider, country and regulatory rules.

---

## 10. Call Initiation Foundation

Provide a controlled API foundation for later modules to initiate calls.

### Preconditions
Before initiating any call, the backend must verify:
- Authenticated user/service identity.
- Tenant membership and permissions.
- Provider is enabled and in a valid state.
- Provider capability supports the requested call.
- Requested number/resource belongs to the authorized tenant/provider scope.
- Destination format and country rules are validated.
- Contact eligibility and consent/DNC restrictions from CRM are checked where applicable.
- Calling limits and rate limits are enforced.
- Required caller identity/number is authorized.
- Request has an idempotency key.
- The call is not blocked by applicable policy or regulatory controls.

**A CRM record, imported lead or phone number alone is not evidence of consent.** Calling must respect applicable consent, opt-out, Do Not Call, provider and telecom regulations. Ensure compliance obligations are reviewed before enabling production calling.

### Call-initiation request
- Tenant ID (derived from authenticated context; do not trust arbitrary client-supplied tenant ID).
- Provider ID.
- Authorized caller resource ID.
- Destination.
- Optional contact/lead ID.
- Request origin (manual/test/system).
- Idempotency key.
- Metadata (strictly validated, limited and non-sensitive).

### Response
- Internal call ID.
- Provider call ID, if returned.
- Initial normalized state.
- Accepted/failed result.
- Safe error code and message.
- Timestamp.

Do not create a false `connected` status when the provider only accepted a call request.

---

## 11. Normalized Call Lifecycle

Use a consistent internal lifecycle, while mapping provider-specific statuses into it.

Suggested states:
- `created`
- `queued`
- `initiating`
- `ringing`
- `answered`
- `in_progress`
- `completed`
- `busy`
- `no_answer`
- `failed`
- `cancelled`
- `rejected`
- `unknown`

### State rules
- Define allowed transitions and validate them.
- Preserve provider event timestamps and internal received timestamps.
- Late and out-of-order events must not incorrectly regress terminal states.
- `unknown` is not a successful state.
- Keep provider-specific raw status separately from normalized status.
- Reconciliation must be possible when provider events are missing.

---

## 12. Inbound Events & Webhooks

Create secure provider webhook endpoints.

### Webhook processing flow
1. Receive request.
2. Validate provider signature/token according to provider specification.
3. Validate timestamp / freshness when provider supports it.
4. Validate payload size and schema.
5. Identify tenant and provider mapping securely.
6. Check event idempotency / replay.
7. Persist minimal event envelope.
8. Queue processing.
9. Normalize event.
10. Update call/provider/number state.
11. Emit internal realtime event.
12. Mark processing outcome and expose safe diagnostics.

### Requirements
- Webhook endpoints must be provider-specific or safely routed using verified provider identifiers.
- Signature verification must occur before trusting payload contents.
- Use idempotent processing.
- Handle duplicate events.
- Handle out-of-order events.
- Avoid synchronous heavy work in webhook request handlers.
- Apply rate limits and request-size limits.
- Never allow webhook payloads to select another tenant's resources without validated mapping.
- Retain a dead-letter/error queue or equivalent retryable failure store.
- Provide a replay tool for authorized administrators, with audit logging.

### Normalized event types
- `provider.connection_status_changed`
- `number.status_changed`
- `call.created`
- `call.ringing`
- `call.answered`
- `call.completed`
- `call.failed`
- `call.cancelled`
- `call.recording_available` (metadata only, subject to permissions and recording policy)
- `provider.usage_updated` (when provider supplies it)

---

## 13. Call Record Foundation

Create a call record that supports future modules.

### Suggested fields
- `id`
- `tenant_id`
- `provider_id`
- `provider_call_id`
- `caller_resource_id`
- `direction`
- `destination` (protect/mask according to policy)
- `contact_id` (nullable)
- `initiated_by_user_id` (nullable)
- `source_type`
- `source_reference` (nullable)
- `normalized_status`
- `provider_status`
- `start_requested_at`
- `ring_started_at`
- `answered_at`
- `ended_at`
- `duration_seconds` (when reliable)
- `provider_error_code` (nullable)
- `safe_error_message` (nullable)
- `idempotency_key`
- `created_at`
- `updated_at`

Use database constraints and indexes for tenant scope, provider IDs, status, contact ID and time-based lookups. Do not store recording content or transcripts in this phase unless required by the integration and explicitly approved; recording storage and call intelligence belong to later phases.

---

## 14. API Specification (Suggested)

All endpoints must use authenticated access, tenant scope, RBAC, rate limits, validation and audit logging where appropriate.

### Provider management
- `GET /api/v1/telephony/providers`
- `POST /api/v1/telephony/providers`
- `GET /api/v1/telephony/providers/{provider_id}`
- `PATCH /api/v1/telephony/providers/{provider_id}`
- `POST /api/v1/telephony/providers/{provider_id}/test`
- `POST /api/v1/telephony/providers/{provider_id}/activate`
- `POST /api/v1/telephony/providers/{provider_id}/disable`
- `POST /api/v1/telephony/providers/{provider_id}/rotate-credentials`
- `DELETE /api/v1/telephony/providers/{provider_id}` (soft-delete/decommission flow where required)

### Provider capabilities & diagnostics
- `GET /api/v1/telephony/providers/{provider_id}/capabilities`
- `GET /api/v1/telephony/providers/{provider_id}/diagnostics`
- `GET /api/v1/telephony/providers/{provider_id}/events`

### Number resources
- `GET /api/v1/telephony/numbers`
- `POST /api/v1/telephony/numbers/sync` (only if adapter supports it)
- `GET /api/v1/telephony/numbers/{number_id}`
- `PATCH /api/v1/telephony/numbers/{number_id}`

### Call foundation
- `POST /api/v1/telephony/calls`
- `GET /api/v1/telephony/calls`
- `GET /api/v1/telephony/calls/{call_id}`
- `POST /api/v1/telephony/calls/{call_id}/hangup` (capability/permission gated)
- `POST /api/v1/telephony/calls/{call_id}/reconcile`

### Webhooks
- `POST /api/v1/webhooks/telephony/{provider_key}` (routing must be validated and signatures verified)

Use pagination, safe filters and consistent response/error formats. Keep provider secrets out of responses.

---

## 15. Database Tables (Suggested)

### `telephony_providers`
- `id` UUID primary key
- `tenant_id` UUID not null
- `provider_key` varchar
- `display_name` varchar
- `environment` varchar
- `status` varchar
- `capabilities` JSONB
- `config_schema_version` integer
- `config_public` JSONB (no secrets)
- `secret_reference` varchar
- `last_test_at` timestamptz
- `last_test_result` varchar
- `last_event_at` timestamptz
- `created_by` UUID
- `updated_by` UUID
- timestamps

### `telephony_numbers`
- `id` UUID primary key
- `tenant_id` UUID not null
- `provider_id` UUID not null
- `provider_resource_id` varchar
- `number_e164` varchar
- `display_label` varchar
- `capabilities` JSONB
- `status` varchar
- `last_verified_at` timestamptz
- timestamps

### `telephony_calls`
- Fields defined in Section 13
- tenant-scoped unique/index constraints as appropriate

### `telephony_webhook_events`
- `id` UUID primary key
- `tenant_id` UUID nullable until verified mapping
- `provider_id` UUID nullable
- `provider_event_id` varchar nullable
- `event_type` varchar
- `received_at` timestamptz
- `provider_timestamp` timestamptz nullable
- `payload_redacted` JSONB
- `processing_status` varchar
- `attempt_count` integer
- `last_error_safe` varchar nullable
- timestamps

### `telephony_call_events`
- `id` UUID primary key
- `tenant_id` UUID not null
- `call_id` UUID nullable
- `provider_id` UUID not null
- `event_type` varchar
- `normalized_status` varchar nullable
- `provider_status` varchar nullable
- `event_timestamp` timestamptz nullable
- `received_at` timestamptz
- `event_metadata_redacted` JSONB
- timestamps

### `telephony_audit_logs`
Use the existing shared audit-log system if available; do not create a duplicate audit architecture unnecessarily.

---

## 16. Realtime UI

Use WebSockets or the established realtime infrastructure to publish tenant-scoped updates.

### Events for UI
- Provider status changed.
- Provider test completed.
- Number inventory changed.
- Call state changed.
- Webhook processing failed / recovered.
- Diagnostic result updated.

### UI components
- Provider status badge.
- Last-verified timestamp.
- Connection-test progress.
- Call event timeline.
- Provider diagnostics panel.
- Webhook processing health.
- Realtime connection indicator.

Realtime delivery must enforce tenant isolation. If realtime is unavailable, the screen should gracefully fall back to polling.

---

## 17. Diagnostics & Operational Monitoring

Build diagnostics for:
- Provider credential validation.
- Provider account/API reachability.
- Configured capability validation.
- Webhook URL/configuration status.
- Recent webhook processing failures.
- Provider event latency where measurable.
- Provider rate-limit response handling.
- Number/resource verification where supported.
- Queue processing health.
- API timeout/error rates.

### Observability
- Structured logs with tenant/provider/call correlation IDs.
- Redact phone numbers and sensitive fields.
- Metrics: provider test success, API latency, provider error rate, webhook backlog, event-processing failures.
- Tracing for provider API requests and event-processing pipeline.
- Never place secrets or full sensitive payloads in logs.
- Keep monitoring and diagnostics access permission-controlled.

---

## 18. Failure Handling & Reliability

- Provider timeout handling.
- Provider rate-limit handling.
- Circuit-breaker or equivalent protective mechanism where appropriate.
- Bounded retries for safe read operations.
- Idempotency for call requests and webhook events.
- Reconciliation of ambiguous call-initiation outcomes.
- Queue retry policy and dead-letter handling.
- Provider outage state and clear UI warning.
- Graceful degraded mode.
- No unbounded retries.
- No automatic retry that could unexpectedly create duplicate calls.

---

## 19. Permissions & Audit

Suggested permissions:
- `telephony.providers.view`
- `telephony.providers.manage`
- `telephony.providers.test`
- `telephony.providers.activate`
- `telephony.providers.disable`
- `telephony.numbers.view`
- `telephony.numbers.manage`
- `telephony.calls.view`
- `telephony.calls.initiate`
- `telephony.calls.hangup`
- `telephony.diagnostics.view`
- `telephony.webhooks.replay`

Permission names must integrate with the existing Phase 2 security/RBAC framework.

Audit events:
- Provider created/updated/deleted.
- Credentials rotated.
- Provider tested.
- Provider activated/disabled.
- Number synced/updated.
- Call request accepted/blocked/failed.
- Call reconciliation performed.
- Webhook replay initiated.
- Permission changes related to telephony.

---

## 20. Compliance & Responsible Calling

Before production activation, review the applicable laws, telecom-provider terms and regulatory requirements for the countries and destinations being called.

For India, the implementation and operations team must verify current requirements applicable to the specific provider, number type, calling purpose, consent, opt-out/DND, caller identity, commercial communication, recording and retention, and any relevant TRAI/DLT/carrier processes. Requirements may differ by use case and provider.

- Do not bypass DND, consent or opt-out controls.
- Do not spoof caller IDs or use unauthorized numbers.
- Do not use SIM banks or other prohibited/unapproved routing methods.
- Do not infer consent from lead import, CRM membership or possession of a number.
- Maintain suppression/opt-out checks in the call path.
- Respect provider restrictions and calling policies.
- Apply recording notice and consent requirements before recording, as applicable.
- Establish retention, access and deletion policies for call metadata and any future recordings.
- Seek qualified legal/compliance review before production calling.

This document is a technical specification, not legal advice.

---

## 21. Frontend Structure (Suggested)

```text
app/(dashboard)/telephony/
  providers/page.tsx
  providers/new/page.tsx
  providers/[providerId]/page.tsx
  providers/[providerId]/diagnostics/page.tsx
  numbers/page.tsx
  calls/page.tsx
  components/
    ProviderCard.tsx
    ProviderStatusBadge.tsx
    ProviderSetupWizard.tsx
    ProviderCredentialForm.tsx
    ProviderTestPanel.tsx
    ProviderCapabilities.tsx
    ProviderDiagnostics.tsx
    NumberInventoryTable.tsx
    CallLifecycleTimeline.tsx
    TelephonyEventFeed.tsx
```

### Frontend requirements
- Use existing design system and dashboard shell.
- Typed API client.
- Server-side authorization checks and UI permission gates.
- Loading, empty, error, offline and stale-data states.
- Form validation.
- No secret exposure in client logs.
- Responsive design and accessibility.
- Confirm dangerous actions.
- No fake provider statuses or demo calls presented as real.

---

## 22. Backend Structure (Suggested)

```text
backend/
  telephony/
    service.py
    registry.py
    schemas.py
    models.py
    repositories.py
    lifecycle.py
    events.py
    webhook_router.py
    webhook_validation.py
    normalizer.py
    diagnostics.py
    policy_checks.py
    adapters/
      base.py
      provider_one.py
      provider_two.py
    tasks/
      process_webhook.py
      reconcile_call.py
    tests/
```

Adjust names to the repository's actual framework and architecture. Do not duplicate existing shared modules.

---

## 23. Testing Plan

### Unit tests
- Provider adapter contract tests.
- Provider config validation.
- Credential masking.
- Normalized status mapping.
- Event normalization.
- State transition validation.
- Idempotency.
- Error normalization.
- Tenant policy checks.
- Destination validation.

### Integration tests
- Provider test endpoint.
- Provider API mocks/sandbox.
- Webhook signature validation.
- Duplicate webhook event.
- Out-of-order webhook events.
- Webhook processing failure and recovery.
- Call request idempotency.
- Ambiguous call-initiation reconciliation.
- Tenant boundary enforcement.
- Number-resource authorization.
- Permission checks.

### UI tests
- Add provider wizard.
- Save and mask credentials.
- Failed test result.
- Successful test result using a real test response.
- Disabled provider state.
- Capability display.
- Diagnostics.
- Number inventory.
- Call history list.
- Error, empty and loading states.

### Security tests
- Cross-tenant provider access.
- Cross-tenant number access.
- Cross-tenant call record access.
- Webhook spoofing.
- Replay attempts.
- Secret leakage.
- Rate limiting.
- Injection and malformed payloads.
- Unauthorized call initiation.
- Consent/opt-out/DNC policy enforcement.

### Reliability tests
- Provider timeout.
- Provider outage.
- Rate limit.
- Queue failure.
- Duplicate processing.
- Retry exhaustion.
- Reconciliation.
- Realtime disconnect and fallback.

---

## 24. Phase 6 Subphases

### 6.1 — Telephony Architecture & Provider Adapter Contract
- Review the repository architecture.
- Define provider adapter interface.
- Define normalized states and events.
- Define capability model.
- Document integration decisions.
- Add contract tests.

**Deliverable:** Approved architecture and adapter contract.

### 6.2 — Provider Registry & Secure Configuration
- Tenant-scoped provider model.
- Configuration schema.
- Secure secret storage/reference.
- Provider CRUD.
- RBAC and audit logging.
- Masked credential UI.

**Deliverable:** Secure provider configuration foundation.

### 6.3 — Provider Setup Wizard & Connectivity Test
- Provider selection.
- Environment selection.
- Credential validation.
- Connection test.
- Capability discovery.
- Error guidance.
- Activation flow.

**Deliverable:** Provider can be configured and verified without exposing secrets.

### 6.4 — Number/DID Inventory
- Number/resource synchronization where supported.
- Resource verification.
- Metadata.
- Capability and status display.
- Tenant permissions.

**Deliverable:** Tenant-scoped verified telephony resource inventory.

### 6.5 — Call Lifecycle & Call Record Foundation
- Call record schema.
- Normalized states.
- State transition rules.
- Call event timeline.
- Call lookup APIs.

**Deliverable:** Reliable internal call lifecycle model.

### 6.6 — Controlled Call Initiation API
- Policy/permission checks.
- Provider capability checks.
- Contact eligibility and suppression checks.
- Idempotency.
- Safe response/error model.
- Sandbox/test mode where available.

**Deliverable:** Secure call initiation foundation, without full campaign/dialer functionality.

### 6.7 — Webhooks & Event Processing
- Webhook validation.
- Event ingestion.
- Queue processing.
- Normalization.
- Duplicate and replay protection.
- Reconciliation/dead-letter handling.

**Deliverable:** Reliable provider event pipeline.

### 6.8 — Diagnostics, Realtime & Operations
- Provider diagnostics.
- Realtime status updates.
- Monitoring metrics.
- Logs and redaction.
- Retry and outage states.
- Operational UI.

**Deliverable:** Operational visibility and troubleshooting.

### 6.9 — Security, Compliance Review, QA & Sign-Off
- Tenant isolation audit.
- Permission audit.
- Webhook security audit.
- Calling policy review.
- Automated test suite.
- Reliability tests.
- Documentation.
- Production-readiness review.
- Final approval.

**Deliverable:** Phase 6 formally signed off.

---

## 25. Acceptance Criteria

Phase 6 is complete only when:

- [ ] Provider adapter interface is documented and contract-tested.
- [ ] Provider configuration is tenant-scoped.
- [ ] Secrets are securely stored and never exposed.
- [ ] Provider connection test verifies actual provider connectivity.
- [ ] Provider capability discovery is implemented or explicitly unsupported.
- [ ] Number inventory is tenant-scoped and verified where supported.
- [ ] Call record and normalized lifecycle are implemented.
- [ ] Call initiation is protected by permissions, policy checks and idempotency.
- [ ] Contact eligibility, consent and suppression checks are enforced where applicable.
- [ ] Webhook signature validation is implemented for supported providers.
- [ ] Webhook events are idempotent and replay-protected.
- [ ] Out-of-order event handling and reconciliation are tested.
- [ ] Queue failures and dead-letter/recovery flows are tested.
- [ ] Realtime updates are tenant-isolated.
- [ ] Logs and diagnostics redact sensitive data.
- [ ] RBAC and audit logging are complete.
- [ ] Cross-tenant security tests pass.
- [ ] Provider outage and rate-limit handling are tested.
- [ ] API documentation is complete.
- [ ] UI loading, empty, error and offline states are complete.
- [ ] Compliance requirements have been reviewed for intended production use.
- [ ] No fake or simulated provider status is presented as real.
- [ ] Developer QA report and sign-off are completed.

---

## 26. Developer Execution Rules

1. Work strictly in Phase 6 scope.
2. Inspect and reuse the existing codebase, shared RBAC, audit, tenant, queue and realtime systems.
3. Do not rewrite completed Phase 1–5 modules without an approved reason.
4. Implement one subphase at a time.
5. After each subphase, run its tests and provide a concise report.
6. Do not begin the next subphase until the current one passes and is reviewed.
7. Never commit provider secrets, tokens or credentials.
8. Do not use real production calls for testing without explicit authorization and safeguards.
9. Use approved provider sandbox/test facilities where available.
10. Do not fake successful calls, connectivity, events, numbers or metrics.
11. Do not bypass consent, suppression, opt-out or regulatory controls.
12. Keep production activation disabled until compliance and operational review is complete.

---

## 27. Final Developer Report Template

```text
KVL AI CALL — PHASE 6 REPORT

Subphase:
Status: PASS / FAIL / BLOCKED

Implemented:
- ...

Files changed:
- ...

Database / migrations:
- ...

API:
- ...

Tests executed:
- ...

Test results:
- ...

Security / compliance notes:
- ...

Known issues:
- ...

Evidence / logs:
- ...

Next subphase:
- ...

Approval:
- Pending / Approved
```

---

# END OF PHASE 6 SPECIFICATION
