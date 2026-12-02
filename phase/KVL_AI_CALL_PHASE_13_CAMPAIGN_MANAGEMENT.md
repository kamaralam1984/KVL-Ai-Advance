# KVL AI CALL — PHASE 13
# Campaign Management
## Detailed Product, Architecture, Development, QA & Sign-Off Specification

**Project:** KVL AI CALL  
**Phase:** 13 of 20  
**Module:** Campaign Management  
**Status:** Specification / implementation blueprint  
**Dependency gates:** Phases 8–12 (AI Real-Time Voice Engine, AI Brain & Knowledge Base, AI Personality & Agent Builder, Voice Design Studio, AI Call Testing Lab) must be completed, tested and signed off. Campaigns must use approved agent versions and validated test evidence where policy requires it.

---

## 1. Phase Objective

Build a complete **Campaign Management** module to create, configure, manage, schedule, monitor and safely control AI calling campaigns and manual/operator-assisted campaign workflows.

Campaign Management is the operational layer that defines **who to contact, why, with which approved agent, under what rules, during what schedule, and with what outcome tracking**. Phase 13 manages campaign setup and lifecycle; the dialing execution engine is reserved for Phase 14.

### Primary outcomes
1. Create and manage campaigns for a tenant.
2. Configure campaign purpose, goals and outcome criteria.
3. Select approved agent/version and compatible voice/knowledge configuration.
4. Create target audience from CRM lead/contact lists.
5. Import and validate campaign audience.
6. Apply consent, opt-out, DNC, eligibility and contact-window rules.
7. Configure campaign schedule, time zone, attempt limits and pacing policy.
8. Preview campaign and estimate eligible audience.
9. Approve, schedule, pause, resume, cancel and archive campaigns.
10. Monitor campaign status and operational readiness.
11. Provide campaign-level outcomes and operational summaries, without implementing Phase 14 dial execution.
12. Provide tenant-scoped RBAC, audit, validation and QA.

**Phase 13 is Campaign Management—not the actual Auto Dialing Engine.** Phase 14 implements dialing, queues, pacing, retries in execution, worker orchestration and live execution controls.

---

## 2. Scope & Boundaries

### Included
- Campaign workspace and dashboard.
- Campaign creation wizard.
- Campaign purpose, objective and goal.
- Campaign type and mode selection.
- Approved agent/version selection.
- CRM audience selection and campaign list snapshot.
- Audience import and validation.
- Campaign segmentation and filters.
- Consent, DNC, opt-out and eligibility controls.
- Scheduling, time zones, operating windows and holidays.
- Campaign attempt policy configuration.
- Contact prioritization and segmentation rules.
- Campaign preview and readiness validation.
- Campaign approval workflow.
- Campaign lifecycle: draft, validation, ready, pending approval, approved, scheduled, active (status integration only), paused, completed, cancelled, archived.
- Campaign monitoring and summaries.
- Campaign templates.
- Campaign notes, audit trail and revisions.
- API, schema, backend/frontend structure.
- QA, security, sign-off.

### Out of scope (reserved for Phase 14 and beyond)
- Actual auto dialing, predictive/progressive dialer, dialing queue and dialing worker.
- Telephony call execution at campaign scale.
- Live campaign call pacing, concurrency execution and attempt dispatch.
- Production agent/operator call-center interface (Phase 15).
- Full analytics and enterprise reports (Phases 16 and 18).
- Workflow automation engine (Phase 17).
- Billing implementation (Phase 19).
- Production launch finalization (Phase 20).

Campaigns must not place calls during Phase 13 implementation or test runs.

---

## 3. Campaign Types

Allow campaign types to be configured and extended without hard-coded assumptions.

### Initial campaign types
1. **AI Outbound Campaign** — contacts are intended to be handled by a selected AI agent when Phase 14 execution is available.
2. **Human-Assisted Campaign** — designed for an operator/call-center workflow, with execution integration deferred to Phase 15.
3. **Hybrid Campaign** — configured for AI-first or human-assisted routing rules, but execution must remain deferred to later phases.
4. **Follow-up Campaign** — intended for follow-up to previous approved outcomes; source and eligibility must be explicitly defined.
5. **Survey / Feedback Campaign** — structured feedback objectives and result fields.
6. **Reminder Campaign** — non-sensitive reminder use cases, with strict consent and schedule controls.

Campaign type determines configuration presets, but presets cannot bypass safety, consent or tenant policy.

---

## 4. Campaign Lifecycle & State Machine

