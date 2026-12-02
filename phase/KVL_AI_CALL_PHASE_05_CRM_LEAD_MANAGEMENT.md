# KVL AI CALL — Phase 05: CRM & Lead Management
## Detailed Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 05 of 20  
**Phase Name:** CRM & Lead Management  
**Dependencies:** Phase 01 (Project Foundation), Phase 02 (Authentication & Security), Phase 03 (Multi-Tenant SaaS System), and Phase 04 (Main Dashboard / Control Center) must be completed, tested and approved.  
**Objective:** Build a tenant-isolated CRM and Lead Management system that allows users to capture, import, organize, assign, qualify, search, manage, and prepare leads for calling campaigns. It must become the reliable customer-data foundation for the calling, AI, campaign, automation and analytics modules.

> **Design direction:** The CRM must fit KVL AI CALL's premium telecom-machine/control-console identity. It should be highly functional, modern, animated in restrained ways, fast for large datasets, and designed around real workflows—not generic AI-generated dashboard cards. Animation should support interaction, not distract from lead operations.

> **Completion rule:** Phase 5 is complete only after CRM CRUD, import/export, assignment, filtering, deduplication, lead history, permissions and tenant isolation are implemented and tested. A visual-only CRM or mock data is not acceptable.

---

# 1. Phase 5 Objectives

By completion:

- [ ] CRM and lead architecture documented.
- [ ] Tenant-scoped lead/contact/company data model implemented.
- [ ] Lead create, view, edit and archive/delete policy implemented.
- [ ] Bulk import from CSV and XLSX supported, subject to library/security review.
- [ ] Import mapping and validation implemented.
- [ ] Duplicate detection and resolution workflow implemented.
- [ ] Search, filters, sorting and pagination implemented.
- [ ] Lead tags and custom fields foundation implemented.
- [ ] Lead assignment and reassignment implemented.
- [ ] Lead pipeline/status foundation implemented.
- [ ] Lead notes and activity history implemented.
- [ ] Consent, source and do-not-contact fields implemented.
- [ ] Lead data export implemented with permission checks.
- [ ] Lead list and profile UI implemented.
- [ ] API contracts documented.
- [ ] Audit events and access controls implemented.
- [ ] Tenant isolation tests pass.
- [ ] QA, performance and sign-off complete.

---

# 2. Scope

## In Scope

- CRM workspace.
- Leads list.
- Lead profile/details.
- Create/edit/archive/delete (according to retention policy).
- Bulk CSV/XLSX import.
- Import preview and column mapping.
- Validation and import error report.
- Duplicate detection.
- Lead assignment and reassignment.
- Tags.
- Custom fields foundation.
- Pipeline/status foundation.
- Notes.
- Activity timeline.
- Source attribution.
- Consent and opt-out status.
- Do-not-contact suppression.
- Search/filter/sort/pagination.
- Bulk operations.
- CSV export.
- Tenant-aware API.
- Permission model.
- Audit events.
- QA and documentation.

## Not In Scope Yet

- Actual outbound calling and provider integration (Phase 6 onward).
- Functional mobile dialer (Phase 7).
- AI live voice calling (Phase 8).
- AI Brain and knowledge training (Phase 9).
- AI Caller builder (Phase 10).
- Campaign execution and auto-dialing (Phase 13–14).
- Call recording/transcription intelligence (Phase 16).
- Workflow automation (Phase 17).
- Advanced analytics (Phase 18).
- SaaS billing and wallet (Phase 19).

CRM may prepare lead data and statuses for later phases, but must not simulate calls or campaign execution.

---

# 3. CRM Product Design

CRM should answer:

1. Who is this lead?
2. How did they enter the system?
3. Which workspace owns the lead?
4. Who is responsible for this lead?
5. What stage/status is the lead in?
6. What is the lead's preferred language and contact method?
7. Is the contact eligible to be called or contacted?
8. What happened previously?
9. What is the next action?
10. How can this lead be selected for a future campaign?

