# KVL AI CALL — PHASE 17
# WORKFLOW AUTOMATION ENGINE
## Detailed Developer Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 17 — Workflow Automation  
**Status:** Implementation specification  
**Prerequisite:** Phases 1–16 must be completed, tested and formally signed off.  
**Next phase:** Phase 18 — Analytics & Reports (blocked until Phase 17 sign-off).

---

## 1. Phase Objective

Build a tenant-isolated Workflow Automation Engine that allows workspace administrators and authorized operators to configure event-driven, scheduled and condition-based workflows across CRM, campaigns, calling, human call center and call intelligence.

The system must make automation reliable, observable, testable, permission-controlled and recoverable. It must not bypass existing campaign, dialing, consent, DNC, provider, tenant, role or call-control safeguards.

### Expected capabilities
- Visual or structured workflow builder.
- Trigger, condition, branch, delay, action and end nodes.
- Workflow drafts, versioning, validation, testing, publishing and rollback.
- Execution queue and durable execution history.
- Retry, timeout, deduplication, idempotency and failure handling.
- Approval and confirmation gates for sensitive actions.
- Integration with existing KVL AI CALL modules through stable contracts.
- Workspace-scoped workflow permissions and audit trail.
- Monitoring, metrics and failure notifications.

---

## 2. Scope and Boundaries

### In scope
- Trigger catalog and event intake.
- Conditions and branching.
- Workflow orchestration and execution.
- Scheduled/delayed steps.
- Action catalog.
- Versioned workflow definitions.
- Execution history and debugging.
- Testing, preview and validation.
- Permission checks, audit, operational controls.
- Integration adapters for existing KVL AI CALL modules.

### Out of scope for this phase
- Rebuilding CRM, campaigns, telephony, auto-dialing or call intelligence.
- Replacing Phase 14 dialing policy enforcement.
- Replacing Phase 15 human call-center routing.
- Replacing Phase 16 call-intelligence pipeline.
- Arbitrary user-provided executable code or unrestricted scripting.
- Any action that circumvents existing consent, DNC, opt-out or legal restrictions.

---

## 3. Existing Module Integration

Use existing module contracts and avoid duplicating business logic.

| Module | Workflow integration |
|---|---|
| Phase 5 — CRM | Lead/contact updates, task creation, tag changes, assignment and permitted CRM actions |
| Phase 6 — Telephony | Provider-neutral call event ingestion; provider-specific logic remains in adapters |
| Phase 8 — AI Real-Time Voice Engine | Approved AI call lifecycle events and controlled handoff |
| Phase 9 — Knowledge Base | Optional read-only reference for approved workflow context; no automatic KB publication |
| Phase 10 — AI Agent Builder | Select a published agent version by stable identifier |
| Phase 11 — Voice Design Studio | Select a published voice configuration by stable identifier |
| Phase 13 — Campaign Management | Campaign events, status and approved campaign actions |
| Phase 14 — Auto Dialing Engine | Requests must pass Phase 14 preflight and policy gates; no direct provider dialing from workflows |
| Phase 15 — Human Call Center | Queue, assignment, follow-up and call-center actions using existing permissions |
| Phase 16 — Call Intelligence | Completed-call analysis, review status, transcript/summary/scorecard events according to data permissions |

All integrations must be through explicit service contracts, not direct access to another module's private tables where avoidable.

---

## 4. Workflow Definition Model

A workflow consists of:
1. Metadata.
2. Trigger configuration.
3. Node graph or structured sequence.
4. Node connections.
5. Version.
6. Execution settings.
7. Validation results.
8. Publication state.

### Workflow lifecycle
- `draft`
- `validating`
- `ready`
- `published`
- `paused`
- `archived`

### Execution lifecycle
- `queued`
- `running`
- `waiting`
- `completed`
- `failed`
- `cancelled`
- `timed_out`
- `needs_approval`

### Node types
- `trigger`
- `condition`
- `branch`
- `action`
- `delay`
- `approval`
- `subworkflow` (optional, gated)
- `end`

Every published workflow must use an immutable version. Updating a workflow creates a new version. Existing executions continue on the version they started with unless an explicit, safe migration is designed and approved.

---