### States
- `draft`
- `validating`
- `needs_changes`
- `ready`
- `pending_approval`
- `approved`
- `scheduled`
- `active` (future execution integration; Phase 13 should not autonomously initiate calling)
- `paused`
- `completed` (future execution integration or manually marked only under permission)
- `cancelled`
- `archived`

### Suggested state transitions
```text
draft -> validating
validating -> ready | needs_changes
needs_changes -> draft | validating
ready -> pending_approval | approved (if approval is not required)
pending_approval -> approved | needs_changes | cancelled
approved -> scheduled | paused | cancelled
scheduled -> paused | cancelled | active (Phase 14 integration only)
active -> paused | completed | cancelled (Phase 14 integration only)
paused -> approved | scheduled | active (execution integration only)
completed -> archived
cancelled -> archived
```

Transitions must be validated server-side and audited. Do not allow arbitrary status changes through generic PATCH requests.

---

## 5. Campaign Workspace / Information Architecture

Suggested routes:

```text
/app/campaigns
/app/campaigns/new
/app/campaigns/[campaignId]
/app/campaigns/[campaignId]/edit
/app/campaigns/[campaignId]/audience
/app/campaigns/[campaignId]/schedule
/app/campaigns/[campaignId]/agent
/app/campaigns/[campaignId]/validation
/app/campaigns/[campaignId]/approval
/app/campaigns/[campaignId]/monitor
/app/campaigns/templates
/app/campaigns/settings
```

### Workspace navigation
1. **Overview** — campaign counts, drafts, scheduled, paused and recent activity.
2. **Campaign List** — searchable/filterable list.
3. **Create Campaign** — guided wizard.
4. **Audience** — segment, import, validation and snapshot.
5. **Schedule** — time zone, operating window and dates.
6. **Agent & Configuration** — approved agent/version and rules.
7. **Validation** — readiness checks and blockers.
8. **Approval** — reviewer and approval history.
9. **Monitor** — execution status integration placeholder and campaign-level outcomes.
10. **Templates** — reusable campaign configuration.
11. **Settings** — tenant policy, defaults and permissions.

---

## 6. Campaign List & Dashboard

### Campaign list columns
- Campaign name.
- Campaign type.
- Status.
- Agent/version.
- Audience total.
- Eligible audience count (based on latest validation snapshot).
- Schedule/time zone.
- Created by.
- Last updated.
- Approval status.
- Actions.

### Filters
- Status.
- Type.
- Agent.
- Owner.
- Date created.
- Scheduled date.
- Approval status.
- Tags.
- Search name/description.

### Actions
- View.
- Edit (when state and permission allow).
- Duplicate.
- Validate.
- Request approval.
- Approve (permission-gated).
- Schedule (once Phase 14 execution is integrated; in Phase 13 schedule configuration and status only).
- Pause/cancel (state/permission-gated).
- Archive.
- Export campaign configuration or audience snapshot, permission-gated.

### Dashboard metrics
Only display metrics backed by real stored data:
- Total campaigns.
- Draft campaigns.
- Campaigns needing changes.
- Approved campaigns.
- Scheduled campaigns.
- Paused campaigns.
- Recent activity.
- Campaign validation status distribution.
- Audience eligibility summary.

Avoid showing calls made, connects, conversion, cost or live call metrics until execution/analytics integrations provide actual data.

---

## 7. Campaign Creation Wizard

Use a guided multi-step workflow with progress indicator, save draft and validation.

### Step 1 — Basic Information
Fields:
- Campaign name.
- Description.
- Campaign type.
- Objective.
- Tags.
- Owner/team.
- Internal notes.
- Optional external reference.

Validation:
- Required fields.
- Name uniqueness policy (tenant-level configurable).
- Campaign naming and length.
- No unsafe or misleading purpose.

### Step 2 — Campaign Goal & Outcome Definition
- Primary goal.
- Secondary goals.
- Success outcome definition.
- Required captured fields.
- Outcome/disposition categories.
- Campaign-specific variables.
- Completion conditions.
- Goal evaluation notes.

Do not confuse campaign outcome definition with Phase 16 call intelligence analytics.

### Step 3 — Agent Selection
- Select tenant agent.
- Select immutable approved version.
- Display agent status, version and relevant test status from Phase 12.
- Show associated KB and voice profile where relevant.
- Compatibility validation.
- Warn if test evidence is missing or stale according to tenant policy.
- No silent substitution of agent versions after approval.

### Step 4 — Audience Selection
Options:
- CRM saved segment.
- Filter CRM contacts/leads.
- Select list.
- Upload CSV/XLSX.
- Add a small test audience using synthetic test data only.

