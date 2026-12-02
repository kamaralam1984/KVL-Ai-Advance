# Tenant-Aware Development Checklist

Use this for **every** feature from Phase 4 on. Reviewers should reject PRs that miss an item.

## New tenant-owned table

- [ ] `tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE`
- [ ] Indexes start with `tenant_id`; unique constraints are `(tenant_id, …)`
- [ ] Migration enables RLS and adds policies:

  ```sql
  ALTER TABLE leads ENABLE ROW LEVEL SECURITY;
  CREATE POLICY leads_select ON leads FOR SELECT USING (tenant_id = kvl_current_tenant_id());
  CREATE POLICY leads_insert ON leads FOR INSERT WITH CHECK (tenant_id = kvl_current_tenant_id());
  CREATE POLICY leads_update ON leads FOR UPDATE USING (tenant_id = kvl_current_tenant_id())
    WITH CHECK (tenant_id = kvl_current_tenant_id());
  CREATE POLICY leads_delete ON leads FOR DELETE USING (tenant_id = kvl_current_tenant_id());
  ```

  Grants to `kvl_app` come from default privileges. Revoke `UPDATE`/`DELETE` on append-only tables.

- [ ] **No platform clause** on business-data tables.
- [ ] Foreign keys to other tenant tables: also store `tenant_id`, and consider a composite FK `(tenant_id, parent_id)` so rows can't point across tenants.

## New endpoint

- [ ] Route under `/api/v1/tenants/{tenant_id}/…` using `require_tenant_permission(...)` (`write=True` for mutations)
- [ ] New permission keys added to `TENANT_PERMISSIONS`/`TENANT_ROLES` **and** a migration (the drift test enforces this)
- [ ] Every lookup by ID filters `tenant_id == ctx.tenant_id`; a foreign ID returns 404
- [ ] Pagination and exports are tenant-filtered (cursor values don't cross tenants)
- [ ] Audit sensitive actions with `record_tenant_event` (minimal, masked details)

## Tests (mandatory)

- [ ] Tenant A user: list, read by ID, update and delete Tenant B's resource → 404
- [ ] Raw-SQL RLS test for the new table as `kvl_app`, with and without context (pattern in `tests/test_tenant_isolation.py`)
- [ ] Role matrix: who may read and write
- [ ] Cache keys, object keys, job payloads and channels use `app/core/tenant_resources.py`

## Frontend

- [ ] Fetch with the active tenant ID from `useAuth().tenant`; no module-level caches keyed without the tenant
- [ ] Permission-aware UI uses `canTenant()`, and the API enforces it regardless