## 5. Trigger System

Triggers are typed, validated and allowlisted. They must be tenant-scoped and event-schema versioned.

### 5.1 Event triggers
Examples:
- `lead.created`
- `lead.updated`
- `lead.assigned`
- `lead.tag_added`
- `lead.tag_removed`
- `lead.status_changed`
- `task.created`
- `task.completed`
- `task.overdue`
- `campaign.started`
- `campaign.paused`
- `campaign.completed`
- `call.started`
- `call.ended`
- `call.disposition_saved`
- `call.followup_created`
- `callcenter.queue_entry_created`
- `callcenter.agent_status_changed`
- `call_intelligence.completed`
- `call_intelligence.review_completed`
- `call_intelligence.scorecard_completed`
- `workflow.approval_decided`

Only events documented in the trigger catalog should be available to users.

### 5.2 Scheduled triggers
- Fixed date/time (workspace timezone).
- Recurring schedules (supported recurrence rules).
- Daily, weekly and monthly schedule options.
- Optional schedule-specific time zone.
- Schedule preview showing upcoming occurrences.
- DST-aware scheduling.
- Disabled or expired schedule handling.

Do not accept ambiguous timezone-free schedule timestamps. Persist UTC execution times plus the selected timezone and schedule definition.

### 5.3 Webhook triggers
- Workspace-specific webhook endpoint/token.
- Secret rotation.
- Signature verification where the source supports it.
- Rate limiting and payload-size limits.
- Event schema validation.
- Replay/deduplication protection.
- No direct exposure of internal database identifiers or secrets.
- Optional IP allowlisting only where practical and documented.

### 5.4 Manual trigger
Authorized users may run a workflow manually using validated input data. Manual runs must record the initiating user, reason (where configured), payload source and workflow version.

---

## 6. Trigger Event Contract

Use a normalized envelope for events.

```json
{
  "event_id": "uuid",
  "event_type": "lead.created",
  "event_version": 1,
  "tenant_id": "uuid",
  "occurred_at": "2026-12-01T12:00:00Z",
  "received_at": "2026-12-01T12:00:02Z",
  "source_module": "crm",
  "source_record_id": "uuid",
  "correlation_id": "uuid",
  "payload": {},
  "metadata": {
    "actor_id": "uuid",
    "trace_id": "uuid"
  }
}
```

### Contract requirements
- Tenant identity must be derived and validated server-side.
- Payload schemas must be versioned and validated.
- Event delivery is at-least-once; downstream processing must be idempotent.
- Do not place secrets, full payment details or unnecessary sensitive data in event payloads.
- Workflow context should contain references and only the data necessary for the configured steps.
- Event producer should not block on slow workflow execution.

---

## 7. Condition and Branch Engine

Build a safe declarative expression system. Do not use `eval`, arbitrary JavaScript, SQL fragments or user-supplied executable code.

### Supported condition types
- Text: equals, not equals, contains, starts with, ends with, empty, not empty.
- Numeric: equals, not equals, greater than, greater/equal, less than, less/equal.
- Date/time: before, after, within range.
- Boolean: true/false.
- Enum: value matches.
- List: contains item, count comparisons.
- CRM field: compare supported fields from trigger context or permitted record lookup.
- AI call-intelligence field: compare allowed, permission-scoped structured fields.
- Call disposition: matches configured disposition.
- Tag: contains/does not contain.
- Consent/DNC condition: readable status only; final eligibility must still be rechecked by the module executing the action.

### Branching
- `if / else`
- Multiple condition branches.
- Ordered branch evaluation.
- Optional fallback/default branch.
- No branch may be silently omitted when the workflow graph is published.

### Condition safeguards
- Validate operand types.
- Missing data must not silently become `false` where ambiguity matters; use explicit `missing` outcomes.
- Conditions must be deterministic for a given execution context.
- Record condition evaluation results and explain the outcome in execution logs.
- Restrict field access by tenant and workflow permissions.

---

## 8. Workflow Builder UX

### 8.1 Main page
Create a professional operations interface with:
- Workflow list.
- Search and filters.
- Status and trigger type.
- Owner.
- Last run.
- Success/failure summary.
- Published version.
- Quick actions: open, duplicate, pause, archive.