Audience criteria:
- Tenant scope.
- Lead/contact status.
- Tags.
- Custom fields.
- Source.
- Assignment/team.
- Region/time zone.
- Consent/eligibility.
- Prior campaign outcomes (only if appropriate and permitted).
- Exclusions and suppression lists.

### Step 5 — Audience Validation
Validation should check:
- Schema and required contact fields.
- Phone number formatting and country/region assumptions.
- Duplicate entries within audience.
- Duplicate entries across relevant campaign snapshots.
- Consent status.
- DNC and opt-out.
- Contact eligibility.
- Invalid or missing phone numbers.
- Contact time-zone availability.
- Tenant-level restrictions.
- Campaign-specific data requirements.

Provide validation summary:
- Total records.
- Valid records.
- Eligible records.
- Excluded records.
- Duplicates.
- Invalid records.
- Missing fields.
- Suppressed records.
- Reasons and downloadable validation report (permission-gated).

Never interpret a missing consent field as consent.

### Step 6 — Campaign Schedule
- Start date.
- End date (optional, policy permitting).
- Campaign time zone.
- Allowed contact days.
- Daily contact windows.
- Holiday/blackout rules.
- Campaign operating calendar.
- Schedule configuration snapshot.

Contact windows must be interpreted in the contact's applicable local time when required by policy and law. If contact time zone cannot be reliably determined, flag for review or exclude according to policy rather than guessing.

### Step 7 — Attempt & Contact Policy
Configuration-only in Phase 13; actual enforcement occurs in Phase 14:
- Maximum attempts per contact.
- Minimum interval between attempts.
- Per-day attempt limit.
- Allowed time window.
- Retry eligibility categories.
- Retry exclusions.
- Contact prioritization.
- Optional campaign pacing target, as configuration—not execution.
- Concurrency or resource caps as future execution policy.
- Attempt policy version.

Defaults must be conservative and tenant/legal policy-aware. Never enable unlimited retry behavior.

### Step 8 — Campaign Rules
- Qualification criteria.
- Required data capture.
- Outcome rules.
- Handoff conditions.
- Escalation policy.
- Disqualification/exclusion criteria.
- Follow-up rules.
- Restricted action rules.
- Opt-out handling.
- Consent behavior.
- Agent-specific runtime constraints.

### Step 9 — Preview
Preview:
- Campaign summary.
- Agent/version.
- Audience sample (redacted where appropriate).
- Total and eligible audience.
- Exclusions and reasons.
- Schedule/time zone.
- Attempt policy.
- Outcome definitions.
- Safety/consent summary.
- Approval requirement.
- Phase 14 execution readiness indicator (not call execution).

### Step 10 — Validation & Approval
- Run readiness validation.
- Display blocking errors and warnings.
- Save validation snapshot.
- Submit for approval if required.
- Approval must be explicit and audited.
- Approval applies to the immutable campaign configuration snapshot.
- Material changes invalidate approval and require re-validation/re-approval.

---

## 8. Audience Management & Snapshot

Campaign audience must be snapshotted so that later CRM changes do not silently alter an approved campaign.

### Audience snapshot
- Campaign audience version.
- Source segment/list.
- Snapshot date/time.
- Included record IDs (tenant-scoped).
- Contact fields required for campaign.
- Eligibility state at validation time.
- Exclusion reason.
- Consent state reference.
- DNC/suppression reference.
- Deduplication outcome.
- Snapshot hash/version.

### Audience refresh
- Explicit refresh action.
- Refresh produces a new version.
- Review change summary.
- Material audience changes may invalidate approval.
- Never silently refresh an approved/scheduled campaign.

### Suppression
Suppression sources may include:
- Tenant DNC list.
- Global/regulated suppression sources where integrated and legally appropriate.
- Opt-out records.
- Invalid/blocked contact records.
- Campaign-specific exclusions.
- Contact eligibility rules.

Suppression is not merely a UI filter; it must be enforced by the backend and eventually by Phase 14 execution.

---

## 9. Schedule, Time Zones & Contact Windows

### Schedule configuration
- Start/end date.
- Campaign timezone.
- Contact-specific timezone strategy.
- Allowed weekdays.
- Allowed time windows.
- Holidays/blackout dates.
- Schedule preview.
- Invalid/unknown timezone handling.

### Schedule preview
- Campaign timezone and local-time strategy.
- Contact count per time zone or schedule bucket where available.
- Exclusions due to time windows.
- Calendar view.
- Schedule warnings.
- No fabricated future execution estimates.

