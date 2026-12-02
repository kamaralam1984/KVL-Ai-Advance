# Tenant Model

**Terms.** Code and database say **tenant**; the UI says **workspace**. A tenant is one business (agency, call center, coaching business…) on the shared KVL AI CALL platform.

```text
users ──< tenant_memberships >── tenants ──< tenant_invitations
                 │                   └──< tenant_audit_events
                 └── tenant_roles ──< tenant_role_permissions >── permissions (scope='tenant')
users ──< user_roles >── roles ──< role_permissions >── permissions (scope='platform')
user_sessions.active_tenant_id ──> tenants
```

| Table                     | Purpose                                                                                                                                                                                 | Key constraints                                                |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| `tenants`                 | Workspace: `name`, `slug`, `status` (`active` / `suspended` / `archived`), `status_reason`, `settings` JSONB (timezone, locale, business_type only), `created_by_user_id`, `deleted_at` | unique slug; slug format `CHECK`; status `CHECK`; RLS          |
| `tenant_memberships`      | User ↔ tenant with `role_id`, `status` (`active` / `suspended` / `removed`), `joined_at`                                                                                                | unique `(tenant_id, user_id)`; RLS                             |
| `tenant_roles`            | System roles (tenant_id NULL); custom per-tenant roles reserved                                                                                                                         | unique `(tenant_id, key)` + partial unique on system keys; RLS |
| `tenant_role_permissions` | Role → permission key                                                                                                                                                                   | FK to `permissions.key`                                        |
| `tenant_invitations`      | Email, role, SHA-256 token hash, status (`pending` / `accepted` / `revoked`), expiry, inviter, acceptor                                                                                 | unique token hash; lower-case email; RLS                       |
| `tenant_audit_events`     | Actor, event type, resource, masked `metadata`, request ID                                                                                                                              | append-only for the app; RLS                                   |

**Status transitions.**

| Transition             | Who can do it                                         |
| ---------------------- | ----------------------------------------------------- |
| `active` → `suspended` | Platform `tenants.manage`, reason required            |
| `suspended` → `active` | Platform `tenants.manage`                             |
| `active` → `archived`  | Workspace owner (`tenant.delete`), typed confirmation |
| `archived` → anything  | Not possible in Phase 3                               |

**Settings.** Only `timezone` (IANA, legacy aliases accepted), `locale` (`en`, `en-IN`, `en-US`, `en-GB`, `hi-IN`) and `business_type` (fixed list), all validated. **No secrets are ever stored in `settings`.** Module settings are added only in their own phases.

**Retention.** See ADR-305: archive (soft) only; hard deletion awaits the Phase 20 retention policy.
