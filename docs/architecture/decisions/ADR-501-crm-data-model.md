# ADR-501 — CRM Data Model: One Person Record, Fixed Pipeline

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 05

## Decision

- **Unified person record (`leads`).** A lead becomes a customer through status `converted`, with no separate contacts table to drift out of sync. Companies are a text field (`company_name`); a `companies` entity can be added later without changing the lead model.
- **Fixed pipeline:** `new → contacted → interested → follow_up → qualified → appointment_pending → converted | not_interested`. Any transition is allowed, and every change writes `lead.status_changed`. Archive is **not** a status: it is `archived_at`, so a lead keeps its pipeline position when archived and restored. Configurable pipelines are deferred until campaigns need them.
- **Tenant integrity:** every CRM table has `tenant_id` and RLS (standard policy, no platform clause). Child tables use composite FKs `(tenant_id, lead_id) → leads(tenant_id, id)`, so a row can never point at another tenant's lead.
- **Phone numbers:** E.164 via libphonenumber, stored only when `is_valid_number` is true, so parsing alone is not enough. The default region comes from the workspace locale (`en-IN` / `hi-IN` → IN, `en-US` → US, `en-GB` → GB), otherwise `+` is required. Raw input is **not stored**, because it isn't needed.
- **Search:** generated `search_text` column (names, email, company, phone) with a `pg_trgm` GIN index; phone-digit matching only for phone-like queries; LIKE wildcards escaped.
- **Custom fields:** definitions per tenant (text, number, date, boolean, select, multi_select), values in JSONB, validated server-side. Key and type are immutable. Removing an option that is in use is refused, and deleting a field with values needs explicit confirmation. Filtering supports a single field equals value (multi-select uses contains).
- **Retention:** archive is the normal removal. **Hard delete** is only for archived leads and only by owner/admin (covers privacy erasure requests); it cascades notes, tags, values and history, and is recorded in the tenant audit log.