### Schedule changes
- Record who changed the schedule.
- Show old/new values.
- Revalidate eligibility.
- Reapproval where policy requires.
- No active calling during Phase 13.

---

## 10. Attempt Policy & Contact Prioritization

Phase 13 stores policy; Phase 14 implements execution.

### Attempt-policy fields
- Max attempts.
- Attempts per day.
- Minimum interval.
- Allowed contact windows.
- Retryable dispositions.
- Non-retryable dispositions.
- Cooldown rules.
- Campaign priority.
- Contact priority strategy.
- Optional queue priority.
- Campaign execution budget/cap (if platform supports it).

### Prioritization options
- CRM priority.
- Segment order.
- Created date.
- Explicit ranking field.
- Manual campaign list order.
- Tenant-approved rules.

Policies must be transparent, testable, versioned and validated. Avoid undocumented prioritization or hidden discriminatory rules.

---

## 11. Approval Workflow

### Approval policy
- Tenant configurable.
- Campaign-type configurable.
- Audience-size threshold configurable.
- Agent/version approval requirement.
- Reviewer role.
- Required evidence.
- Optional second approver for high-risk campaigns.

### Approval record
- Campaign version.
- Approved/rejected.
- Reviewer.
- Timestamp.
- Comment.
- Validation snapshot.
- Audience snapshot version.
- Agent version.
- Approval-policy version.

### Change invalidation
Changes to any of the following may invalidate approval:
- Agent/version.
- Audience snapshot.
- Consent or eligibility rules.
- Contact policy.
- Schedule.
- Goal/outcome definitions.
- Campaign purpose/type.
- External integrations.
- Tenant policy relevant to the campaign.

---

## 12. Campaign Templates

Allow authorized users to create templates from safe configuration snapshots.

Template fields:
- Template name.
- Description.
- Campaign type.
- Agent configuration reference (optional).
- Goal/outcome definitions.
- Audience filters (not personal contact data).
- Schedule defaults.
- Attempt policy.
- Qualification rules.
- Required data fields.
- Tags.
- Owner.
- Version.
- Status.

Template actions:
- Create.
- Edit.
- Duplicate.
- Preview.
- Archive.
- Apply to new campaign.

Templates must not include sensitive contact data or provider secrets. Applying a template creates a new campaign draft, not an active campaign.

---

## 13. Campaign Monitoring (Phase 13 Foundation)

The monitoring page provides configuration and lifecycle status. Execution metrics are placeholders until Phase 14/16 integration is implemented.

### Monitor page
- Campaign lifecycle status.
- Approved configuration snapshot.
- Audience snapshot.
- Schedule.
- Validation history.
- Approval history.
- Activity/audit timeline.
- Future execution status panel (clearly labeled not yet available).
- Operational warnings.
- Cancel/archive actions according to permissions.

### Phase 14 integration contract
When Phase 14 is available, the monitor page may receive real execution data:
- Queue status.
- Execution state.
- Attempt status.
- Call outcomes.
- Retry state.
- Pause/resume controls.
- Runtime health.

Phase 13 must not mock these as real live-call data.

---

## 14. Campaign APIs (Proposed)

All endpoints tenant-scoped, authenticated, permission-checked, audited as appropriate, and protected with pagination, rate limits and idempotency.

### Campaigns
```text
POST   /api/v1/campaigns
GET    /api/v1/campaigns
GET    /api/v1/campaigns/{campaign_id}
PATCH  /api/v1/campaigns/{campaign_id}
POST   /api/v1/campaigns/{campaign_id}/duplicate
POST   /api/v1/campaigns/{campaign_id}/validate
POST   /api/v1/campaigns/{campaign_id}/submit-approval
POST   /api/v1/campaigns/{campaign_id}/approve
POST   /api/v1/campaigns/{campaign_id}/reject
POST   /api/v1/campaigns/{campaign_id}/schedule
POST   /api/v1/campaigns/{campaign_id}/pause
POST   /api/v1/campaigns/{campaign_id}/resume
POST   /api/v1/campaigns/{campaign_id}/cancel
POST   /api/v1/campaigns/{campaign_id}/archive
GET    /api/v1/campaigns/{campaign_id}/activity
GET    /api/v1/campaigns/{campaign_id}/validation
```

