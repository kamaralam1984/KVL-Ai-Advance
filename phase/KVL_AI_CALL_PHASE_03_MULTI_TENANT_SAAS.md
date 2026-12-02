# KVL AI CALL — Phase 03: Multi-Tenant SaaS System
## Detailed Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 03 of 20  
**Phase Name:** Multi-Tenant SaaS System  
**Dependency:** Phase 01 (Project Foundation) and Phase 02 (Authentication & Security) must be completed, tested and approved.  
**Objective:** Establish a secure business/workspace architecture that allows multiple independent businesses or organizations to use KVL AI CALL within the same SaaS platform, with tenant isolation, workspace lifecycle, tenant-aware authorization, onboarding, membership and administration foundations.

> **Phase completion rule:** Phase 3 is complete only after tenant creation, tenant context, membership, tenant-aware authorization, isolation tests, migration validation and documented sign-off have been implemented and verified. A workspace UI without server-side isolation is not sufficient.

---

# 1. Phase 3 Goals

By the end of Phase 3:

- [ ] Tenant/business/workspace architecture is documented.
- [ ] Tenant (organization) creation and lifecycle work.
- [ ] Users can belong to one or more tenants as permitted by the product policy.
- [ ] Workspace switching is implemented for users with multiple workspaces.
- [ ] Membership roles and tenant-level permissions are enforced server-side.
- [ ] Tenant context is resolved and validated on every tenant-scoped request.
- [ ] Tenant data isolation is enforced and tested.
- [ ] Tenant onboarding and initial workspace setup are implemented.
- [ ] Tenant settings foundation is implemented.
- [ ] Tenant-aware API and database patterns are established for later modules.
- [ ] Tenant audit events are implemented for key actions.
- [ ] Tenant boundaries are enforced for files, cache, queues, logs and realtime infrastructure as applicable.
- [ ] Tests cover isolation and cross-tenant access attempts.
- [ ] Documentation and completion report are ready.

---

# 2. Product Concept & Tenant Terminology

KVL AI CALL is a multi-tenant SaaS product.

Use the following terms consistently:

- **Platform:** The overall KVL AI CALL service.
- **Tenant / Organization / Workspace:** A business account that uses the platform. A tenant may be a company, agency, coaching business, call center or other organization.
- **Tenant Owner:** The member with ownership-level administrative responsibility within the tenant.
- **Tenant Admin:** A member who administers workspace settings and permitted resources.
- **Member:** A user invited or assigned to a workspace.
- **Tenant Membership:** The relationship between a user and a tenant, including role/status.
- **Platform Admin:** A privileged platform-level operator. Platform admin privileges are distinct from tenant roles and must be tightly controlled.

Select one primary term in the code and database (recommended: `tenant`) and consistently use it. UI copy can use “Workspace” or “Business” if usability testing favors it.

---

# 3. Scope & Non-Scope

## In Scope

- Tenant architecture and data model.
- Tenant creation.
- Workspace/business setup.
- Tenant membership.
- Tenant role foundation.
- Workspace switching.
- Tenant context resolution.
- Tenant-aware backend/API.
- Tenant-aware authorization.
- Tenant isolation controls.
- Tenant settings foundation.
- Tenant audit events.
- Tenant onboarding.
- Isolation and access-control testing.
- Documentation.

## Not In Scope Yet

- Full CRM module (Phase 5).
- Telephony provider and phone-number provisioning (Phase 6).
- Full manual dialer (Phase 7).
- AI voice engine (Phase 8).
- AI Brain knowledge ingestion (Phase 9).
- AI agent profiles (Phase 10).
- Voice Studio (Phase 11).
- Campaign operations (Phase 13).
- Full human call center (Phase 15).
- Analytics engine (Phase 18).
- Subscription plans and billing (Phase 19).
- Full enterprise production compliance program (Phase 20).

Later modules must use the tenant-aware foundations created here; they should not invent their own tenant isolation rules.

---

# 4. Architecture Decisions (ADRs)

Create and review ADRs in `docs/architecture/decisions/`.

## ADR-301 — Tenant Isolation Model

Select and document the isolation approach.

Recommended baseline for initial SaaS development:
- Shared PostgreSQL database.
- Shared schema.
- Tenant-owned tables contain a `tenant_id` field.
- Tenant context is validated by server-side membership.
- Database constraints and indexes support tenant-scoped access.
- PostgreSQL Row-Level Security (RLS) may be used as defense-in-depth where the connection/session model supports it correctly.

