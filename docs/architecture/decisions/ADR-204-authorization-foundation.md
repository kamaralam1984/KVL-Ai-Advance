# ADR-204 — Authorization Foundation: Role-Based, Deny-by-Default

- **Status:** Proposed — awaiting project-owner review · **Amended by ADR-303** (Phase 3): these global roles became _platform_ roles; workspace roles are separate
- **Date:** 2026-11-29
- **Phase:** 02

## Context

Phase 2 must establish a reusable permission mechanism. Phase 3 adds tenants/workspaces, and later phases add module permissions (calls, campaigns, CRM…).

## Decision

### Model (application-owned tables, migration `0002`)

`users` → `user_roles` → `roles` → `role_permissions` → `permissions`

- **Permissions** are named `<resource>.<action>` (e.g. `security.events.read`).
- **Roles** are bundles of permissions; users can hold several roles; effective permissions are the union.
- The reviewed catalog lives in `apps/api/app/core/permissions.py`; migration 0002 seeds a frozen snapshot; a test fails if the database and code drift. Catalog changes ship as new migrations.

### Enforcement

- **Server-side only, deny by default:** endpoints declare `Depends(require_permission("x.y"))`; writes add `write=True` (CSRF required). Absent a matching permission → 403.
- UI hiding (e.g. the "Security events" menu link) is convenience only; the page and API check independently.
- `authorization.has_permission(granted, permission, scope=None)` reserves a `scope` argument for Phase 3 workspace/resource checks, so call sites will not change.

### Escalation guards (role assignment)

1. Actors cannot change their **own** roles.
2. Actors can only grant/remove roles whose permissions are a **subset of their own**.
3. The **owner** role can only be granted/removed by an owner.
4. The **last owner** cannot be removed.
5. Every change writes a `role_assigned` / `role_removed` security event with actor, target and role.

### Initial catalog

See `docs/security/permissions.md`. Roles: `owner`, `admin`, `manager`, `agent`, `viewer`. These are **initial concepts only**; `agent` and `viewer` are identical until calling features exist.

### Phase 3 migration path

`user_roles` gains a nullable `workspace_id` (NULL = platform-level). `has_permission` resolves permissions for the active workspace. Existing global assignments migrate to the first workspace.

## Consequences

- No team-management UI in Phase 2. Role management is the API (`/api/v1/authz/...`) plus the operator CLI.
- Permission checks cost one indexed join per request (cached on the request principal).