### Audience
```text
POST   /api/v1/campaigns/{campaign_id}/audience/select
POST   /api/v1/campaigns/{campaign_id}/audience/import
POST   /api/v1/campaigns/{campaign_id}/audience/validate
POST   /api/v1/campaigns/{campaign_id}/audience/snapshot
GET    /api/v1/campaigns/{campaign_id}/audience
GET    /api/v1/campaigns/{campaign_id}/audience/summary
POST   /api/v1/campaigns/{campaign_id}/audience/refresh
GET    /api/v1/campaigns/{campaign_id}/audience/report
```

### Schedule and policies
```text
GET    /api/v1/campaigns/{campaign_id}/schedule
PUT    /api/v1/campaigns/{campaign_id}/schedule
GET    /api/v1/campaigns/{campaign_id}/attempt-policy
PUT    /api/v1/campaigns/{campaign_id}/attempt-policy
POST   /api/v1/campaigns/{campaign_id}/schedule/preview
```

### Templates
```text
POST   /api/v1/campaign-templates
GET    /api/v1/campaign-templates
GET    /api/v1/campaign-templates/{template_id}
PATCH  /api/v1/campaign-templates/{template_id}
POST   /api/v1/campaign-templates/{template_id}/duplicate
POST   /api/v1/campaign-templates/{template_id}/archive
POST   /api/v1/campaign-templates/{template_id}/apply
```

### Readiness and integrations
```text
GET    /api/v1/campaigns/{campaign_id}/readiness
GET    /api/v1/campaigns/{campaign_id}/agent-compatibility
GET    /api/v1/campaigns/{campaign_id}/execution-status
```

Execution-status endpoint should return an explicit unavailable/not-integrated status in Phase 13, not simulated metrics.

---

## 15. Proposed Database Schema

Adapt to the existing platform schema and migration patterns. Reuse established CRM, tenant, agent, KB, voice, audit and RBAC tables.

### `campaigns`
- `id`
- `tenant_id`
- `name`
- `description`
- `campaign_type`
- `objective`
- `goals` (JSONB)
- `status`
- `owner_id`
- `team_id` nullable
- `tags` (or normalized relation)
- `configuration` (JSONB)
- `current_version`
- `created_by`
- `updated_by`
- `created_at`
- `updated_at`
- `archived_at`

### `campaign_versions`
- `id`
- `tenant_id`
- `campaign_id`
- `version`
- `snapshot` (JSONB)
- `agent_version_id`
- `audience_snapshot_id` nullable
- `schedule_config` (JSONB)
- `attempt_policy` (JSONB)
- `validation_summary` (JSONB)
- `created_by`
- `created_at`

### `campaign_agent_bindings`
- `id`
- `tenant_id`
- `campaign_id`
- `agent_id`
- `agent_version_id`
- `binding_snapshot` (JSONB)
- `created_at`

### `campaign_audience_snapshots`
- `id`
- `tenant_id`
- `campaign_id`
- `version`
- `source_config` (JSONB)
- `summary` (JSONB)
- `snapshot_hash`
- `created_by`
- `created_at`

### `campaign_audience_records`
- `id`
- `tenant_id`
- `audience_snapshot_id`
- `crm_record_id`
- `record_type`
- `eligibility_status`
- `exclusion_reason` nullable
- `snapshot_data_redacted` (JSONB or carefully scoped required fields)
- `created_at`

### `campaign_validation_runs`
- `id`
- `tenant_id`
- `campaign_id`
- `campaign_version_id`
- `status`
- `summary` (JSONB)
- `issues` (JSONB)
- `started_at`
- `completed_at`
- `created_by`

### `campaign_approvals`
- `id`
- `tenant_id`
- `campaign_id`
- `campaign_version_id`
- `decision`
- `reviewer_id`
- `comment`
- `approved_at`
- `approval_snapshot` (JSONB)

### `campaign_schedules`
- `id`
- `tenant_id`
- `campaign_id`
- `schedule_config` (JSONB)
- `schedule_version`
- `created_by`
- `created_at`
- `updated_at`

### `campaign_templates`
- `id`
- `tenant_id` nullable (global template if platform supports it)
- `name`
- `description`
- `template_version`
- `configuration` (JSONB)
- `status`
- `created_by`
- `created_at`
- `updated_at`

### `campaign_activity`
- `id`
- `tenant_id`
- `campaign_id`
- `actor_id`
- `action`
- `safe_metadata` (JSONB)
- `created_at`

### Schema requirements
- Tenant isolation for all tenant-owned rows.
- Foreign keys and indexes.
- Immutable version snapshots.
- Transactional approval/state changes.
- Audit logs for audience exports and approvals.
- RLS where established architecture requires.
- Avoid duplicating CRM contact/lead data beyond necessary, permitted snapshot fields.
- Minimize personal data stored in campaign snapshots.

