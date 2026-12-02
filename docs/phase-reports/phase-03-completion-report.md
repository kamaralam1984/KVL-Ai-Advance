# Phase 3 Completion Report: Multi-Tenant SaaS System

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_03_MULTI_TENANT_SAAS.md`
- **Builds on:** Phases 1–2. Their ADRs (001–006, 201–204) and the MFA deferral were still awaiting formal approval when this report was written.

## Status

- [x] **Complete, pending owner review.** Tenant creation, context, membership, tenant-aware authorization, isolation tests (API and database level), migration validation and documentation are done and verified locally.
- [ ] Signed off. **Needs:** ADR-301–305 approval, the outstanding Phase 1–2 approvals, and a first GitHub CI run (no git remote yet).

## Tenant architecture

- Terminology: **tenant** in code and database, **workspace** in the UI (ADR-301).
- Shared PostgreSQL database and schema; tenant-owned tables carry `tenant_id` (ADR-301).
- Context: explicit tenant UUID in API paths, validated against an active membership on every request; the active workspace is stored server-side on the session (ADR-302).
- Separate **platform** roles (operators) and **tenant** roles (per workspace). Phase 2's global roles were converted to platform roles (ADR-303).
- Slugs: validated, unique, reserved list, renameable; never used in routes (ADR-304).
- Ownership rules for DB records, files, cache, jobs, realtime, audit, notifications and search (ADR-305).

## Isolation model

**Defence in depth, two independent layers:**

1. **Application:** `resolve_tenant_context` gives a 404 to any non-member (identical to a non-existent workspace), services take a validated `TenantContext`, and every ID lookup is tenant-filtered.
2. **Database:** PostgreSQL **row-level security** on all five tenant tables.
   - The API runs as `kvl_app` (`NOSUPERUSER NOBYPASSRLS`), set per connection with `-c role=kvl_app`.
   - Tenant and user context are transaction-local settings, re-applied at every transaction start, so nothing leaks through the connection pool.
   - `/ready` fails if the runtime role could bypass RLS.
   - The audit tables are append-only for the app role.

Database-level isolation is **implemented and tested**, not just planned.

## Implemented features

| Area                           | What's there                                                                                                                                                                                                                                      |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Creation and onboarding        | 3-step wizard (Name + optional business type → Address with live suggestion and availability → Review with time zone and locale). Tenant, owner membership and audit event are written in **one transaction**. Rate limited (10 per user per day) |
| No-workspace state             | `/workspaces` empty state with create, plus guidance for invitations and missing membership. Workspace pages redirect there when there's no active workspace                                                                                      |
| Switcher                       | In the sidebar (desktop), top bar (tablet) and drawer (mobile). Lists only API-authorised workspaces with role and status. Server-side switch, then a full page load so no stale state survives. Sign-in restores the last valid workspace        |
| Membership                     | Active ⇄ suspended → removed. Role changes with rank rules, no self-changes, last-owner protection, ownership transfer, leave. Effects are immediate                                                                                              |
| Invitations                    | Hashed single-use tokens, 7-day expiry, re-invite supersedes, revoke, email via SMTP (Mailpit locally). Accept requires the invited address. Works for signed-out visitors (sign in, then return). Rate limited                                   |
| Settings                       | Name, slug, time zone (IANA incl. legacy aliases), locale, business type. Read-only UI without `tenant.settings.manage`. Audited. Archive (owner, typed confirmation; soft only)                                                                  |
| Roles UI                       | System roles with their permission keys. Custom roles are not offered                                                                                                                                                                             |
| Audit                          | `tenant_audit_events` for 14 event types, masked emails, cursor pagination, UI tab for owner and admin                                                                                                                                            |
| Platform admin                 | `GET /platform/tenants` (metadata only), suspend and reactivate with a mandatory reason, audited twice. Suspended workspaces show an honest "suspended" screen to members. No support or impersonation path                                       |
| Storage, cache, jobs, realtime | Naming and validation helpers (`tenant_cache_key`, `tenant_object_key` + `assert_object_key_owned`, `tenant_channel`, `TenantJobContext` + `enter_job_context`). The infrastructure itself arrives in later phases                                |

## Migrations

| Revision | Content                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            | Reversible                                                                                                                                                                                 |
| -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `0003`   | `permissions.scope`; platform catalog conversion (owner/admin → platform_owner/platform_admin, + platform_support, + `tenants.read/manage`; manager/agent/viewer and Phase 2 default-role grants removed); tenant permissions (11); `tenants`, `tenant_roles` (+5 system roles), `tenant_role_permissions`, `tenant_memberships`, `tenant_invitations`, `tenant_audit_events`; `user_sessions.active_tenant_id`; RLS helper functions; `kvl_tenant_slug_available()` (SECURITY DEFINER); role `kvl_app` + grants (audit tables append-only); RLS policies; `schema_tenancy` marker | Yes. Verified up → down → up via the CLI and in tests. The cluster-wide `kvl_app` role is intentionally kept on downgrade. Role assignments for the removed Phase 2 roles are not restored |

## Isolation test results

The full matrix is in `docs/security/cross-tenant-test-plan.md` (18 scenarios, all passing).

| Test                      | Result | Notes                                                                                                    |
| ------------------------- | ------ | -------------------------------------------------------------------------------------------------------- |
| Tenant A vs Tenant B read | ✅     | 5 read endpoints → 404, identical to a random UUID                                                       |
| Cross-tenant update       | ✅     | Settings, member, invite, archive, switch → 404; raw-SQL `UPDATE` affects 0 rows                         |
| Cross-tenant delete       | ✅     | Member delete → 404; raw-SQL `INSERT` into B raises an RLS violation; audit `DELETE` → permission denied |
| Tenant ID tampering       | ✅     | A's membership ID via B's routes → 404, A unchanged                                                      |
| Tenant switch validation  | ✅     | Non-member, suspended and removed members are refused; active workspace cleared                          |
| Cache isolation           | ✅     | Tenant-prefixed keys; injection rejected. No cache server exists yet                                     |
| Job isolation             | ✅     | Non-member actor or inactive/unknown tenant rejected before work. No queue exists yet                    |
| RLS                       | ✅     | Raw SQL as `kvl_app` with and without context; pooled-connection leak test; bypass detection in `/ready` |
| Realtime                  | n/a    | Channel naming only; realtime ships later                                                                |

## Security review

- Client-supplied tenant IDs are never trusted; there is no membership-by-ID path.
- Non-members can't tell whether a workspace exists (same 404).
- Platform and tenant privileges are fully separate and tested both ways.
- Every tenant write requires CSRF and an Origin check (inherited from Phase 2).
- Invitation tokens are hashed, single-use and kept out of logs and history (URL fragment, stripped after reading).
- The audit trail is append-only at the DB grant level.
- gitleaks: 0 findings. `pip-audit` and `pnpm audit`: no known vulnerabilities.
- Residual risks: the migration owner bypasses RLS by design (documented, detected); no hard-delete or retention policy yet; no custom roles.

## Tests run (local, 2026-11-30)

| Suite                                                  | Result                                                                                                                   |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| API `pytest` (unit + DB + RLS)                         | **132 passed** (78 earlier + 54 Phase 3)                                                                                 |
| API `ruff`, `ruff format --check`, `mypy app` (strict) | Clean                                                                                                                    |
| Alembic CLI up → down → up                             | `0003 (head)`                                                                                                            |
| Web `vitest`                                           | **69 passed** (7 files)                                                                                                  |
| Web ESLint, `tsc`, Prettier, `next build`              | Clean                                                                                                                    |
| Docker stack + smoke script                            | **10/10**; `/ready` → `database_isolation: ok`                                                                           |
| Playwright                                             | **22 passed, 6 skipped** (journeys run on desktop only by design), incl. the new two-user tenant journey through Mailpit |
| Secret scan, dependency audits                         | Clean                                                                                                                    |

## Issues remaining

1. **CI never run on GitHub** (no remote).
2. **Hard deletion and retention** are not implemented (archive only); they need an owner policy (Phase 20).
3. **Custom tenant roles** are not implemented (schema reserved).
4. **Subdomains and custom domains** are not implemented (ADR-304, needs approval).
5. **Support access workflow** does not exist; it needs its own ADR before it is built.
6. **Local E2E runs serially** (`workers: 1`) because this machine's RAM and swap are exhausted (see the Phase 2 report).

## Deviations

| Spec                                                                                  | What was done                                                                                  | Why                                                                                |
| ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `tenant_roles.id` used by a separate `tenant_role_permissions` (permission_key) table | Implemented as specified, with a FK to `permissions.key` and a `scope` column on `permissions` | One permission catalog, two scopes, no conflicting systems                         |
| Phase 2 global roles                                                                  | Converted to platform roles; new users get no role                                             | Spec §13: separate platform admin from tenant roles                                |
| `/members` POST (add member)                                                          | Invitations only                                                                               | Membership is never granted without the invitee's acceptance                       |
| `/roles` POST/PATCH                                                                   | Not implemented                                                                                | System roles only in Phase 3                                                       |
| Frontend `(protected)/workspace/create`                                               | `/workspaces/new` and `/workspaces` (`(app)` group); workspace pages under `(app)/(workspace)` | Matches the Phase 1–2 route conventions                                            |
| `repositories/` layer                                                                 | Services with explicit tenant filters + RLS                                                    | A generic repository layer adds little on top of RLS (spec: avoid overengineering) |
| "Settings" module (Phase 3 in roadmap)                                                | Now **available**, pointing to Workspace settings                                              | Delivered in this phase                                                            |

## Evidence

- ADRs: `docs/architecture/decisions/ADR-301…305`.
- Architecture: `docs/architecture/tenant-model.md`, `tenant-isolation.md`, `tenant-context.md`.
- Development: `docs/development/tenant-aware-development.md`.
- API: `docs/api/tenant-endpoints.md`.
- Security: `docs/security/cross-tenant-test-plan.md`, `permissions.md` (v2).
- Screenshots (local run): workspace switcher showing two workspaces with roles, Members tab after a removal (toast and audit), Invitations tab.

### Files changed

- **API, new:**
  - `app/core/{tenancy,tenant_resources}.py`
  - `app/services/{tenant_service,membership_service,invitation_service,tenant_audit}.py`
  - `app/schemas/tenant.py`
  - `app/api/v1/endpoints/tenants.py`
  - `migrations/versions/20261130_0003_multi_tenancy.py`
  - `tests/{test_tenant_isolation,test_tenants,test_tenant_roles,test_platform_tenants}.py`
- **API, modified:** `app/core/{permissions,config,auth,rate_limit}.py`, `app/db/{models,session}.py`, `app/api/v1/{router.py,endpoints/auth.py,endpoints/system.py}`, `app/services/{auth_service,email_templates,security_events}.py`, `app/schemas/auth.py`, `app/cli.py`, `pyproject.toml` (+`tzdata`), `.env.example`, and the Phase 1–2 tests (platform roles, owner inspection session, revision 0003)
- **Web, new:**
  - `app/(app)/(workspace)/layout.tsx`
  - `app/(app)/(workspace)/workspace/settings/page.tsx`
  - `app/(app)/workspaces/{page,new/page}.tsx`
  - `app/(public)/invitations/accept/page.tsx`
  - `components/shell/workspace-switcher.tsx`
  - `features/tenants/**`
  - `lib/utilities/hard-navigate.ts`
  - `tests/tenants.test.tsx`
  - `e2e/tenants.spec.ts`
- **Web, modified:**
  - `control-center` and `modules` moved into `(workspace)`
  - `components/shell/{sidebar,top-bar,user-menu}.tsx`
  - `features/auth/auth-provider.tsx`
  - `lib/{navigation,auth/routes}.ts`
  - `lib/api/{client,contracts}.ts`
  - `tests/{helpers.tsx,control-center.test.tsx}`
  - `e2e/{support,auth.setup,auth.spec,smoke.spec}.ts`
- **Docs and repo:** ADR-301–305, tenant docs above, ADR-201/204 amendments, `security/README.md`, `setup.md`, `testing.md`, `system-overview.md`, `README.md`, `.env.example`

## Sign-off recommendation

- [ ] Ready for Phase 4
- [x] **Not ready for Phase 4 until:** ADR-301–305 (and the outstanding Phase 1–2 items) are approved and CI passes once on GitHub. No critical or high Phase 3 defects are known.