Document:
- Why this model is selected.
- Isolation risks and mitigations.
- Tenant-aware query patterns.
- RLS decision and implementation plan.
- Migration and backup implications.
- Future upgrade options (schema-per-tenant or database-per-tenant) and conditions for reconsidering them.

**Important:** Application query filtering alone must not be treated as sufficient without a deliberate security design and isolation testing.

## ADR-302 — Tenant Context Resolution

Document how tenant context is resolved:

- Explicit workspace selection.
- Tenant ID in a validated request context or route, as appropriate.
- Server-side membership verification.
- Tenant context middleware/dependency.
- Tenant context propagation into services and repositories.
- Context reset/cleanup for request lifecycle.
- Protection against tenant ID tampering.
- Handling of users with no workspace or multiple workspaces.

Do not trust a tenant identifier supplied by a client until membership and access are validated.

## ADR-303 — Tenant Membership & Roles

Document:
- Membership lifecycle.
- Invitation process (if implemented).
- Role assignment.
- Membership suspension/removal.
- Ownership transfer.
- Role permissions.
- Separation of tenant roles from platform roles.
- Audit requirements.

## ADR-304 — Tenant Slugs & URLs

Document:
- Workspace slug rules.
- Slug uniqueness.
- Reserved slugs.
- Rename behavior.
- URL/route strategy.
- Whether subdomains are planned or implemented.
- Domain verification if custom domains are later added.

Do not implement custom domains or tenant-specific subdomains prematurely unless approved.

## ADR-305 — Tenant Resource Ownership

Document how tenant ownership is enforced for:
- Database records.
- Uploaded files.
- Cache keys.
- Background jobs.
- Realtime channels.
- Audit logs.
- Notifications.
- Search/index records.

Every later feature must follow these ownership rules.

---

# 5. Tenant Data Model

Use migrations for all schema changes. Adapt the following proposed entities to the authentication provider and Phase 2 schema without duplicating provider-owned identity data.

## 5.1 `tenants`

Represents a business/workspace.

Suggested fields:

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `name` | VARCHAR | Workspace/business name |
| `slug` | VARCHAR | URL-safe unique identifier |
| `status` | VARCHAR/ENUM | Active, suspended, pending, etc. |
| `created_by_user_id` | UUID | Creator identity |
| `settings` | JSONB | Approved non-sensitive workspace settings |
| `created_at` | TIMESTAMPTZ | Creation time |
| `updated_at` | TIMESTAMPTZ | Update time |
| `deleted_at` | TIMESTAMPTZ, nullable | Soft-delete marker if policy uses it |

Requirements:
- Validate name.
- Validate slug.
- Enforce slug uniqueness.
- Validate tenant status transitions.
- Do not store secrets in `settings`.
- Document retention and deletion behavior.

## 5.2 `tenant_memberships`

Connects authenticated users to tenants.

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID | Tenant reference |
| `user_id` | UUID | User/identity reference |
| `role_id` or `role_key` | UUID/VARCHAR | Membership role |
| `status` | VARCHAR/ENUM | Invited, active, suspended, removed |
| `joined_at` | TIMESTAMPTZ, nullable | Membership acceptance |
| `created_at` | TIMESTAMPTZ | Creation time |
| `updated_at` | TIMESTAMPTZ | Update time |

Requirements:
- Unique membership constraint for tenant/user according to lifecycle policy.
- Validate role changes.
- Validate membership status transitions.
- Never grant membership solely because a user supplies a tenant ID.
- Audit membership changes.

## 5.3 `tenant_roles`

Tenant role definitions, if application-managed.

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID or nullable | Tenant-specific role scope, depending on design |
| `key` | VARCHAR | Role key |
| `name` | VARCHAR | Display name |
| `description` | TEXT | Role description |
| `is_system_role` | BOOLEAN | System role marker |
| `created_at` | TIMESTAMPTZ | Creation time |

If global roles from Phase 2 are already implemented, reuse or extend them appropriately. Avoid conflicting role systems.

## 5.4 `tenant_role_permissions`

| Field | Type | Purpose |
|---|---|---|
| `role_id` | UUID | Role reference |
| `permission_key` or `permission_id` | VARCHAR/UUID | Permission reference |