---

## 16. Frontend Architecture (Suggested)

```text
frontend/
  app/
    campaigns/
      page.tsx
      new/page.tsx
      [campaignId]/page.tsx
      [campaignId]/edit/page.tsx
      [campaignId]/audience/page.tsx
      [campaignId]/schedule/page.tsx
      [campaignId]/agent/page.tsx
      [campaignId]/validation/page.tsx
      [campaignId]/approval/page.tsx
      [campaignId]/monitor/page.tsx
      templates/page.tsx
      settings/page.tsx
  components/campaigns/
    CampaignDashboard.tsx
    CampaignTable.tsx
    CampaignFilters.tsx
    CampaignWizard.tsx
    CampaignBasicsForm.tsx
    CampaignGoalBuilder.tsx
    AgentVersionSelector.tsx
    AudienceSelector.tsx
    AudienceImportWizard.tsx
    AudienceValidationSummary.tsx
    AudienceSnapshotPreview.tsx
    ScheduleBuilder.tsx
    ContactWindowEditor.tsx
    AttemptPolicyEditor.tsx
    CampaignRulesBuilder.tsx
    CampaignPreview.tsx
    CampaignReadinessPanel.tsx
    ApprovalPanel.tsx
    CampaignActivityTimeline.tsx
    CampaignMonitor.tsx
    CampaignTemplateLibrary.tsx
    CampaignReportExport.tsx
    CampaignSafetySummary.tsx
```

### UI/UX requirements
- Premium enterprise operations-console design.
- Responsive.
- Step wizard with save draft.
- Clear validation errors.
- No fake execution metrics.
- Accessible labels, keyboard controls and focus states.
- Confirm pause/cancel/archive actions.
- Audience import preview and clear rejection reasons.
- Explicit approval snapshots.
- Clear warnings for unknown consent/time zone.
- Show test evidence from Phase 12 when available.

---

## 17. Backend Architecture (Suggested)

```text
backend/
  campaigns/
    routes/
      campaigns.py
      audience.py
      schedule.py
      approvals.py
      templates.py
      readiness.py
    services/
      campaign_service.py
      campaign_version_service.py
      audience_service.py
      audience_import_service.py
      eligibility_service.py
      suppression_service.py
      schedule_service.py
      attempt_policy_service.py
      validation_service.py
      approval_service.py
      template_service.py
      campaign_monitor_service.py
    models/
      campaign.py
      campaign_version.py
      audience_snapshot.py
      approval.py
      schedule.py
      template.py
    schemas/
    repositories/
    policies/
```

### Backend requirements
- Reuse Phase 5 CRM.
- Reuse Phase 10 agent/version contracts.
- Validate Phase 12 testing status according to policy.
- Use Phase 11 voice profile reference through the agent snapshot, not duplicate voice configuration.
- Enforce tenant and RBAC checks at each API.
- Implement state-transition service.
- Audience snapshots and versioning.
- Eligibility and suppression checks.
- Import validation.
- Approval invalidation on material change.
- No campaign execution worker in Phase 13.
- Clear Phase 14 integration contract.
- Structured logs and correlation IDs.

---

## 18. Integration Requirements

### Phase 5 — CRM
- Query tenant leads/contacts.
- Select segments and filters.
- Use existing CRM tags and custom fields.
- Import only validated records.
- Keep CRM record ownership and assignment.
- Avoid duplicate data storage.
- Handle CRM deletion/changes according to snapshot and retention policy.

### Phase 8 — AI Real-Time Voice Engine
- Campaign binds to an approved agent/runtime configuration.
- Phase 13 must not start runtime call sessions at campaign scale.
- Validate runtime readiness/capabilities.

### Phase 9 — Knowledge Base
- Use agent's configured KB binding.
- Readiness checks for missing/unavailable collections/indexes where relevant.
- No duplicate KB.

### Phase 10 — Agent Builder
- Bind immutable agent version.
- Snapshot version.
- Validate agent state, required fields, policies and tools.

### Phase 11 — Voice Design Studio
- Validate voice-profile reference and runtime compatibility.
- Use profile version via agent snapshot.

### Phase 12 — Testing Lab
- Display agent version's test evidence.
- Configurable minimum test requirements.
- Flag failed critical tests.
- Policy can block approval for critical test failures or stale test evidence.
- Test reports remain linked to exact version.