### 8.2 Builder
Provide:
- Workflow title and description.
- Trigger selector.
- Canvas or structured builder with clearly readable nodes.
- Node configuration drawer.
- Connection validation.
- Condition and branch builder.
- Delay configuration.
- Approval node configuration.
- Action catalog.
- Test/preview panel.
- Validation checklist.
- Publish button with confirmation.
- Draft autosave with safe recovery.

### UX principles
- Avoid clutter, gratuitous animation and generic AI-themed visual effects.
- Show node type, status, configured summary and error state.
- Keep a clear zoom/fit/navigation experience if graph canvas is used.
- Provide keyboard-accessible controls and readable labels.
- Provide a structured fallback editor for accessibility and simple workflows.
- Do not permit publication if graph validation fails.

### 8.3 Workflow catalog
Categories:
- CRM
- Calls
- Campaigns
- Call Center
- Call Intelligence
- Tasks
- Notifications
- Scheduling
- Integrations

---

## 9. Action Catalog

Actions must be allowlisted, typed, documented and versioned.

### 9.1 CRM actions
- Create lead/contact (subject to duplicate policy).
- Update permitted CRM fields.
- Assign owner/team.
- Add/remove tag.
- Update status.
- Create task.
- Add note with appropriate permissions.
- Create follow-up reminder.

### 9.2 Call and campaign actions
- Request a call using an approved Phase 14 interface.
- Add a lead to an eligible campaign using campaign policy.
- Pause/resume campaign only with permission and valid state.
- Create a call-center task or callback request.
- Request approved agent/voice configuration by published version.
- Send a handoff request to human call center.

Workflow automation must not make raw provider calls. Every call request must go through existing policy and authorization enforcement.

### 9.3 Call-center actions
- Assign permitted task or queue entry.
- Create follow-up.
- Route to a queue through existing routing rules.
- Notify supervisor for approved exceptions.

### 9.4 Call-intelligence actions
- Create a review task.
- Request an approved analysis/reprocessing job.
- Add an internal note or tag based on validated output.
- Trigger coaching review request.

Do not automatically make high-impact employment decisions based on sentiment, AI score or transcript inference.

### 9.5 Notification actions
- In-app notification.
- Email via configured integration.
- SMS/WhatsApp only via approved, configured providers and consent/opt-out enforcement.
- Internal team notification.
- Webhook call to a configured endpoint.

### 9.6 Task actions
- Create task.
- Assign task.
- Set due date.
- Mark task only where the actor and business rules allow it.
- Create reminder.

### 9.7 Integration/webhook actions
- HTTP request to approved endpoints.
- Preconfigured connector.
- Map validated data to request schema.
- Auth configuration stored securely.
- Timeout, retry and response handling.
- SSRF protection: no private/internal addresses, metadata endpoints, unsafe redirects or arbitrary URL access.
- Allowlist and workspace admin control over endpoint registration.

---

## 10. Delay, Schedule and Wait Nodes

Support:
- Delay for fixed duration.
- Delay until a specific date/time.
- Wait for a supported event.
- Wait until a condition is met (bounded timeout).
- Optional business-hours calendar where configured.

### Requirements
- Persist waiting state; never rely on an in-memory timer.
- Resume through queue/scheduler.
- Handle cancellation and workflow pause.
- Timeout and fallback branch.
- Validate timezone and schedule.
- Enforce maximum wait duration and resource policy.
- Record waiting reason and scheduled resume time.

---

## 11. Approval and Sensitive-Action Gates

Approval nodes allow an authorized person to review and approve/reject a workflow step.

### Approval features
- Approver role/team or explicitly assigned approver.
- Approval expiry.
- Approve, reject or request changes (where supported).
- Required reason for rejection or override.
- Escalation policy if configured.
- Audit trail and notification.
- Approval outcome branch.

### Sensitive actions requiring configured approval or explicit policy
- Bulk CRM changes beyond workspace threshold.
- Large campaign modifications.
- External messaging at scale.
- Sensitive exports.
- Deletion or archival of large record sets.
- Actions that change operational configuration.

Approval does not replace consent, DNC, authorization or other safeguards.