## 5.5 `tenant_audit_events`

Tenant-scoped audit events.

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID | Tenant reference |
| `actor_user_id` | UUID, nullable | Actor |
| `event_type` | VARCHAR | Event name |
| `resource_type` | VARCHAR, nullable | Resource category |
| `resource_id` | UUID, nullable | Resource identifier |
| `metadata` | JSONB | Minimal safe context |
| `created_at` | TIMESTAMPTZ | Event timestamp |

Requirements:
- Do not record secrets or unnecessary personal data.
- Restrict audit-log access.
- Define retention.
- Consider append-only behavior and tamper resistance as part of the future security roadmap.

## 5.6 Optional `tenant_invitations`

Only if invitation flows are included in Phase 3.

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `tenant_id` | UUID | Workspace |
| `email` | VARCHAR | Invite target |
| `role_id` or `role_key` | UUID/VARCHAR | Requested role |
| `token_hash` | VARCHAR | Securely stored invitation token hash |
| `status` | VARCHAR | Pending, accepted, expired, revoked |
| `expires_at` | TIMESTAMPTZ | Expiry |
| `invited_by_user_id` | UUID | Inviter |
| `created_at` | TIMESTAMPTZ | Creation time |

Invitation requirements:
- Secure token generation.
- Store token hash where application-managed.
- Expiration.
- Revocation.
- Rate limits.
- Email delivery.
- Membership validation on acceptance.
- Generic/safe error handling.

---

# 6. Tenant Roles & Permissions

Initial tenant roles (recommended):

## Owner
- Workspace ownership.
- Workspace settings and administration.
- Membership administration.
- Role assignment within policy.
- Ownership transfer, if supported.
- Access to workspace-wide resources.

## Admin
- Manage permitted workspace settings.
- Manage members, subject to owner-only restrictions.
- Manage workspace resources within permissions.

## Manager
- Manage assigned operational resources.
- View permitted reports.
- Manage assigned leads/campaign resources when those modules exist.

## Agent
- Access assigned resources.
- Use allowed calling features when implemented.
- View permitted customer/call records.

## Viewer
- Read-only access to permitted resources.

Roles are only a starting point. Permissions must be enforced server-side and must be granular enough to avoid relying on a role name alone.

## Permission naming convention

Examples:

- `tenant.read`
- `tenant.settings.read`
- `tenant.settings.manage`
- `tenant.members.read`
- `tenant.members.invite`
- `tenant.members.manage`
- `tenant.roles.read`
- `tenant.roles.manage`
- `tenant.audit.read`
- `tenant.delete`
- `tenant.transfer_ownership`

Exact permission keys and owner/admin limitations must be documented.

## Authorization rules

- Deny by default.
- Validate the user's membership in the active tenant.
- Validate tenant status.
- Validate resource ownership.
- Validate role/permission.
- Check authorization on every protected backend action.
- Never rely only on UI visibility.
- Prevent self-escalation.
- Prevent last-owner removal or downgrade without a safe transfer path.
- Audit sensitive actions.

---

# 7. Tenant Creation & Onboarding

## 7.1 Workspace Creation Flow

After login, the user may:

1. Create a new workspace/business.
2. Enter workspace name.
3. Choose or receive a validated slug.
4. Review workspace details.
5. Submit creation.
6. Backend creates tenant and membership transactionally.
7. Creator becomes owner.
8. Workspace is selected as active.
9. User is redirected to the Control Center.

Requirements:
- Validate all input server-side.
- Ensure tenant and owner membership are created in a transaction.
- If any step fails, avoid orphaned tenant records.
- Idempotency where appropriate.
- Safe error handling.
- Audit event for tenant creation.

## 7.2 Onboarding UI

Design a professional onboarding wizard:

### Step 1 — Business/Workspace Name
- Name.
- Optional business type/category (if useful).
- Validation.

### Step 2 — Workspace Slug
- Auto-suggest.
- Editable if available.
- Validation.
- Reserved-slug check.

### Step 3 — Review
- Workspace name.
- Slug.
- Confirmation.

### Step 4 — Create
- Loading state.
- Success state.
- Failure state.

Do not add unnecessary questions that block workspace creation. Additional profile data can be completed later.

## 7.3 No Workspace State