### Phase 14 — Auto Dialing Engine
Provide stable contracts for:
- Campaign approved snapshot.
- Audience snapshot.
- Eligibility rules.
- Attempt policy.
- Schedule.
- Campaign state.
- Pause/cancel authorization.
- Execution status and outcomes.

Phase 13 does not dispatch calls.

---

## 19. Security, Privacy & Compliance

- Tenant isolation.
- RBAC and server-side authorization.
- Consent verification and opt-out handling.
- DNC/suppression enforcement.
- Contact-window restrictions.
- Audit logging for campaign edits, approval, audience exports and lifecycle actions.
- Encryption in transit and at rest.
- Import file validation, size limits, type validation and malware scanning where available.
- CSV/XLSX formula-injection prevention on export.
- Sensitive field redaction.
- Minimize PII in campaign snapshots.
- Restrict audience export.
- Provider credentials and secrets server-side.
- Approval and version immutability.
- No live dialing in Phase 13.
- Respect applicable telecom, privacy, consent and marketing regulations.
- No hidden or undocumented targeting rules.

---

## 20. Observability & Metrics

Real stored/configuration metrics:
- Campaign creation rate.
- Campaign lifecycle status counts.
- Validation pass/fail.
- Approval time.
- Audience validation totals.
- Eligible vs excluded counts.
- Audience refresh changes.
- Import failures.
- Schedule validation failures.
- API error rate and latency.
- Campaign state transition failures.
- Export activity.
- Audit events.

Call execution, answer rate, call duration, conversions and dialing metrics must not be shown as real Phase 13 data before Phase 14/16 integrations exist.

---

## 21. QA & Testing Plan

### Unit tests
- Campaign state machine.
- Campaign validation.
- Audience eligibility.
- Suppression.
- Snapshot creation.
- Versioning.
- Approval invalidation.
- Schedule validation.
- Time zone handling.
- Attempt-policy validation.
- Tenant permissions.
- Export redaction.

### Integration tests
- CRM segment/list selection.
- CSV/XLSX import and validation.
- Agent/version binding.
- Phase 12 test evidence.
- KB/voice readiness.
- Approval service.
- Schedule service.
- Campaign template.
- Audit trail.
- Phase 14 contract without actual call dispatch.

### Functional tests
- Create draft.
- Edit.
- Save.
- Duplicate.
- Select audience.
- Import.
- Validate.
- Snapshot.
- Configure schedule.
- Set attempt policy.
- Preview.
- Submit approval.
- Approve/reject.
- Modify approved campaign and verify approval invalidation.
- Pause/cancel/archive.
- Filter and search campaign list.
- Export with permissions.
- Confirm Phase 13 cannot trigger dialing.

### Security tests
- Cross-tenant campaign access.
- Cross-tenant audience access.
- Unauthorized approval.
- Unauthorized export.
- Suppression bypass attempts.
- Import injection.
- CSV formula injection.
- Arbitrary state transition.
- Production execution endpoint access.
- PII exposure.
- Audit manipulation.
- Permission bypass.

### Reliability tests
- Large audience import within configured limits.
- Validation job timeout/retry.
- Duplicate imports.
- Snapshot transaction failure.
- Approval race.
- Schedule/time-zone edge cases.
- CRM records changing during snapshot.
- Worker/API failures.
- Concurrent edits and optimistic locking.

### UX tests
- Responsive wizard.
- Accessible form controls.
- Import progress.
- Validation errors.
- Empty states.
- Approval review.
- Safe destructive-action confirmations.
- Keyboard navigation.

---

## 22. Phase 13 Subphases — Sequential Implementation

### 13.1 Campaign Architecture & Workspace
- Campaign navigation, routes and layout.
- Campaign list and dashboard.
- Tenant/RBAC.
- Base schema and service contracts.
- Lifecycle foundation.
- **Deliverable:** Campaign workspace.

### 13.2 Campaign Creation Wizard & Goals
- Basic details.
- Campaign type.
- Goal/outcome definition.
- Save draft and versioning.
- **Deliverable:** campaign creation flow.

### 13.3 Agent Binding & Readiness
- Select immutable agent version.
- Compatibility and test-evidence checks.
- Agent/KB/voice snapshot.
- **Deliverable:** campaign agent configuration.

### 13.4 Audience Selection, Import & Validation
- CRM selection/filter.
- Import.
- Deduplication.
- Eligibility/suppression.
- Audience preview and snapshot.
- **Deliverable:** validated campaign audience.

### 13.5 Schedule & Contact Policies
- Schedule.
- Time zone and contact windows.
- Holidays/blackout.
- Attempt policy configuration.
- **Deliverable:** schedule and policy configuration.