---

## 12. Execution Engine Architecture

Recommended components:
1. Event ingress.
2. Event validation and deduplication.
3. Trigger matcher.
4. Workflow execution creator.
5. Durable queue.
6. Execution orchestrator.
7. Step worker.
8. Delay scheduler.
9. Approval service.
10. Action adapters.
11. Execution log/event stream.
12. Dead-letter and recovery console.

### Execution principles
- Durable execution state.
- At-least-once queue delivery.
- Idempotent action execution.
- Explicit state transitions.
- Bounded concurrency.
- Tenant-aware queue scheduling.
- Per-action timeout and workflow timeout.
- Execution cancellation.
- Pause/resume controls.
- Backpressure and rate limits.
- No silent data loss.

### Execution sequence
1. Receive normalized event.
2. Validate event envelope/schema.
3. Deduplicate event.
4. Match enabled workflows within the same tenant.
5. Resolve immutable workflow version.
6. Create execution record.
7. Evaluate trigger filters.
8. Create step records.
9. Execute nodes in graph order.
10. Persist each transition and result.
11. Wait/schedule when required.
12. Complete, fail, cancel or route to approval.
13. Emit audit and operational events.

---

## 13. Reliability and Recovery

### Retry policy
- Retry only errors classified as retryable.
- Exponential backoff with jitter.
- Maximum attempt count.
- Per-action override within global limits.
- Respect provider retry hints where supported.
- Never blindly retry non-idempotent external actions.

### Idempotency
- Execution idempotency key.
- Step/action idempotency key.
- External request idempotency key where supported.
- Event dedupe key.
- Idempotency records retained for configured policy period.
- Reconcile ambiguous external results rather than duplicate actions.

### Worker leases
- Lease expiry and renewal.
- Recovery of orphaned executions.
- Worker heartbeat.
- Claiming work atomically.
- No two workers should concurrently own a step unless an explicit lease recovery has occurred.

### Failure handling
- `retrying`
- `needs_attention`
- `dead_letter`
- `failed`
- `cancelled`

Provide safe replay for eligible steps, with operator confirmation, preserved original execution context and replay audit. Replay must not bypass checks that are required at action time.

---

## 14. Workflow Execution Monitor

### Dashboard widgets
- Running executions.
- Waiting executions.
- Needs approval.
- Failed executions.
- Completed executions.
- Success rate.
- Average execution duration.
- Retry volume.
- Action failure breakdown.

### Execution detail view
- Workflow and version.
- Trigger event metadata.
- Initiating actor/source.
- Start/end timestamps.
- Node graph with execution states.
- Step input/output summary (redacted).
- Condition evaluation details.
- Retry history.
- Error message and diagnostic code.
- Trace/correlation ID.
- Replay/continue/cancel controls based on permissions.

### Log retention
- Configurable tenant retention.
- Redaction of sensitive payloads.
- Separate retention policies for logs, execution context and external payloads.
- Export controls with permission checks and audit.

---

## 15. Workflow Permissions and Security

Suggested roles:
- Workspace Owner.
- Workspace Admin.
- Workflow Manager.
- Workflow Editor.
- Workflow Operator.
- Workflow Viewer.

### Permission examples
- `workflow.read`
- `workflow.create`
- `workflow.edit`
- `workflow.validate`
- `workflow.test`
- `workflow.publish`
- `workflow.pause`
- `workflow.execute_manual`
- `workflow.cancel_execution`
- `workflow.replay_step`
- `workflow.approve`
- `workflow.view_logs`
- `workflow.export_logs`
- `workflow.manage_webhooks`
- `workflow.manage_secrets`

Permissions should be granular, tenant scoped and checked server-side.

### Security controls
- Strict tenant isolation for definitions, execution, events, logs, approvals and integrations.
- Secret manager/encrypted secret storage.
- Never expose secrets in builder, logs or execution output.
- RBAC for action catalog and configuration.
- Audit every publish, pause, approval, replay, cancel, edit and secret rotation.
- Rate limiting and abuse detection.
- Secure webhook ingress.
- SSRF-safe outbound requests.
- Payload schema validation.
- Sensitive field redaction.
- Data minimization.
- Privacy and retention controls.
- Secure-by-default workflow templates.
- No unrestricted code execution.