For users without membership:
- Show a clear empty state.
- Offer workspace creation or invitation acceptance.
- Avoid exposing tenant details.
- Provide a secure recovery path if membership is unexpectedly missing.

---

# 8. Workspace Switcher

Implement a tenant/workspace switcher in the authenticated application shell.

## Requirements

- List only workspaces the current user is authorized to access.
- Display workspace name and role.
- Display active workspace.
- Switch workspace.
- Update tenant context safely.
- Refresh tenant-scoped data after switch.
- Avoid stale cross-tenant data.
- Avoid retaining previous tenant data in UI caches.
- Handle membership revocation.
- Handle suspended/deleted tenant.
- Provide a safe empty state if the user has only one workspace.

Switching workspace must not simply change a client-side tenant ID. Server-side membership and authorization must be validated on each request.

---

# 9. Tenant Context & Request Handling

## 9.1 Request Context

Implement a reusable tenant-context resolver.

For every tenant-scoped request:
1. Identify the authenticated user.
2. Identify requested tenant/workspace context.
3. Validate membership.
4. Validate tenant status.
5. Establish trusted tenant context.
6. Apply permission checks.
7. Execute tenant-scoped operation.
8. Reset context after request completion.

## 9.2 Tenant Context Propagation

Tenant context must be propagated consistently through:
- API routes.
- Service layer.
- Repository/database layer.
- Background jobs.
- WebSocket/realtime infrastructure, when introduced.
- File operations.
- Cache operations.
- Search/indexing operations.
- Notifications.

Do not allow background jobs to operate without a validated tenant context or an explicit, approved platform-level context.

## 9.3 Tenant-Aware Repository Patterns

Create reusable patterns or base abstractions for tenant-scoped data access.

Requirements:
- Explicit tenant context.
- No arbitrary client-supplied tenant IDs in unrestricted queries.
- Tenant ownership checks.
- Safe joins.
- Tenant-aware pagination.
- Tenant-aware export/query patterns.
- Tests that verify isolation.

Avoid overengineering a generic repository system if simple, clear patterns suffice.

---

# 10. Database Isolation & RLS

## 10.1 Shared Database Baseline

If the shared-schema model is selected:
- Every tenant-owned table in future phases must have a tenant ownership strategy.
- Tenant-scoped indexes must be considered.
- Foreign-key relationships should support tenant integrity where practical.
- Unique constraints must be scoped correctly where appropriate.
- Queries must use validated tenant context.

## 10.2 Row-Level Security (RLS)

Evaluate and document whether RLS will be implemented in Phase 3.

If RLS is used:
- Define policies for every protected table.
- Use a safe connection/session context mechanism.
- Avoid connection-pool context leakage.
- Reset tenant context when connections are reused.
- Ensure privileged roles cannot bypass policies unexpectedly.
- Test isolation under pooled connections.
- Test direct SQL access and application paths.
- Document administrative access and exceptions.

If RLS is deferred:
- Record why.
- Document compensating controls.
- Create a reviewed implementation plan.
- Do not claim database-level isolation if only application filtering is implemented.

---

# 11. Tenant-Aware Storage, Cache & Jobs

These are foundational rules for later modules.

## 11.1 File Storage

For future uploads:
- Tenant-scoped object paths or ownership metadata.
- Authorization before download.
- Signed URLs with appropriate expiration if used.
- Avoid predictable unrestricted file access.
- File deletion/retention policy.
- Malware/content scanning plan where appropriate.

Phase 3 may implement storage namespace abstractions rather than full upload features.

## 11.2 Cache

Define tenant-aware cache keys.

Requirements:
- Tenant ID included in tenant-scoped cache keys.
- User-specific cache data separated.
- Cache invalidation on workspace switch.
- Avoid cache leakage across tenants.
- Document TTL and invalidation strategy.

## 11.3 Background Jobs

Define job payload and context rules:
- Tenant ID.
- Actor or system identity, as appropriate.
- Resource ID.
- Idempotency where required.
- Permission/authorization context for user-initiated jobs.
- Safe failure handling.

Do not trust job payload tenant identifiers without validating resource ownership.

---

# 12. Tenant Settings Foundation

Create a basic workspace settings page and backend service.

Settings may include:
- Workspace name.
- Workspace slug.
- Basic profile fields, if approved.
- Time zone (default and validation).
- Locale/language preference.
- Workspace status, read-only where appropriate.

