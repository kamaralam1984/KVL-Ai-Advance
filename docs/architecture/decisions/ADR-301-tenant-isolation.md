# ADR-301 — Tenant Isolation Model: Shared Schema + PostgreSQL Row-Level Security

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 03

## Context

Many independent businesses share one KVL AI CALL deployment. A leak between workspaces (leads, call recordings, transcripts) would be the most serious failure the product can have. The spec forbids treating application filtering alone as sufficient.

| Option                                | Isolation                       | Cost / complexity                                   | Verdict       |
| ------------------------------------- | ------------------------------- | --------------------------------------------------- | ------------- |
| Database per tenant                   | Strongest                       | Provisioning, migrations × N, connection pools × N  | Too heavy now |
| Schema per tenant                     | Strong                          | Migrations × N, search_path handling, catalog bloat | Too heavy now |
| **Shared schema + `tenant_id` + RLS** | Strong, enforced by the DB      | One schema, one migration path                      | **Chosen**    |
| Shared schema, app filtering only     | Weak (one missed `WHERE` leaks) | Lowest                                              | Rejected      |

## Decision

1. **Shared PostgreSQL database and schema.** Every tenant-owned table has a non-null `tenant_id` FK to `tenants` (`ON DELETE CASCADE`) with tenant-leading indexes.
2. **Two independent layers of isolation:**
   - **Application:** every tenant route resolves a `TenantContext` from a validated active membership (ADR-302). Queries also filter by `tenant_id` explicitly.
   - **Database:** row-level security is enabled on every tenant-owned table. Policies compare `tenant_id` with transaction-local settings (`app.tenant_id`, `app.user_id`) that only the API sets, and only after validating membership.
3. **The API cannot bypass RLS.** At connection start it switches to `kvl_app` (`NOLOGIN NOSUPERUSER NOBYPASSRLS`) through libpq `options=-c role=kvl_app` (`DATABASE_RUNTIME_ROLE`). `/api/v1/ready` reports `database_isolation: unavailable`, and the API is not ready, if the runtime role could bypass RLS.
4. **Context cannot leak through the pool.** Settings are applied with `set_config(..., true)`, which is transaction-local and re-applied at the start of every transaction of a request's Session (SQLAlchemy `after_begin`). They vanish at commit or rollback, and every request gets a new Session.
5. **Append-only audit:** `kvl_app` has no `UPDATE`/`DELETE` on `tenant_audit_events` or `security_events`.

### Policies (migration 0003)

| Table                 | SELECT                                                                                                                           | INSERT / UPDATE                                        |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| `tenants`             | own context tenant · tenants I'm a member of · tenant of an invitation whose token hash is in context · explicit platform access | insert only as creator; update only the context tenant |
| `tenant_memberships`  | context tenant · my own rows · platform access                                                                                   | context tenant only                                    |
| `tenant_invitations`  | context tenant · row whose token hash is in context                                                                              | context tenant only                                    |
| `tenant_audit_events` | context tenant                                                                                                                   | insert only for the context tenant; no update/delete   |
| `tenant_roles`        | system roles (`tenant_id IS NULL`) · context tenant's custom roles (reserved)                                                    | none (seeded by migration)                             |

`kvl_tenant_slug_available(text)` is a `SECURITY DEFINER` function that returns only a boolean, so slug checks don't need cross-tenant reads.

### Administrative access and exceptions

- **Migrations** run as the database owner, which bypasses RLS. This role must never be used by the running API.
- **Platform operators** (`tenants.read` / `tenants.manage`) get an explicit, permission-gated `app.platform_access` flag. It shows tenant **metadata and member counts only**. Future module tables will **not** include the platform clause, so operators cannot read business data. Status changes are scoped to one tenant and audited in both the tenant audit log and the security log.
- No support "impersonation" path exists (see ADR-303).

## Consequences and risks

| Risk                                      | Mitigation                                                                                                                           |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| A new table forgets RLS                   | `docs/development/tenant-aware-development.md` checklist; migration template; isolation test pattern required for every tenant table |
| Operator connects with a superuser        | `/ready` check fails; documented in deployment notes                                                                                 |
| `SET ROLE`/`RESET ROLE` via SQL injection | All SQL is parameterised (SQLAlchemy); RLS is defence in depth, not the only layer                                                   |
| Performance of policy subqueries          | Policies use indexed columns (`tenant_id`, `user_id`, unique `token_hash`)                                                           |

**Backups** are per database, so restoring one tenant means extracting it from a full backup by `tenant_id`. Per-tenant export tooling is future work.

**Reconsider schema- or database-per-tenant** if a customer contract requires physical separation or data residency, if a single tenant dominates load, or if per-tenant restore becomes a frequent requirement.
