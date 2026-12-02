# ADR-302 — Tenant Context Resolution

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 03

## Decision

**Explicit tenant ID in the API path, validated on every request; active workspace stored server-side on the session.**

- Tenant-scoped API routes are `/api/v1/tenants/{tenant_id}/…`. The ID is **untrusted input**.
- `resolve_tenant_context(principal, tenant_id)` (`app/core/tenancy.py`):
  1. requires an authenticated principal (session cookie, ADR-202);
  2. loads the membership for _(tenant_id, user)_ using only the user's identity in the RLS context;
  3. no row, membership not `active`, or tenant `archived` → **404 `tenant_not_found`**, identical to a non-existent ID, so outsiders can't probe;
  4. tenant `suspended` → **403 `tenant_suspended`** (shown only to members);
  5. loads permissions from the membership's tenant role;
  6. sets `app.tenant_id` for the rest of the request's transactions;
  7. returns an immutable `TenantContext(tenant, membership, role, permissions, principal)`.
- Endpoints declare `Depends(require_tenant_permission("tenant.x.y", write=...))`. Writes also require CSRF.
- **Propagation:** services receive the `TenantContext` object, not a raw ID. Repositories filter by `ctx.tenant_id` explicitly _and_ are restricted by RLS.
- **Cleanup:** the context lives on the request's SQLAlchemy Session (`session.info`). The Session is closed at the end of the request, and transaction-local DB settings die with each transaction.

### Active workspace

- `user_sessions.active_tenant_id` holds the workspace the UI is "in". Switching (`POST /tenants/active`) runs the full validation above before saving.
- `/auth/me` re-validates it on every call and clears it if the membership or tenant is no longer valid. A suspended tenant is reported with `permissions: []`.
- At sign-in, the last valid workspace from the user's previous sessions is restored; otherwise the first active one is used.
- The web app uses the active workspace for navigation only. **Every data request still names the tenant explicitly and is re-checked**, so a stale UI can never read another tenant.

### Users with zero or many workspaces

- **Zero:** redirected to `/workspaces`, an empty state offering to create a workspace or accept an emailed invitation. No tenant details are exposed.
- **Many:** the switcher lists only active memberships. Switching does a **full page load**, so no client state from the previous workspace survives.

## Rejected alternatives

- **Tenant from a header** (`X-Tenant-ID`): invisible in URLs and logs, and easy to forget in caches.
- **Subdomain per tenant:** see ADR-304. Deferred.
- **Trusting the session's active tenant for API data:** it can go stale between tabs. An explicit ID plus re-validation is unambiguous.