---

## 16. Data Model (Proposed)

Use UUIDs, tenant keys, indexes, timestamps, version fields and foreign keys. Adapt to existing project naming and migration conventions.

### `workflows`
- `id`
- `tenant_id`
- `name`
- `description`
- `status`
- `current_version_id`
- `owner_user_id`
- `created_at`
- `updated_at`
- `archived_at`

### `workflow_versions`
- `id`
- `tenant_id`
- `workflow_id`
- `version_number`
- `definition_json`
- `schema_version`
- `validation_state`
- `created_by`
- `created_at`
- `published_at`

### `workflow_triggers`
- `id`
- `tenant_id`
- `workflow_version_id`
- `trigger_type`
- `trigger_config_json`
- `enabled`

### `workflow_nodes`
- `id`
- `tenant_id`
- `workflow_version_id`
- `node_key`
- `node_type`
- `node_config_json`
- `position_json`
- `created_at`

### `workflow_edges`
- `id`
- `tenant_id`
- `workflow_version_id`
- `from_node_key`
- `to_node_key`
- `edge_label`
- `condition_json`

### `workflow_events`
- `id`
- `tenant_id`
- `event_id`
- `event_type`
- `event_version`
- `source_module`
- `source_record_id`
- `payload_json`
- `received_at`
- `processed_at`
- `dedupe_key`
- `status`

### `workflow_executions`
- `id`
- `tenant_id`
- `workflow_id`
- `workflow_version_id`
- `trigger_event_id`
- `execution_status`
- `initiated_by`
- `correlation_id`
- `idempotency_key`
- `started_at`
- `finished_at`
- `scheduled_resume_at`
- `failure_code`
- `failure_summary`
- `created_at`

### `workflow_execution_steps`
- `id`
- `tenant_id`
- `execution_id`
- `node_key`
- `step_status`
- `attempt_count`
- `input_snapshot_json`
- `output_snapshot_json`
- `started_at`
- `finished_at`
- `lease_owner`
- `lease_expires_at`
- `next_retry_at`
- `error_code`
- `error_summary`

### `workflow_approvals`
- `id`
- `tenant_id`
- `execution_id`
- `step_id`
- `approver_group`
- `approver_user_id`
- `approval_status`
- `expires_at`
- `decision_reason`
- `decided_by`
- `decided_at`

### `workflow_schedules`
- `id`
- `tenant_id`
- `workflow_id`
- `workflow_version_id`
- `schedule_config_json`
- `timezone`
- `next_run_at`
- `last_run_at`
- `status`

### `workflow_webhook_endpoints`
- `id`
- `tenant_id`
- `workflow_id`
- `endpoint_key`
- `secret_reference`
- `status`
- `last_received_at`
- `created_at`

### `workflow_action_idempotency`
- `id`
- `tenant_id`
- `execution_id`
- `step_id`
- `idempotency_key`
- `action_status`
- `external_reference`
- `created_at`
- `updated_at`

### `workflow_audit_logs`
- `id`
- `tenant_id`
- `actor_user_id`
- `action`
- `resource_type`
- `resource_id`
- `before_json`
- `after_json`
- `ip_hash_or_safe_metadata`
- `created_at`

### `workflow_execution_events`
- `id`
- `tenant_id`
- `execution_id`
- `event_type`
- `event_payload_json`
- `created_at`

---

## 17. API Specification (Proposed)

All routes must authenticate, tenant-scope, validate and apply RBAC. Exact routing conventions should follow the existing backend.

### Workflow management
- `GET /api/v1/workflows`
- `POST /api/v1/workflows`
- `GET /api/v1/workflows/{workflow_id}`
- `PATCH /api/v1/workflows/{workflow_id}`
- `POST /api/v1/workflows/{workflow_id}/duplicate`
- `POST /api/v1/workflows/{workflow_id}/archive`
- `POST /api/v1/workflows/{workflow_id}/pause`
- `POST /api/v1/workflows/{workflow_id}/resume`