### 13.6 Campaign Rules, Preview & Validation
- Rules.
- Qualification.
- Data capture.
- Handoff.
- Readiness validation.
- Campaign preview.
- **Deliverable:** campaign readiness panel.

### 13.7 Approval & Lifecycle Management
- Approval workflow.
- State machine.
- Audit.
- Change invalidation.
- Pause/cancel/archive.
- **Deliverable:** controlled campaign lifecycle.

### 13.8 Templates, Monitoring & Phase 14 Contracts
- Template library.
- Configuration monitor.
- Activity timeline.
- Phase 14 contract.
- Execution placeholder without fabricated metrics.
- **Deliverable:** templates and monitoring foundation.

### 13.9 Security, QA, Reliability & Sign-Off
- Security and compliance review.
- Tenant-isolation testing.
- Import/export safety.
- Schedule validation.
- Reliability and UX tests.
- Documentation.
- Resolve blocker/critical defects.
- **Deliverable:** Phase 13 sign-off.

---

## 23. Acceptance Criteria

- [ ] Campaign workspace and list are functional.
- [ ] Campaign creation wizard saves drafts.
- [ ] Campaign types and objectives are configurable.
- [ ] Agent/version selection is tenant-scoped and immutable.
- [ ] Phase 12 evidence is displayed and policy-gated.
- [ ] CRM audience selection and import work.
- [ ] Audience validation and exclusion reasons are available.
- [ ] Suppression/opt-out and consent rules are enforced.
- [ ] Audience snapshots are versioned and auditable.
- [ ] Schedule and contact windows validate.
- [ ] Attempt policy is stored, validated and versioned.
- [ ] Campaign rules and preview work.
- [ ] Readiness validation reports blockers and warnings.
- [ ] Approval workflow is functional and audited.
- [ ] Material changes invalidate approval as required.
- [ ] Templates can be created, applied and archived.
- [ ] Campaign lifecycle transitions are server-validated.
- [ ] Monitoring page uses real configuration/state data.
- [ ] Phase 13 cannot initiate real outbound calls.
- [ ] Tenant isolation and RBAC tests pass.
- [ ] Import/export security and privacy tests pass.
- [ ] Audit, retention and redaction policies are verified.
- [ ] No unresolved blocker/critical security or functional defects remain.
- [ ] Phase 13 sign-off documented before Phase 14 begins.

---

## 24. Developer Execution Rules

1. Implement **13.1 → 13.9 sequentially**.
2. Inspect the existing Phase 1–12 codebase before implementation.
3. Reuse CRM, tenant, RBAC, agent, KB, voice and Testing Lab contracts.
4. Do not build a duplicate CRM or agent configuration system.
5. Do not implement the dialing engine in Phase 13.
6. Never trigger actual calls from Campaign Management during Phase 13.
7. Use immutable campaign, agent and audience snapshots.
8. Enforce consent, opt-out, DNC and contact-window rules server-side.
9. Never assume missing consent means permission.
10. Implement import validation and safe exports.
11. Revalidate and reapprove material configuration changes.
12. Use real backend data; no fake execution metrics.
13. Run unit, integration, functional, security and reliability tests per subphase.
14. Document migrations, APIs, environment variables, dependencies and operational procedures.
15. Maintain subphase progress logs and test evidence.
16. Resolve defects and obtain explicit sign-off before proceeding.
17. Do not start Phase 14 until Phase 13 acceptance criteria are verified.

---

## 25. Phase 13 Sign-Off Template

**Phase:** 13 — Campaign Management  
**Implementation status:** Pending / In Progress / Complete  
**Subphases:** 13.1–13.9  
**Build / commit:**  
**Environment:**  
**Test evidence location:**  
**Known limitations:**  
**Critical / blocker defects:**  
**Security review:** Pass / Fail / Pending  
**Tenant isolation review:** Pass / Fail / Pending  
**Consent / suppression review:** Pass / Fail / Pending  
**QA review:** Pass / Fail / Pending  
**Product sign-off:** Pass / Fail / Pending  
**Approved to proceed to Phase 14:** Yes / No

---

## 26. Final Expected Outcome

The completed Phase 13 will provide a robust, auditable Campaign Management system to configure target audiences, agent versions, campaign goals, contact eligibility, schedule, contact policies, approvals and campaign lifecycle.

It will prepare approved campaign snapshots for the Phase 14 Auto Dialing Engine while ensuring that Campaign Management itself cannot accidentally initiate live calls.