---

# 4. UI/UX Design Direction

## 4.1 Lead Operations Console

Design a sophisticated CRM operations interface:

- Structured data table.
- Clear column hierarchy.
- Dense-but-readable layouts.
- Professional typography.
- Strong interaction feedback.
- Functional status chips.
- Compact, useful panels.
- Responsive filters.
- Accessible controls.
- Purposeful motion.
- No excessive gradients/glow/glass effects.
- No fake AI visualizations.

## 4.2 CRM Navigation

Suggested navigation:

- CRM Overview.
- Leads.
- Companies (optional if implemented).
- Contacts (may be unified with lead/contact model; document decision).
- Pipeline.
- Tags.
- Import History.
- Custom Fields (admin/owner permission).
- CRM Settings.

Do not duplicate lead and contact entities unnecessarily. Document the chosen lifecycle: lead may transition into contact/customer, or the platform may use one unified person record.

## 4.3 Leads Table

Recommended columns:

- Selection checkbox.
- Lead name.
- Phone number (masked where role/access requires).
- Email.
- Company/business.
- Source.
- Assigned user.
- Status/pipeline stage.
- Tags.
- Preferred language.
- Consent/contact eligibility indicator.
- Last activity.
- Created date.
- Actions.

Requirements:
- Configurable columns where feasible.
- Sortable fields.
- Pagination.
- Search.
- Filter panel.
- Bulk selection.
- Row action menu.
- Responsive handling.
- Clear empty state.
- Loading skeleton.
- Error state.
- Keyboard accessibility.

## 4.4 Lead Profile

Create a dedicated lead detail view, drawer or page.

Sections:
- Header: name, status, assigned member, tags.
- Contact details.
- Company/business details.
- Source attribution.
- Preferred language.
- Consent/contact eligibility.
- Custom fields.
- Notes.
- Activity timeline.
- Follow-up date/next action field (CRM foundation; actual automation later).
- Audit/history where permission allows.

Do not expose sensitive fields to users without permission.

---

# 5. Database Model

Adapt these entities to the Phase 1 schema and tenancy rules. Do not duplicate existing user/tenant tables.

## 5.1 `leads`

Suggested fields:

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID | Tenant ownership |
| `first_name` | VARCHAR, nullable | First name |
| `last_name` | VARCHAR, nullable | Last name |
| `display_name` | VARCHAR, nullable | Display name if used |
| `phone_e164` | VARCHAR, nullable | Normalized phone number |
| `phone_raw` | VARCHAR, nullable | Original phone input, if policy allows |
| `email` | VARCHAR, nullable | Email |
| `company_name` | VARCHAR, nullable | Company |
| `job_title` | VARCHAR, nullable | Job title |
| `website` | VARCHAR, nullable | Website |
| `address` | JSONB or normalized fields | Address |
| `source` | VARCHAR | Source category |
| `source_detail` | VARCHAR, nullable | Attribution detail |
| `preferred_language` | VARCHAR, nullable | Preferred language |
| `status` | VARCHAR/ENUM | Lead lifecycle status |
| `assigned_user_id` | UUID, nullable | Assigned workspace member |
| `priority` | VARCHAR/ENUM, nullable | Priority |
| `contact_eligibility` | VARCHAR/ENUM | Eligible, restricted, unknown etc. |
| `consent_status` | VARCHAR/ENUM, nullable | Consent status according to policy |
| `consent_source` | VARCHAR, nullable | Consent evidence source |
| `consent_at` | TIMESTAMPTZ, nullable | Consent time |
| `do_not_contact` | BOOLEAN | Suppression flag |
| `next_action_at` | TIMESTAMPTZ, nullable | Follow-up planning |
| `notes_summary` | TEXT, nullable | Optional summary |
| `created_by_user_id` | UUID | Creator |
| `created_at` | TIMESTAMPTZ | Created |
| `updated_at` | TIMESTAMPTZ | Updated |
| `archived_at` | TIMESTAMPTZ, nullable | Archive |