### Version and validation
- `GET /api/v1/workflows/{workflow_id}/versions`
- `POST /api/v1/workflows/{workflow_id}/versions`
- `POST /api/v1/workflows/{workflow_id}/validate`
- `POST /api/v1/workflows/{workflow_id}/test`
- `POST /api/v1/workflows/{workflow_id}/publish`
- `POST /api/v1/workflows/{workflow_id}/rollback`

### Catalog
- `GET /api/v1/workflows/catalog/triggers`
- `GET /api/v1/workflows/catalog/actions`
- `GET /api/v1/workflows/catalog/conditions`
- `GET /api/v1/workflows/catalog/node-types`

### Execution
- `POST /api/v1/workflows/{workflow_id}/execute`
- `GET /api/v1/workflow-executions`
- `GET /api/v1/workflow-executions/{execution_id}`
- `GET /api/v1/workflow-executions/{execution_id}/steps`
- `POST /api/v1/workflow-executions/{execution_id}/cancel`
- `POST /api/v1/workflow-executions/{execution_id}/replay`
- `POST /api/v1/workflow-executions/{execution_id}/continue`

### Approvals
- `GET /api/v1/workflow-approvals`
- `GET /api/v1/workflow-approvals/{approval_id}`
- `POST /api/v1/workflow-approvals/{approval_id}/approve`
- `POST /api/v1/workflow-approvals/{approval_id}/reject`

### Schedules and webhook
- `GET /api/v1/workflow-schedules`
- `POST /api/v1/workflow-schedules`
- `PATCH /api/v1/workflow-schedules/{schedule_id}`
- `POST /api/v1/workflow-schedules/{schedule_id}/pause`
- `POST /api/v1/workflow-schedules/{schedule_id}/resume`
- `POST /api/v1/workflows/webhooks/{endpoint_key}` (public ingress, security controls mandatory)

### Feedback/monitoring
- `GET /api/v1/workflows/{workflow_id}/metrics`
- `GET /api/v1/workflow-executions/{execution_id}/events`
- `GET /api/v1/workflow-execution-failures`

---

## 18. Realtime Events

Use the existing realtime transport and event envelope where available.

Examples:
- `workflow.published`
- `workflow.paused`
- `workflow.execution.created`
- `workflow.execution.started`
- `workflow.execution.step_started`
- `workflow.execution.step_completed`
- `workflow.execution.step_failed`
- `workflow.execution.waiting`
- `workflow.execution.needs_approval`
- `workflow.execution.retry_scheduled`
- `workflow.execution.completed`
- `workflow.execution.cancelled`

### Realtime requirements
- Tenant and permission filtered.
- Event ordering where practical.
- Event payload redaction.
- Reconnect and catch-up support.
- Avoid leaking other tenant identifiers or execution context.

---

## 19. Suggested Frontend Structure

Adapt to the repository; do not create a parallel app.

```text
src/
  app/
    (dashboard)/
      workflows/
        page.tsx
        new/page.tsx
        [workflowId]/page.tsx
        [workflowId]/builder/page.tsx
        executions/page.tsx
        executions/[executionId]/page.tsx
        approvals/page.tsx
  components/
    workflows/
      workflow-list.tsx
      workflow-builder.tsx
      workflow-canvas.tsx
      workflow-node.tsx
      node-config-drawer.tsx
      trigger-selector.tsx
      condition-builder.tsx
      branch-builder.tsx
      delay-node-config.tsx
      approval-node-config.tsx
      action-catalog.tsx
      workflow-validation-panel.tsx
      workflow-test-panel.tsx
      publish-dialog.tsx
      execution-monitor.tsx
      execution-timeline.tsx
      execution-graph.tsx
      execution-step-details.tsx
      approval-inbox.tsx
      workflow-metrics.tsx
  lib/
    workflows/
      api.ts
      schemas.ts
      permissions.ts
      graph-validation.ts
      condition-editor.ts
      execution-status.ts
```

### Frontend requirements
- Typed API client.
- Server-side permission checks plus UI affordances.
- Graph validation and server validation parity.
- Autosave with conflict handling.
- Version-aware builder.
- Accessible graph controls.
- Redacted test payload display.
- Loading, empty, error and retry states.
- Mobile/responsive execution monitor.
- Avoid optimistic publish without server confirmation.

