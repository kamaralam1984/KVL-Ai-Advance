# Campaign API (Phase 13)

Base path: `/api/v1/tenants/{tenant_id}`. Every route is tenant-scoped (RLS), checks RBAC on the server and is audited. Writes need CSRF and a trusted origin. No route here places calls (see [execution endpoints](execution-endpoints.md)). While an execution run is live, `pause`/`resume`/`cancel` and material edits return 409 `execution_live`.

| Method & path | Permission | Notes |
| --- | --- | --- |
| `GET /campaigns/overview`, `GET /campaigns`, `GET /campaigns/catalog` | `campaigns.view` | List filters: `status`, `type`, `agent_id`, `tag`, `q`. Counts come from stored data only |
| `POST /campaigns` | `campaigns.manage` | `{name, campaign_type, objective, description?, tags?, external_ref?, configuration?}` |
| `GET /campaigns/{id}` | view | Includes `allowed_actions` for the caller, `last_validation`, the audience summary and `execution` (unavailable) |
| `PATCH /campaigns/{id}` | manage | Needs `revision` (409 `campaign_revision_conflict`). A material change to a pending, approved, scheduled or paused campaign returns 409 `campaign_change_needs_confirmation` unless `confirm_invalidate: true` |
| `POST /campaigns/{id}/duplicate` | manage | |
| `POST /campaigns/{id}/validate` | manage | Readiness checks. Not blocked → new immutable version and `ready`; blocked → `needs_changes` |
| `GET /campaigns/{id}/readiness` | view | Live checks, not stored |
| `POST /campaigns/{id}/submit-approval · approve · reject · schedule · pause · resume · cancel · archive` | manage / approve / operate | Body `{comment?, acknowledge_warnings?}`. An invalid state returns 409 `campaign_invalid_transition`. Other errors: `campaign_self_approval`, `campaign_reject_reason`, `campaign_schedule_missing` |
| `GET /campaigns/{id}/activity · approvals · versions` | view | Timeline, approval records and immutable versions |
| `POST /campaigns/{id}/audience/snapshot` `{confirm_invalidate}` | manage | Builds a new immutable snapshot from the configured source |
| `POST /campaigns/{id}/audience/import?confirm_invalidate=` (multipart `file`) | manage | CSV/XLSX up to 5 MB and 10,000 rows, matched to CRM leads by phone |
| `GET /campaigns/{id}/audience?eligibility=&offset=&limit=` | view | Phones are masked without `crm.leads.contact_details` |
| `GET /campaigns/{id}/audience/report` | `campaigns.export` | CSV, formula-safe, audited |
| `GET /campaigns/{id}/schedule/preview` | view | Calendar and per-time-zone windows; no execution estimates |
| `GET /campaigns/{id}/execution-status` | view | `{available: true, phase: 14, reason}`: execution happens in the [Phase 14 console](execution-endpoints.md) |
| `GET /campaigns/{id}/execution-contract` | view | Approved snapshot hand-off for Phase 14 |
| `GET/PUT /campaign-settings` | view / `campaigns.settings` | Versioned workspace policy |
| `GET/POST /campaign-templates`, `GET/PATCH /campaign-templates/{id}`, `POST …/duplicate · archive · apply` | view / manage | Templates never hold contact data. `apply` creates a draft |
