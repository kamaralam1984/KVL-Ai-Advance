# ADR-303 — Tenant Membership & Roles (and Separation from Platform Roles)

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 03

## Two separate role systems

|        | Platform roles                                                      | Tenant (workspace) roles                                        |
| ------ | ------------------------------------------------------------------- | --------------------------------------------------------------- |
| Tables | `roles`, `user_roles`, `role_permissions` (Phase 2, re-scoped)      | `tenant_roles`, `tenant_role_permissions`, `tenant_memberships` |
| Roles  | `platform_owner`, `platform_admin`, `platform_support`              | `owner`, `admin`, `manager`, `agent`, `viewer`                  |
| Who    | KVL operators only. Granted via operator CLI or by a platform owner | Anyone, per workspace, via membership                           |
| Grants | Platform security tools and workspace **status**                    | Workspace data and settings, only inside that workspace         |

A platform role **never** grants access to a workspace's data. A workspace owner **never** gets platform permissions. Migration 0003 converted Phase 2's global `owner`/`admin` roles into `platform_owner`/`platform_admin` and dropped `manager`/`agent`/`viewer`, which had been assigned by default at registration. **New users now get no role at all** until they create or join a workspace.

## Membership lifecycle

`(invited) → active ⇄ suspended → removed` (the invitation is a separate record, below).

- One row per _(tenant, user)_ (unique). Removal sets `status = removed`, keeping history. A new invitation reactivates the same row with the new role.
- A **suspended** member cannot accept a new invitation to bypass the suspension.
- Effects are immediate: every request re-resolves the membership.

## Rules (enforced in `membership_service`)

1. Users never change their own role or status. They use **Leave**, or ownership transfer.
2. Non-owners can only manage members ranked **strictly below** them and assign roles strictly below their own (rank: owner 50 > admin 40 > manager 30 > agent 20 > viewer 10).
3. Owners can manage anyone and can make other owners.
4. The **last active owner** cannot be demoted, suspended, removed, or leave. Ownership must be transferred first.
5. **Ownership transfer** (`tenant.transfer_ownership`, owners only): the target becomes owner and the actor becomes admin.
6. Invitations cannot grant `owner`. Use transfer.

## Invitations

- Single-use 256-bit token, SHA-256 stored, 7-day expiry (`INVITATION_TTL_HOURS`), link token in the URL fragment.
- Re-inviting an address revokes the earlier pending invitation. Revocation is available to inviters.
- Acceptance requires a signed-in, verified account **with the invited email address**.
- Rate limits: 100 invitations per workspace per day, 30 per inviter per hour, 30 previews/accepts per IP per 15 minutes.
- Invalid, expired, revoked and used tokens all return the same `invitation_invalid` error.

## Audit

Every membership, invitation, settings, ownership and status change writes a `tenant_audit_events` row with actor, resource and minimal details. Email addresses are masked (`a***@domain`). Readable with `tenant.audit.read` (owner, admin). Retained for the life of the workspace; a deletion and retention policy is due with Phase 20 compliance.

## Platform support access

**None by default.** A future support-access workflow must require explicit customer approval, a reason, a time limit and full audit, and needs its own ADR before being built.