Requirements:
- Tenant-aware indexes.
- Normalize phone numbers where feasible.
- Do not assume a phone number is valid merely because it parses.
- Preserve raw input only when justified and protected.
- Avoid unnecessary sensitive data collection.
- DNC/opt-out status must not be overwritten by import or ordinary edits without an explicit, authorized policy.

## 5.2 `lead_tags`

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID | Tenant ownership |
| `name` | VARCHAR | Tag name |
| `color_key` | VARCHAR, nullable | UI color token |
| `created_at` | TIMESTAMPTZ | Creation |

## 5.3 `lead_tag_assignments`

- `tenant_id`
- `lead_id`
- `tag_id`
- `created_at`

Use tenant-safe foreign keys/constraints where practical.

## 5.4 `lead_custom_field_definitions`

Suggested fields:
- `id`
- `tenant_id`
- `field_key`
- `label`
- `field_type`
- `options` JSONB
- `required`
- `validation_rules` JSONB
- `position`
- `created_at`
- `updated_at`

Supported initial field types:
- Text.
- Number.
- Date.
- Boolean.
- Single select.
- Multi-select (if implementation is approved).

Requirements:
- Validate field definitions.
- Avoid arbitrary unsafe execution.
- Document custom-field query/filter limitations.
- Prevent destructive field changes that silently erase data.

## 5.5 `lead_custom_field_values`

Suggested fields:
- `tenant_id`
- `lead_id`
- `field_definition_id`
- `value` JSONB or appropriately typed storage
- `updated_at`

Choose a queryable and validated storage strategy. Document indexing limits.

## 5.6 `lead_notes`

- `id`
- `tenant_id`
- `lead_id`
- `author_user_id`
- `note`
- `created_at`
- `updated_at`

Requirements:
- Permission checks.
- Safe formatting.
- Audit where required.

## 5.7 `lead_activity_events`

- `id`
- `tenant_id`
- `lead_id`
- `actor_user_id`, nullable
- `event_type`
- `metadata` JSONB
- `created_at`

Record meaningful events, such as:
- Lead created.
- Lead updated.
- Assigned/reassigned.
- Status changed.
- Tag added/removed.
- Import created.
- Note added.
- Lead archived.
- Contact eligibility updated.

Avoid storing secrets or unnecessary personal data in event metadata.

## 5.8 `lead_import_jobs`

Suggested fields:
- `id`
- `tenant_id`
- `created_by_user_id`
- `file_name`
- `file_type`
- `status`
- `total_rows`
- `valid_rows`
- `invalid_rows`
- `duplicate_rows`
- `created_rows`
- `updated_rows`
- `error_report_reference`, nullable
- `started_at`
- `completed_at`
- `created_at`

## 5.9 `lead_import_row_errors`

Suggested fields:
- `id`
- `tenant_id`
- `import_job_id`
- `row_number`
- `error_code`
- `error_message`
- `safe_row_context` JSONB
- `created_at`

Protect error reports and avoid logging full sensitive rows unnecessarily.

---

# 6. Lead Status & Pipeline

Implement an initial configurable or fixed pipeline, with documented choice.

Suggested statuses:

1. New.
2. Attempted/Contacted.
3. Interested.
4. Follow-up Required.
5. Qualified.
6. Demo/Appointment Pending (not a booking system yet).
7. Converted.
8. Not Interested.
9. Archived.

Requirements:
- Status transitions documented.
- Permissions.
- Audit events.
- Bulk status update.
- Filter by status.
- Avoid claiming a conversion unless the conversion event is defined.
- Preserve DNC/opt-out independently of pipeline status.

A lead being “Not Interested” does not automatically imply all lawful contact permissions have been revoked; however, explicit opt-out must override normal campaign eligibility. Model these concepts separately.

