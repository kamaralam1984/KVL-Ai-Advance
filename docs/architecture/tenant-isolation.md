# Tenant Isolation

Rationale: ADR-301. This page covers **how** isolation works and how to verify it.

## Layers

1. **Route/context layer:** `resolve_tenant_context` (ADR-302). A non-member gets 404 for every tenant route.
2. **Service/query layer:** services take a `TenantContext` and always add `WHERE tenant_id = ctx.tenant_id`. Lookups by ID include the tenant filter, so a foreign ID returns "not found".
3. **Database layer (RLS):** the API runs as `kvl_app` (no BYPASSRLS). Policies allow only rows of the tenant in `app.tenant_id`, or the caller's own memberships via `app.user_id`.

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Web (BFF proxy)
  participant A as API
  participant P as PostgreSQL (role kvl_app)
  B->>W: GET /api/v1/tenants/{id}/members (cookie)
  W->>A: forward (allow-listed headers)
  A->>P: BEGIN; set_config(app.user_id) ; SELECT membership(id, user)
  P-->>A: row only if it's the caller's own membership (RLS)
  A->>P: set_config(app.tenant_id = id) ; SELECT members WHERE tenant_id = id
  P-->>A: rows of tenant id only (RLS + WHERE)
  A-->>B: 200, or 404 if not a member
```

## Session settings and the pool

| Setting                 | Set by                                                                              | Meaning                                                                    |
| ----------------------- | ----------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `app.user_id`           | `get_optional_principal` after session validation                                   | "my memberships" visibility                                                |
| `app.tenant_id`         | `resolve_tenant_context`, tenant creation, invitation acceptance (after validation) | the one tenant this request may touch                                      |
| `app.invite_token_hash` | invitation preview/accept                                                           | the single invitation row (and its tenant name) matching a presented token |
| `app.platform_access`   | platform tenant listing only, after `tenants.read`                                  | tenant metadata and member counts                                          |

All are `set_config(..., is_local => true)`: they exist only inside the current transaction. `app/db/session.py` re-applies the Session's context at **every** transaction start. Verified by `test_rls_context_does_not_leak_through_the_connection_pool`.

## What is **not** isolated by RLS

- `users`, `user_sessions`, `auth_tokens`, `security_events`, platform roles: identity and platform data, never tenant-owned. They are protected by authentication and platform permissions.
- The **database owner** (migrations) bypasses RLS by design. Never run the API with it (`/ready` detects this).

## Verification

`docs/security/cross-tenant-test-plan.md` lists every isolation test and its result.