Requirements:
- Permission-protected updates.
- Validation.
- Audit events for sensitive changes.
- No secrets in settings.
- Slug-change policy.
- Clear save/error states.
- Avoid adding module-specific settings before their phases.

---

# 13. Platform Admin vs Tenant Admin

Clearly separate platform-level administration from workspace-level administration.

## Platform Admin
- Operates platform-level configuration and support.
- Access must be restricted.
- Actions must be auditable.
- Do not automatically grant platform privileges to tenant owners.
- Do not create invisible access paths.

## Tenant Owner/Admin
- Operates within their workspace.
- Cannot access other tenants without membership.
- Cannot grant platform roles.
- Cannot bypass platform-level security controls.

If a platform support access workflow is planned, define explicit authorization, logging, reason capture, duration and review requirements. Avoid unrestricted support access by default.

---

# 14. API Contracts

Exact routes should be finalized based on the API architecture. Suggested tenant endpoints:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/tenants` | GET | List user's workspaces |
| `/api/v1/tenants` | POST | Create workspace |
| `/api/v1/tenants/{tenant_id}` | GET | Workspace details |
| `/api/v1/tenants/{tenant_id}` | PATCH | Update permitted workspace settings |
| `/api/v1/tenants/{tenant_id}/members` | GET | List workspace members |
| `/api/v1/tenants/{tenant_id}/members` | POST | Invite/add member, if implemented |
| `/api/v1/tenants/{tenant_id}/members/{member_id}` | PATCH | Change permitted membership attributes |
| `/api/v1/tenants/{tenant_id}/members/{member_id}` | DELETE | Remove membership, if supported |
| `/api/v1/tenants/{tenant_id}/roles` | GET | List roles |
| `/api/v1/tenants/{tenant_id}/roles` | POST/PATCH | Role management, if implemented |
| `/api/v1/tenants/{tenant_id}/audit-events` | GET | Permission-gated audit history |
| `/api/v1/tenants/active` | POST | Switch active context, if server-side state is used |

The endpoint list is illustrative. Use consistent route conventions and do not create redundant endpoints if the chosen architecture uses a different safe pattern.

---

# 15. Frontend Structure

Suggested feature structure:

```text
apps/web/
├── app/
│   └── (protected)/
│       ├── control-center/
│       ├── workspace/
│       │   ├── create/
│       │   └── settings/
│       └── ...
├── features/
│   └── tenants/
│       ├── components/
│       │   ├── workspace-switcher/
│       │   ├── workspace-create-wizard/
│       │   ├── workspace-settings/
│       │   └── workspace-empty-state/
│       ├── hooks/
│       ├── services/
│       ├── schemas/
│       └── types/
├── lib/
│   ├── tenant-context/
│   └── api/
└── tests/
```

## Frontend requirements

- Responsive workspace switcher.
- Create-workspace wizard.
- Workspace settings.
- Membership list placeholder or implementation.
- Empty states.
- Loading states.
- Error states.
- Permission-aware UI.
- Tenant-scoped cache behavior.
- Accessible controls.
- No fake membership or tenant status.

---

# 16. Backend Structure

Suggested:

```text
apps/api/app/
├── api/
│   └── v1/
│       └── endpoints/
│           └── tenants.py
├── core/
│   ├── tenant_context.py
│   └── authorization.py
├── models/
│   ├── tenant.py
│   ├── membership.py
│   └── tenant_role.py
├── schemas/
│   └── tenant.py
├── repositories/
│   └── tenant_repository.py
├── services/
│   ├── tenant_service.py
│   ├── membership_service.py
│   └── tenant_audit_service.py
├── db/
│   └── migrations/
└── tests/
```

Adapt to the Phase 1 architecture rather than duplicating existing layers.

---

# 17. Testing Plan

## 17.1 Tenant Creation
- Valid tenant creation.
- Invalid name.
- Invalid slug.
- Duplicate slug.
- Reserved slug.
- Transaction failure.
- Creator receives owner membership.
- Audit event recorded.

## 17.2 Membership
- Membership list limited to authorized tenant.
- Member can access permitted workspace.
- Non-member denied.
- Suspended member denied.
- Removed member denied.
- Role changes validated.
- Owner restrictions tested.
- Last-owner protection tested.

## 17.3 Tenant Isolation

Create at least two test tenants (Tenant A and Tenant B) and users with different membership configurations.

Test:
- Tenant A user cannot list Tenant B records.
- Tenant A user cannot read Tenant B resources by ID.
- Tenant A user cannot update Tenant B resources.
- Tenant A user cannot delete Tenant B resources.
- Tenant ID tampering is denied.
- Tenant switch validates membership.
- Cross-tenant joins do not leak data.
- Cache isolation.
- Background-job isolation where implemented.
- Realtime isolation where implemented.

**Isolation testing is a mandatory gate.**

## 17.4 Workspace Switching
- User with one tenant.
- User with multiple tenants.
- Unauthorized switch denied.
- Suspended tenant handled.
- Membership revoked.
- Tenant-scoped frontend cache reset.
- Previous tenant data is not shown after switch.

## 17.5 Authorization
- Owner access.
- Admin access.
- Manager restrictions.
- Agent restrictions.
- Viewer read-only behavior.
- Permission denial.
- No self-escalation.
- Platform roles remain separate.

## 17.6 Settings
- Read settings.
- Update permitted fields.
- Invalid values.
- Unauthorized updates.
- Audit event.
- Slug change rules.

## 17.7 RLS (If Implemented)
- Policy tests.
- Connection pool context isolation.
- Direct query behavior.
- Context reset.
- Administrative access reviewed.

---

# 18. Implementation Subphases

## Subphase 3.1 — Tenant Architecture & Isolation Design
- [ ] Review Phase 1 and Phase 2.
- [ ] Define tenant terminology.
- [ ] Select isolation model.
- [ ] Document tenant context resolution.
- [ ] Document membership and role model.
- [ ] Define tenant-aware resource rules.
- [ ] Decide RLS approach.
- [ ] Review ADRs.

**Completion evidence:** Architecture and isolation decisions approved.

## Subphase 3.2 — Tenant Database & Migrations
- [ ] Create tenant schema.
- [ ] Create membership schema.
- [ ] Create roles/permissions schema if required.
- [ ] Create audit-event schema.
- [ ] Create constraints and indexes.
- [ ] Create migrations.
- [ ] Test migrations.

**Completion evidence:** Clean database migrations pass and schema review is completed.

## Subphase 3.3 — Tenant Service & Context
- [ ] Implement tenant service.
- [ ] Implement tenant context resolver.
- [ ] Validate membership.
- [ ] Validate tenant status.
- [ ] Propagate context.
- [ ] Add tests.

**Completion evidence:** Tenant context cannot be established without valid membership.

## Subphase 3.4 — Tenant Creation & Onboarding
- [ ] Implement creation service.
- [ ] Implement onboarding wizard.
- [ ] Create owner membership transactionally.
- [ ] Validate slug.
- [ ] Handle errors.
- [ ] Add audit event.
- [ ] Test.

**Completion evidence:** Onboarding end-to-end test passes.

## Subphase 3.5 — Workspace Switcher
- [ ] Implement tenant list.
- [ ] Implement switcher.
- [ ] Validate switch on backend.
- [ ] Refresh tenant context.
- [ ] Reset tenant cache.
- [ ] Handle revoked/suspended membership.
- [ ] Test.

**Completion evidence:** Workspace switch tests pass without cross-tenant leakage.

## Subphase 3.6 — Membership & Role Foundation
- [ ] Implement membership service.
- [ ] Implement membership lifecycle.
- [ ] Implement role checks.
- [ ] Implement permitted role changes.
- [ ] Implement owner safeguards.
- [ ] Implement invitations if included.
- [ ] Add audit events.
- [ ] Test.

**Completion evidence:** Membership and role tests pass.

## Subphase 3.7 — Tenant Settings
- [ ] Implement workspace settings API.
- [ ] Implement settings UI.
- [ ] Implement validation.
- [ ] Implement permission checks.
- [ ] Implement audit event.
- [ ] Test.

**Completion evidence:** Settings flows pass.

## Subphase 3.8 — Isolation Across Infrastructure
- [ ] Tenant-aware repository patterns.
- [ ] Cache key rules.
- [ ] File ownership namespace rules.
- [ ] Job context rules.
- [ ] Realtime isolation rules.
- [ ] Implement relevant foundations.
- [ ] Test implemented paths.

**Completion evidence:** Isolation tests pass for all Phase 3 paths; future paths documented.

## Subphase 3.9 — QA, Security Review & Sign-Off
- [ ] Run all tests.
- [ ] Run cross-tenant isolation suite.
- [ ] Review authorization.
- [ ] Review migrations.
- [ ] Review logs and audit events.
- [ ] Review frontend cache behavior.
- [ ] Fix critical/high defects.
- [ ] Update docs.
- [ ] Complete report.

**Completion evidence:** Phase 3 sign-off report.

---

# 19. Documentation Deliverables

- `docs/architecture/tenant-model.md`.
- `docs/architecture/tenant-isolation.md`.
- `docs/architecture/tenant-context.md`.
- `docs/architecture/decisions/ADR-301-tenant-isolation.md`.
- `docs/architecture/decisions/ADR-302-tenant-context.md`.
- `docs/architecture/decisions/ADR-303-membership-roles.md`.
- `docs/architecture/decisions/ADR-304-tenant-slugs-urls.md`.
- `docs/architecture/decisions/ADR-305-resource-ownership.md`.
- `docs/development/tenant-aware-development.md`.
- `docs/api/tenant-endpoints.md`.
- `docs/security/cross-tenant-test-plan.md`.
- Updated README and environment setup, where needed.

---

# 20. Phase 3 Acceptance Criteria

- [ ] Tenant architecture is documented and approved.
- [ ] Tenant creation works.
- [ ] Tenant creator receives valid owner membership.
- [ ] Tenant membership lifecycle works.
- [ ] Tenant roles/permissions are enforced.
- [ ] Tenant context is validated server-side.
- [ ] Tenant switching works.
- [ ] Tenant settings work with authorization.
- [ ] Tenant-scoped queries and repositories are implemented.
- [ ] Tenant data isolation is verified.
- [ ] Cross-tenant access attempts are denied.
- [ ] Tenant cache context is separated.
- [ ] Background job/realtime/file isolation foundations are documented and implemented as applicable.
- [ ] Audit events work for key tenant actions.
- [ ] Tenant status handling works.
- [ ] Database migrations work.
- [ ] Tests pass.
- [ ] Documentation is complete.
- [ ] No critical/high Phase 3 defects remain.

---

# 21. Developer Execution Rules

1. Read the Master Roadmap, Phase 1 report and Phase 2 report.
2. Work only within Phase 3 scope.
3. Do not treat client-supplied tenant IDs as trusted.
4. Do not rely on UI hiding for authorization.
5. Enforce tenant membership and permissions on the server.
6. Every tenant-owned resource must have an ownership/isolation strategy.
7. Never permit cross-tenant access in repositories, cache, jobs or realtime channels.
8. Use migrations for schema changes.
9. Do not create platform-admin shortcuts that bypass audit/security.
10. Do not fake tenant status, membership or isolation test results.
11. Record architectural deviations.
12. Report files changed, migrations, tests, isolation results and known issues.
13. Do not begin Phase 4 until Phase 3 is reviewed and approved.

---

# 22. Developer Completion Report Template

```markdown
# Phase 3 Completion Report

## Status
- [ ] Complete
- [ ] Incomplete

## Tenant architecture
- ...

## Isolation model
- ...

## Implemented features
- ...

## Files changed
- ...

## Migrations
- ...

## Tenant creation and onboarding
- ...

## Membership and roles
- ...

## Workspace switcher
- ...

## Tenant settings
- ...

## Isolation test results
| Test | Result | Notes |
|---|---|---|
| Tenant A vs Tenant B read | | |
| Cross-tenant update | | |
| Cross-tenant delete | | |
| Tenant switch validation | | |
| Cache isolation | | |
| Job isolation | | |
| RLS (if applicable) | | |

## Security review
- ...

## Issues remaining
- ...

## Deviations
- ...

## Evidence
- ...

## Sign-off recommendation
- [ ] Ready for Phase 4
- [ ] Not ready for Phase 4
```

---

## Phase 3 Definition of Done

Phase 3 is complete only when the multi-tenant architecture is implemented, tenant context and authorization are validated, isolation tests pass, and the completion report is approved.

**Next phase:** Phase 04 — Main Dashboard. Phase 4 must not begin until Phase 3 sign-off.