---

# 7. Lead Creation & Editing

## 7.1 Create Lead

Fields:
- Name.
- Phone.
- Email.
- Company.
- Job title.
- Website.
- Address.
- Source.
- Source detail.
- Preferred language.
- Status.
- Assigned member.
- Tags.
- Custom fields.
- Consent/contact eligibility, when supported.
- Next action/follow-up date.

Requirements:
- Field validation.
- Tenant membership.
- Permission checks.
- Duplicate warning.
- Audit event.
- Success/error state.
- Avoid requiring unnecessary fields.

## 7.2 Edit Lead

- Editable field permissions.
- Validation.
- Audit/history.
- DNC protection.
- Duplicate check for changed identifiers.
- Save and cancel behavior.
- Conflict handling where applicable.

## 7.3 Archive/Delete

- Prefer archive for normal operational removal.
- Define hard-delete and retention policy.
- Protect leads with relevant audit/history/records where policy requires.
- Permission checks.
- Confirm destructive actions.
- Audit events.
- Ensure archived leads are excluded from normal active lists but can be retrieved by permitted users.

---

# 8. CSV/XLSX Import System

## 8.1 Import Workflow

1. Upload file.
2. Validate file type, size and safety.
3. Parse rows.
4. Preview.
5. Map columns.
6. Validate fields.
7. Preview duplicates.
8. Select import behavior.
9. Confirm.
10. Run import.
11. Display progress/result.
12. Download error report, if applicable.

## 8.2 Supported Formats

- CSV.
- XLSX, if the chosen parser is approved and security-tested.

Do not accept executable macros or unsupported file types. XLSX parsing must be safe and resource-limited.

## 8.3 Column Mapping

Allow users to map columns to:
- Name.
- Phone.
- Email.
- Company.
- Job title.
- Website.
- Source.
- Language.
- Status.
- Assigned member.
- Tags.
- Custom fields.

Requirements:
- Auto-suggest mappings.
- Manual mapping.
- Required-field validation.
- Mapping preview.
- Reusable mapping templates only if approved.

## 8.4 Validation

Validate:
- File structure.
- Row limits.
- Field lengths.
- Email syntax.
- Phone parsing/normalization.
- Duplicate candidate.
- Invalid enum values.
- Custom-field type.
- Tenant assignment.
- Contact eligibility fields.

Do not infer consent from import presence. Importing a lead must not imply consent to call or message.

## 8.5 Duplicate Detection

Configurable duplicate keys may include:
- Normalized phone.
- Email.
- Phone+email.

Requirements:
- Tenant-scoped.
- Preview duplicates.
- Choose import policy:
  - Skip duplicates.
  - Update existing record (only permitted fields and policy).
  - Import as separate record, if policy permits.
- Preserve opt-out and suppression status.
- Prevent accidental cross-tenant matching.
- Document match algorithm and limitations.

## 8.6 Import Results

Display:
- Total rows.
- Valid rows.
- Invalid rows.
- Duplicate rows.
- Created rows.
- Updated rows.
- Skipped rows.
- Errors.
- Duration.
- Status.

## 8.7 Import Performance & Safety

- Size and row limits.
- Streaming/batched parsing where feasible.
- Background job for large imports.
- Rate limits.
- Resource limits.
- Progress tracking.
- Retry/idempotency.
- Secure temporary file handling.
- File cleanup/retention.
- No sensitive file paths exposed.
- Tenant isolation.
- Import authorization.

---

# 9. Lead Assignment & Team Handling

Implement:
- Assign lead to permitted workspace member.
- Reassign lead.
- Bulk assignment.
- Unassigned leads filter.
- Assigned member filter.
- Assignment history/activity event.
- Role-based restrictions.
- Validate member belongs to tenant and is active.

Optional assignment modes, if scope permits:
- Manual.
- Simple round-robin.

Do not implement complex auto-assignment rules/workflow automation in this phase unless approved; those belong to later automation work.