---

## 20. Suggested Backend Structure

```text
backend/
  workflows/
    api/
      workflow_routes.py
      execution_routes.py
      approval_routes.py
      schedule_routes.py
      webhook_routes.py
    services/
      workflow_service.py
      version_service.py
      validation_service.py
      trigger_matcher.py
      event_ingestion.py
      execution_orchestrator.py
      step_runner.py
      condition_engine.py
      delay_scheduler.py
      approval_service.py
      retry_policy.py
      idempotency_service.py
      recovery_service.py
      audit_service.py
      metrics_service.py
    adapters/
      crm_actions.py
      campaign_actions.py
      dialing_actions.py
      callcenter_actions.py
      call_intelligence_actions.py
      notification_actions.py
      webhook_actions.py
    schemas/
      events.py
      workflow_definition.py
      execution.py
      actions.py
    workers/
      event_worker.py
      execution_worker.py
      scheduled_worker.py
      recovery_worker.py
    migrations/
```

### Backend requirements
- Service boundaries.
- Schema validation.
- Tenant context and RBAC middleware.
- Transactional event/execution creation where practical.
- Queue and database consistency strategy.
- Worker leases and atomic claiming.
- Structured logs and traces.
- Rate limiting.
- Test suite.
- Migration and rollback plan.

---

## 21. Testing and QA

### Unit tests
- Trigger matching.
- Condition operators.
- Missing-value handling.
- Branch selection.
- Node graph validation.
- Version immutability.
- Idempotency.
- Retry classification.
- Timeout.
- Schedule calculations and timezone/DST.
- Approval expiry.
- Permission checks.

### Integration tests
- CRM event to workflow execution.
- Call event to workflow execution.
- Phase 14 approved call request.
- Phase 15 queue/task action.
- Phase 16 analysis/review event.
- Webhook signature/dedupe.
- Scheduled workflow.
- Waiting for event and resume.
- Approval gate.
- Failure and recovery.
- Tenant isolation.

### End-to-end tests
- Create workflow.
- Configure trigger.
- Add conditions.
- Add actions.
- Test using fixture payload.
- Validate.
- Publish.
- Trigger execution.
- Monitor.
- Pause workflow.
- Resume workflow.
- Replay safe failed step.
- Roll back to previous published version.

### Security tests
- Cross-tenant access.
- Unauthorized publish.
- Unauthorized replay.
- Secret leakage.
- SSRF.
- Payload injection.
- Rate limit.
- DNC/consent bypass attempts.
- Webhook replay.
- Sensitive log disclosure.
- Mass action approval bypass.

### Performance tests
- Event burst.
- Queue backlog.
- Tenant fairness.
- Worker saturation.
- Slow integration.
- Large execution history.
- Workflow graph limits.

---

## 22. Operational Metrics and Alerts

Metrics:
- Events received and rejected.
- Trigger match rate.
- Workflow executions by status.
- Steps by status.
- Action latency.
- Retry count.
- Queue delay.
- Worker utilization.
- Dead-letter count.
- Approval wait duration.
- Scheduled jobs overdue.
- Tenant-level usage.
- Outbound integration error rate.

Alerts:
- Queue backlog beyond threshold.
- Worker unavailable.
- Dead-letter spike.
- Repeated integration failures.
- Schedule lag.
- Webhook abuse.
- Workflow error rate increase.
- Unexpected tenant quota exhaustion.

Metrics should avoid sensitive payloads and should be tenant-safe.

---

## 23. Configuration and Limits

Workspace-configurable and platform-controlled limits should include:
- Maximum workflow count.
- Maximum node count per workflow.
- Maximum execution duration.
- Maximum wait duration.
- Maximum concurrent executions.
- Maximum retry attempts.
- Maximum outbound action rate.
- Maximum payload size.
- Maximum webhook events per period.
- Execution history retention.
- Workflow graph complexity.

Limits must be enforced server-side and displayed transparently.

---

## 24. Subphase Implementation Plan

### 17.1 — Workflow Foundation
- Workflow domain and migrations.
- Tenant scoping.
- Workflow CRUD.
- Draft lifecycle.
- Versioning.
- Permission model.
- Basic workflow list UI.