---

# 10. Search, Filter, Sort & Pagination

## Search
Search permitted fields:
- Name.
- Phone.
- Email.
- Company.
- Lead ID.

Requirements:
- Tenant-scoped.
- Input validation.
- Safe query construction.
- Debounce on frontend.
- Clear search.

## Filters
Initial filters:
- Status.
- Assigned member.
- Source.
- Tags.
- Preferred language.
- Created date.
- Updated date.
- Next action/follow-up date.
- Contact eligibility.
- Archived state.

## Sorting
- Created date.
- Updated date.
- Name.
- Status.
- Assigned member.
- Next action.

## Pagination
- Server-side pagination.
- Document default/max page size.
- Stable sorting.
- Avoid loading all leads into browser.
- Preserve filter state when appropriate.

---

# 11. Tags & Custom Fields

## Tags
- Create.
- Rename.
- Delete (with confirmation and assignment policy).
- Apply/remove.
- Bulk apply/remove.
- Filter.
- Tenant scoped.
- Permission checks.

## Custom Fields
- Define fields.
- Field types.
- Validation.
- Display on lead profile.
- Import mapping.
- Basic filtering where feasible.
- Permission checks.
- Audit field-definition changes.

---

# 12. Consent, Contact Eligibility & DNC

Implement clear contact eligibility and suppression fields.

Requirements:
- Separate consent evidence from general lead status.
- Separate DNC/opt-out from pipeline.
- Capture consent source, timestamp and scope when available and lawful.
- Maintain tenant-level suppression rules.
- Respect applicable local telecom, privacy and marketing rules.
- Do not assume import or signup automatically grants outbound-call permission.
- Opt-out must be accessible and protected.
- DNC/opt-out state must not be overwritten by ordinary imports.
- Provide authorized updates and audit trail.
- Future campaign selection must check suppression/eligibility.
- Document the limitations of Phase 5 and the campaign enforcement gate for Phase 13/14.

This phase lays the CRM foundation; a complete legal compliance program remains part of Phase 20 and applicable provider/telecom integration phases.

---

# 13. CRM Bulk Operations

Implement permitted bulk actions:
- Assign/reassign.
- Add tags.
- Remove tags.
- Change status.
- Archive.
- Export.
- Import.

Requirements:
- Selection across pages must be clearly defined.
- Confirm destructive or high-impact operations.
- Permission checks.
- Batch limits.
- Progress/result.
- Audit events.
- Partial failure handling.
- No cross-tenant operations.

---

# 14. Export

Implement CSV export.

Requirements:
- Permission check.
- Tenant scoped.
- Export selected or filtered records.
- Respect field access.
- Respect DNC/consent fields as appropriate.
- Avoid exporting sensitive data by default.
- Document exported columns.
- Secure file delivery.
- Expiration/cleanup of generated files where applicable.
- Audit export events.
- Protect against spreadsheet formula injection in exported CSV cells.

XLSX export can be deferred if CSV meets the initial requirements.

---

# 15. CRM API Contracts

Illustrative API routes; adapt to established Phase 1 conventions.

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/leads` | GET | List/search/filter/paginate leads |
| `/api/v1/leads` | POST | Create lead |
| `/api/v1/leads/{lead_id}` | GET | Lead details |
| `/api/v1/leads/{lead_id}` | PATCH | Update lead |
| `/api/v1/leads/{lead_id}` | DELETE | Archive or policy-based removal |
| `/api/v1/leads/{lead_id}/notes` | GET/POST | Notes |
| `/api/v1/leads/{lead_id}/activity` | GET | Activity timeline |
| `/api/v1/leads/{lead_id}/tags` | POST/DELETE | Tag assignment |
| `/api/v1/leads/bulk` | POST | Bulk actions |
| `/api/v1/leads/imports` | POST | Start import |
| `/api/v1/leads/imports/{job_id}` | GET | Import status |
| `/api/v1/leads/imports/{job_id}/errors` | GET | Error report |
| `/api/v1/leads/export` | POST | Create export |
| `/api/v1/lead-tags` | GET/POST | Tag management |
| `/api/v1/lead-tags/{tag_id}` | PATCH/DELETE | Tag changes |
| `/api/v1/lead-custom-fields` | GET/POST | Custom field definitions |
| `/api/v1/lead-custom-fields/{field_id}` | PATCH/DELETE | Custom field changes |
| `/api/v1/crm/overview` | GET | CRM summary, if required |

Routes and request/response schemas must be documented. All endpoints require validated tenant context and authorization.

---

# 16. Frontend Structure

Suggested:

```text
apps/web/
├── app/
│   └── (protected)/
│       └── crm/
│           ├── page.tsx
│           ├── leads/
│           │   ├── page.tsx
│           │   ├── new/
│           │   └── [lead_id]/
│           ├── import/
│           ├── tags/
│           └── settings/
├── features/
│   └── crm/
│       ├── components/
│       │   ├── lead-table/
│       │   ├── lead-profile/
│       │   ├── lead-form/
│       │   ├── lead-import/
│       │   ├── duplicate-review/
│       │   ├── lead-filters/
│       │   ├── lead-tags/
│       │   ├── lead-activity/
│       │   └── bulk-actions/
│       ├── hooks/
│       ├── services/
│       ├── schemas/
│       └── types/
├── lib/
└── tests/
```

Adapt to existing project structure.

---

# 17. Backend Structure

Suggested:

```text
apps/api/app/
├── api/
│   └── v1/
│       └── endpoints/
│           ├── leads.py
│           ├── lead_imports.py
│           ├── lead_tags.py
│           └── lead_custom_fields.py
├── models/
│   ├── lead.py
│   ├── lead_tag.py
│   ├── lead_note.py
│   ├── lead_activity.py
│   └── lead_import.py
├── schemas/
│   └── crm/
├── repositories/
│   └── crm/
├── services/
│   └── crm/
├── core/
│   ├── tenant_context.py
│   └── authorization.py
├── db/
└── tests/
```

Reuse established Phase 1–3 services and tenant context. Do not duplicate authorization or tenant isolation.

---

# 18. Testing Plan

## 18.1 CRUD
- Create lead.
- Read lead.
- Update lead.
- Archive lead.
- Restore, if implemented.
- Validation.
- Audit events.

## 18.2 Import
- Valid CSV.
- Valid XLSX, if supported.
- Invalid file.
- Malformed file.
- Large file limits.
- Mapping.
- Validation.
- Duplicate preview.
- Import policy.
- Partial failure.
- Retry/idempotency.
- Error report.
- Temporary-file cleanup.

## 18.3 Duplicate Handling
- Duplicate phone.
- Duplicate email.
- Different formatting.
- Same tenant.
- Cross-tenant.
- Update vs skip.
- DNC preservation.

## 18.4 Search & Filters
- Each filter.
- Combined filters.
- Sorting.
- Pagination.
- Search fields.
- Empty results.
- Invalid query.

## 18.5 Assignment & Roles
- Assign active tenant member.
- Reject non-member.
- Reject inactive member.
- Reassign.
- Bulk assignment.
- Assignment history.
- Permission denial.

## 18.6 Tenant Isolation
- Tenant A cannot list Tenant B leads.
- Tenant A cannot read Tenant B lead by ID.
- Tenant A cannot update/delete Tenant B lead.
- Tenant A cannot import into Tenant B.
- Tenant A cannot export Tenant B.
- Tenant A cannot assign Tenant B member.
- Tenant A cannot access Tenant B notes/activity/tags/custom fields.
- Tenant-scoped duplicate detection.
- Tenant-scoped cache.
- Tenant switching resets CRM data.

## 18.7 Consent & DNC
- Import does not create implied consent.
- DNC remains protected.
- Opt-out cannot be overwritten by ordinary import.
- Eligibility filters work.
- Audit events recorded.
- Restricted records excluded from future eligible-call selection rules.

## 18.8 Export
- Permission checks.
- Tenant scoping.
- Selected/filtered data.
- Formula-injection protection.
- Sensitive field exclusion.
- Export audit event.
- Secure file delivery.

## 18.9 UI
- Desktop/tablet/mobile.
- Lead table.
- Profile.
- Import wizard.
- Filters.
- Bulk actions.
- Loading/error/empty states.
- Keyboard accessibility.
- Reduced motion.
- Screen-reader labels.

---

# 19. Implementation Subphases

## Subphase 5.1 — CRM Architecture & UX
- [ ] Review Phases 1–4.
- [ ] Define lead/contact lifecycle.
- [ ] Define CRM data model.
- [ ] Define lead pipeline.
- [ ] Define UI and table design.
- [ ] Define permissions.
- [ ] Define consent and eligibility policy.
- [ ] Review architecture.

**Evidence:** CRM architecture and UX approved.

## Subphase 5.2 — Database & API Foundation
- [ ] Create migrations.
- [ ] Implement tenant-scoped models.
- [ ] Implement constraints and indexes.
- [ ] Implement CRUD API.
- [ ] Implement authorization.
- [ ] Implement tests.

**Evidence:** Lead CRUD APIs pass.

## Subphase 5.3 — Lead Table & Profile
- [ ] Implement lead table.
- [ ] Implement search.
- [ ] Implement sorting/pagination.
- [ ] Implement filters.
- [ ] Implement lead detail/profile.
- [ ] Implement create/edit.
- [ ] Implement archive.
- [ ] Implement UI states.
- [ ] Test.

**Evidence:** Lead management end-to-end flow works.

## Subphase 5.4 — Import & Duplicate Detection
- [ ] Upload file.
- [ ] Validate file.
- [ ] Preview.
- [ ] Mapping.
- [ ] Duplicate detection.
- [ ] Import policy.
- [ ] Background job/limits.
- [ ] Error report.
- [ ] Progress/results.
- [ ] Test.

**Evidence:** Import lifecycle and duplicate tests pass.

## Subphase 5.5 — Assignment, Pipeline & Bulk Actions
- [ ] Assignment.
- [ ] Reassignment.
- [ ] Bulk assignment.
- [ ] Status/pipeline.
- [ ] Bulk status.
- [ ] Bulk archive.
- [ ] Bulk tags.
- [ ] Test.

**Evidence:** Assignment and bulk workflows pass.

## Subphase 5.6 — Tags, Custom Fields, Notes & History
- [ ] Tag CRUD.
- [ ] Tag assignment.
- [ ] Custom field definitions.
- [ ] Custom field values.
- [ ] Notes.
- [ ] Activity timeline.
- [ ] Audit events.
- [ ] Test.

**Evidence:** Lead profile history and metadata work.

## Subphase 5.7 — Contact Eligibility & DNC
- [ ] Implement eligibility model.
- [ ] Implement consent evidence fields.
- [ ] Implement suppression protection.
- [ ] Implement import protections.
- [ ] Implement filters.
- [ ] Implement audit events.
- [ ] Test.

**Evidence:** Eligibility and DNC protections pass.

## Subphase 5.8 — Export & CRM Overview
- [ ] Implement filtered export.
- [ ] Implement selected export.
- [ ] Formula injection protection.
- [ ] Export permissions.
- [ ] Export audit events.
- [ ] CRM overview widgets, if included.
- [ ] Test.

**Evidence:** Export safely returns permitted tenant data.

## Subphase 5.9 — QA, Security, Performance & Sign-Off
- [ ] Run unit tests.
- [ ] Run integration tests.
- [ ] Run tenant isolation suite.
- [ ] Run import security tests.
- [ ] Run performance checks.
- [ ] Run accessibility checks.
- [ ] Review permissions.
- [ ] Fix critical/high defects.
- [ ] Update documentation.
- [ ] Complete sign-off report.

**Evidence:** Phase 5 completion report.

---

# 20. Documentation Deliverables

- `docs/crm/crm-overview.md`.
- `docs/crm/lead-lifecycle.md`.
- `docs/crm/data-model.md`.
- `docs/crm/import-and-duplicate-detection.md`.
- `docs/crm/lead-assignment.md`.
- `docs/crm/lead-pipeline.md`.
- `docs/crm/custom-fields-and-tags.md`.
- `docs/crm/contact-eligibility-and-dnc.md`.
- `docs/api/crm-api.md`.
- `docs/testing/crm-test-plan.md`.
- Updated README, where required.

---

# 21. Phase 5 Acceptance Criteria

- [ ] CRM architecture documented.
- [ ] Lead create/read/update/archive works.
- [ ] Lead table and profile work.
- [ ] Search/filter/sort/pagination work.
- [ ] Import workflow works.
- [ ] Import validation and mapping work.
- [ ] Duplicate detection works.
- [ ] Assignment and reassignment work.
- [ ] Pipeline/status works.
- [ ] Tags work.
- [ ] Custom fields work, if included in scope.
- [ ] Notes and activity history work.
- [ ] Contact eligibility and DNC protections work.
- [ ] Bulk operations work.
- [ ] CSV export works safely.
- [ ] Permissions are enforced server-side.
- [ ] Tenant isolation tests pass.
- [ ] UI is responsive and accessible.
- [ ] Performance is reviewed.
- [ ] Documentation is complete.
- [ ] No critical/high Phase 5 defects remain.

---

# 22. Developer Execution Rules

1. Read the Master Roadmap and Phase 1–4 completion reports.
2. Work only within Phase 5 scope.
3. Reuse Phase 3 tenant context and authorization.
4. Never trust client-supplied tenant IDs without validation.
5. Do not assume imported leads have consent to call.
6. Protect opt-outs and DNC state.
7. Do not use mock data in production CRM.
8. Do not expose cross-tenant records.
9. Use migrations for schema changes.
10. Use secure, resource-limited file parsing.
11. Do not log unnecessary sensitive lead data.
12. Enforce permission checks on every protected action.
13. Audit sensitive/bulk/export actions.
14. Document deviations.
15. Report changed files, migrations, tests, import validation and isolation results.
16. Do not begin Phase 6 until Phase 5 is reviewed and approved.

---

# 23. Developer Completion Report Template

```markdown
# Phase 5 Completion Report

## Status
- [ ] Complete
- [ ] Incomplete

## CRM architecture
- ...

## Lead lifecycle
- ...

## Implemented features
- ...

## Files changed
- ...

## Migrations
- ...

## API endpoints
- ...

## Import/duplicate handling
- ...

## Assignment/pipeline
- ...

## Consent/DNC controls
- ...

## Tenant isolation results
| Test | Result | Notes |
|---|---|---|
| Lead list isolation | | |
| Lead detail isolation | | |
| Update/delete isolation | | |
| Import isolation | | |
| Export isolation | | |
| Assignment isolation | | |
| Notes/activity isolation | | |
| DNC preservation | | |

## Performance
- ...

## Accessibility
- ...

## Issues remaining
- ...

## Deviations
- ...

## Evidence
- ...

## Sign-off recommendation
- [ ] Ready for Phase 6
- [ ] Not ready for Phase 6
```

---

## Phase 5 Definition of Done

Phase 5 is complete only when the CRM is implemented with verified tenant-scoped lead data, lead lifecycle and import workflows work, duplicate/assignment/eligibility controls are verified, isolation and QA tests pass, and the completion report is approved.

**Next phase:** Phase 06 — Telephony & Provider Integration. Phase 6 must not begin until Phase 5 sign-off.