**Gate:** CRUD, tenant isolation and version immutability pass tests.

### 17.2 — Trigger Catalog and Event Ingress
- Event schema registry/catalog.
- Event envelope.
- Trigger configuration UI.
- Event ingestion.
- Dedupe.
- Trigger matcher.
- Manual trigger.

**Gate:** Supported event triggers work and are isolated by tenant.

### 17.3 — Builder, Nodes and Graph Validation
- Builder UI.
- Node catalog.
- Trigger/action/condition/branch/delay/end nodes.
- Connections.
- Validation.
- Autosave.
- Accessibility fallback.

**Gate:** Valid graphs can be saved and invalid graphs are blocked.

### 17.4 — Conditions and Branches
- Safe declarative condition engine.
- Typed operators.
- Branch evaluation.
- Missing-value handling.
- Evaluation logs.

**Gate:** Deterministic tests and branch tests pass.

### 17.5 — Action Catalog and Module Integrations
- CRM actions.
- Task actions.
- Notification actions.
- Call-center actions.
- Campaign actions.
- Call-intelligence actions.
- Phase 14 call-request adapter.
- Approved webhook action.

**Gate:** Every action is permission-checked, tested and uses module contracts.

### 17.6 — Delay, Schedule and Approval
- Durable delay.
- Event wait.
- Schedule engine.
- Timezone/DST handling.
- Approval inbox.
- Expiry/escalation.

**Gate:** Wait/resume, schedule and approval tests pass.

### 17.7 — Durable Execution and Reliability
- Queue.
- Orchestrator.
- Step workers.
- Leases.
- Idempotency.
- Retry/backoff.
- Timeout.
- Recovery.
- Dead-letter.

**Gate:** Failure simulations demonstrate safe recovery without duplicate actions.

### 17.8 — Monitoring, Logs and Controls
- Execution dashboard.
- Step timeline.
- Redacted input/output.
- Pause/resume/cancel.
- Replay.
- Realtime events.
- Metrics and alerts.

**Gate:** Operators can diagnose and control executions without cross-tenant leakage.

### 17.9 — Security, QA and Sign-off
- Security review.
- Privacy review.
- Integration tests.
- E2E tests.
- Load tests.
- Documentation.
- Migration/rollback.
- Final release checklist.

**Gate:** Formal Phase 17 sign-off. Phase 18 remains blocked until approval.

---

## 25. Definition of Done

Phase 17 is complete only when:

- [ ] Workflow CRUD and tenant isolation are verified.
- [ ] Immutable versions and publish/rollback are verified.
- [ ] Supported triggers are cataloged and schema validated.
- [ ] Event ingestion and deduplication work.
- [ ] Builder supports validated graphs.
- [ ] Conditions and branches are deterministic.
- [ ] Actions use existing module contracts.
- [ ] Phase 14 safeguards cannot be bypassed.
- [ ] Delay, schedule and approval are durable.
- [ ] Execution queue and workers recover safely.
- [ ] Idempotency is verified for every action.
- [ ] Retry policy and dead-letter handling work.
- [ ] Logs and replay controls are permission-scoped.
- [ ] Sensitive data is redacted.
- [ ] Audit trail is complete.
- [ ] Tenant isolation and security tests pass.
- [ ] Performance tests pass against agreed targets.
- [ ] Monitoring and alerting are configured.
- [ ] UX accessibility and error states are reviewed.
- [ ] Migration and rollback plan is approved.
- [ ] Documentation is complete.
- [ ] Formal sign-off is recorded.

---

## 26. Final Developer Instruction

Implement Phase 17 strictly in subphases 17.1 through 17.9. Inspect the existing repository and reuse its established architecture, components, API conventions, authentication, tenant middleware, queue, realtime transport, database migration strategy and logging.

Do not build a second workflow engine, event bus or integration framework if an existing reliable foundation can be extended. Do not begin Phase 18 until Phase 17 has passed all gates and received formal sign-off.

**Phase 17 objective: deliver a reliable, secure, tenant-aware Workflow Automation Engine with visual workflow authoring, durable execution, controlled integrations, approvals, monitoring and recovery.**
