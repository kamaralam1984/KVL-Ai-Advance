# Phase 2 Completion Report: Authentication & Security

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_02_AUTHENTICATION_SECURITY.md`
- **Builds on:** Phase 1 (Project Foundation). That phase's ADRs were also still awaiting formal approval when this report was written.

## Status

- [x] **Complete, pending owner review.** All Phase 2 flows are implemented and verified locally: automated tests, a full end-to-end journey with real email delivery, and security checks.
- [ ] Signed off. **Needs:** ADR-201–204 approval, an explicit **approval of the MFA deferral** (spec §11, §15), a choice of production email provider, and the first GitHub CI run (no git remote exists yet).

## Authentication architecture

| Decision      | Choice                                                                                                                                | ADR         |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------- | ----------- |
| Identity      | Application-managed in FastAPI. The API is the only security boundary                                                                 | ADR-201     |
| Passwords     | Argon2id; min 12 / max 128 characters, blocklist, no name/email, no composition rules                                                 | ADR-201     |
| Verification  | Required before first sign-in; 24 h single-use link                                                                                   | ADR-201/203 |
| Sessions      | Opaque 256-bit token in an HttpOnly, SameSite=Lax cookie (`__Host-` + Secure in production); SHA-256 at rest; 12 h idle, 7 d absolute | ADR-202     |
| Browser ↔ API | Same-origin BFF proxy in Next.js (`/api/v1/*`); no API URL or tokens exposed to JS                                                    | ADR-202     |
| CSRF          | SameSite + Origin allow-list + session-bound `X-CSRF-Token`                                                                           | ADR-202     |
| Email         | Provider-agnostic SMTP; Mailpit locally; tokens in the URL fragment                                                                   | ADR-203     |
| Authorization | RBAC (users → roles → permissions), deny by default, escalation guards, `scope` reserved for Phase 3                                  | ADR-204     |
| MFA           | **Deferred.** TOTP plus recovery-code design documented; UI shows "Not available"                                                     | ADR-201     |

## Implemented features

**Backend (`apps/api`)**

- Registration with a generic response (no enumeration). Existing addresses get an "account exists" email instead.
- Email verification and resend; single-use, superseding, expiring tokens.
- Login with an Argon2 dummy-hash timing equaliser, per-IP and per-account throttling, session-fixation defence, transparent rehash, and new-device sign-in alerts.
- Logout (idempotent, CSRF-protected), the current user (`/auth/me`), session list, revoke one, revoke others, admin revoke-all.
- Password reset (request and complete; all sessions revoked; notification email) and password change (current password required; other sessions revoked; current session rotated).
- RBAC tables and seeded catalog, a `require_permission` dependency, role assign/remove API with escalation guards, and an operator CLI to bootstrap the first owner.
- Security events (DB table and structured log), a security-event API with pagination and filters, and the user's own activity.
- Central rate limiter backed by Postgres (temporary throttles only).
- API security-headers middleware; CORS allows the CSRF header; production config guards (Secure cookies, https URLs, SMTP TLS, rate limiting on).

**Frontend (`apps/web`)**

- Pages: `/login`, `/register`, `/verify-email`, `/forgot-password`, `/reset-password`, `/account/security`, `/security/events`.
- `proxy.ts`: per-request CSP nonce (`strict-dynamic`), fast anonymous redirect with a safe `next` path, and optional HSTS.
- The server-side session check in the protected layout is authoritative. If the API is down, an honest "Can't verify your session" page is shown.
- `AuthProvider`: current user, permission helper (UI only), sign-out, re-validation when the tab becomes visible, and redirect on 401.
- User menu (name, role, Account security, Security events if permitted, Sign out) on desktop and in the mobile drawer.
- Accessible forms: labels, error text linked to fields, live password guidance, show/hide password, loading and disabled states, privacy-safe messages, rate-limit wording.

**Infrastructure**

- Mailpit service in compose; auth environment for the API; `TRUSTED_PROXIES=web`.
- Smoke script extended to 10 checks.
- CI: gitleaks secret-scan job; E2E runs the auth journey through Mailpit.

## Database migrations

| Revision | Content                                                                                                                                                                                                        | Reversible                                                  |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| `0002`   | `users`, `user_sessions`, `auth_tokens`, `roles`, `permissions`, `role_permissions`, `user_roles`, `security_events`, `rate_limit_buckets`; seeds 8 permissions and 5 roles; `app_metadata.schema_auth` marker | Yes (`downgrade` drops everything; verified up → down → up) |

## Authentication flows tested

| Flow            | Result     | Notes                                                                                                                             |
| --------------- | ---------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Registration    | ✅ Pass    | Valid, invalid input, policy, duplicate (indistinguishable), unverified duplicate, closed registration, IP rate limit             |
| Verification    | ✅ Pass    | Valid, reused, superseded, expired, bogus, resend (generic + throttled); E2E via real email                                       |
| Login           | ✅ Pass    | Valid, wrong password vs. unknown account (same message), unverified, disabled, account and IP throttling, cookie flags, fixation |
| Logout          | ✅ Pass    | CSRF required, revocation, cookies cleared, idempotent; E2E confirms protected pages and `/me` are closed afterwards              |
| Password reset  | ✅ Pass    | Generic request, valid, weak (token survives), reused, expired, superseded, all sessions revoked, notification; E2E end to end    |
| Password change | ✅ Pass    | CSRF, wrong current password, same password, rotation, other sessions revoked, notification                                       |
| Session revoke  | ✅ Pass    | List, revoke one, revoke others, cross-user probe returns 404, idle and absolute expiry, admin revoke-all                         |
| Authorization   | ✅ Pass    | Unauthenticated 401, unauthorised 403, owner/admin/manager matrix, self-change, escalation, last owner, CLI, catalog drift        |
| MFA             | ⏸ Deferred | Documented in ADR-201; UI and API report it as unavailable. **Needs owner approval.**                                             |

## Security checks

| Check                | Result | Notes                                                                                                                                                           |
| -------------------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Rate limiting        | ✅     | 9 rules, all exercised by tests; 429 + `Retry-After`                                                                                                            |
| CORS                 | ✅     | Allow-list only; evil origin gets no ACAO; wildcard/http rejected in production config                                                                          |
| CSRF                 | ✅     | Missing or forged token → 403; cross-site Origin / `Sec-Fetch-Site` → 403 (also covers login CSRF)                                                              |
| Security headers     | ✅     | API: CSP `default-src 'none'`, nosniff, DENY, no-referrer, no-store. Web: nonce CSP, frame-ancestors none, Referrer-Policy, Permissions-Policy, HSTS when HTTPS |
| Secret scan          | ✅     | gitleaks v8.28.0: **0 findings** in tracked files. The 15 raw hits were all inside git-ignored `.next/` build output                                            |
| Sensitive logging    | ✅     | Test drives every flow and asserts no password, token, cookie, reset/verify link or email address appears in any log record                                     |
| Dependency audit     | ✅     | `pip-audit`: no known vulnerabilities. `pnpm audit --prod`: no known vulnerabilities                                                                            |
| Open redirect        | ✅     | `next` accepts only same-site relative paths                                                                                                                    |
| Client-side exposure | ✅     | No `NEXT_PUBLIC_*` variables; session cookie not readable via `document.cookie` (E2E-verified)                                                                  |

## Tests run (local, 2026-11-30)

| Suite                                                        | Result                                                                                                     |
| ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| API `pytest` (unit + DB + migrations)                        | **78 passed** (25 from Phase 1, 53 new)                                                                    |
| API `ruff check`, `ruff format --check`, `mypy app` (strict) | Clean                                                                                                      |
| Alembic CLI up → down → up on the test DB                    | `0002 (head)`                                                                                              |
| Web `vitest`                                                 | **58 passed** (6 files)                                                                                    |
| Web ESLint, `tsc --noEmit`, Prettier, `next build`           | Clean; all routes dynamic (required for nonces)                                                            |
| Docker compose stack + `infra/scripts/smoke.sh`              | **10/10**                                                                                                  |
| Playwright                                                   | **21 passed, 4 skipped** (the auth journey runs on desktop only by design); passed on two consecutive runs |

## Issues remaining

1. **MFA not implemented.** The deferral needs explicit approval, or a follow-up subphase (estimate: TOTP + recovery codes + tests, about 1 subphase).
2. **Production email provider not chosen.** SPF/DKIM/DMARC still to set up (ADR-203).
3. **CI has never run on GitHub.** There is no remote. The workflow adds a gitleaks job and the Mailpit-backed E2E.
4. **Local E2E is run serially** (`workers: 1`). On this development machine, RAM and swap were fully used by other applications (`free`: 0 swap left; memory pressure "full" around 17%), and parallel browsers stalled. With one worker the suite is stable (about 45–60 s). CI keeps Playwright's default parallelism.
5. **Per-IP limits behind proxies:** production needs a load balancer that overwrites `X-Forwarded-For`, with `TRUSTED_PROXIES` set (see `docs/security/README.md`).
6. No CAPTCHA, no email retry queue, fixed-window limiter (documented limitations).

## Deviations

| Spec                                  | What was done                                                               | Why                                                                                                               |
| ------------------------------------- | --------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `/auth/sessions/revoke` (POST/DELETE) | `DELETE /auth/sessions/{id}`                                                | Resource-oriented; same capability                                                                                |
| Frontend `(protected)/` route group   | Kept Phase 1's `(app)/` group; public pages in `(public)/`                  | Avoids churn; same effect                                                                                         |
| `repositories/` layer                 | Services use SQLAlchemy directly                                            | Small surface; a layer can be added when modules grow                                                             |
| Remember-me                           | Not offered                                                                 | 7-day sessions already; a longer-lived variant needs its own review                                               |
| Terms/privacy acknowledgement         | Not collected                                                               | No approved terms/privacy documents exist; collecting consent to non-existent terms would be fake. Owner decision |
| `NEXT_PUBLIC_API_URL` (Phase 1)       | Removed in favour of a same-origin proxy and server-only `API_INTERNAL_URL` | Keeps cookies first-party, removes CORS from the browser path                                                     |
| Control Center                        | Header badge now "Phase 2 · Auth & Security"; page requires sign-in         | —                                                                                                                 |

## Evidence

- Code: see the "Files changed" list below.
- Docs: ADR-201–204, `docs/security/README.md`, `docs/security/permissions.md`, `docs/api/auth-endpoints.md`, plus updates to `setup.md`, `testing.md`, `system-overview.md` and `README.md`.
- Screenshots (local run): sign-in page, Account security page (profile, password change, signed-in devices with "This device", activity with a failed sign-in recorded, MFA shown as "Not available").

### Files changed

- **API, new:**
  - `app/core/{auth,client_info,permissions,rate_limit,security,security_headers}.py`
  - `app/services/{auth_service,authorization,email,email_templates,security_events,user_agent}.py`
  - `app/schemas/auth.py`
  - `app/api/v1/endpoints/{auth,security}.py`
  - `app/cli.py`
  - `migrations/versions/20261129_0002_auth_security.py`
  - `tests/{auth_helpers,test_auth_flows,test_authorization,test_security_controls}.py`
- **API, modified:** `app/core/{config,errors}.py`, `app/db/models.py`, `app/main.py`, `app/api/v1/router.py`, `pyproject.toml`, `.env.example`, `tests/{conftest,test_database,test_config_and_logging}.py`
- **Web, new:**
  - `proxy.ts`
  - `app/api/v1/[...path]/route.ts`
  - `app/(public)/**`
  - `app/(app)/account/security/page.tsx`
  - `app/(app)/security/events/page.tsx`
  - `features/auth/*`
  - `features/account/*`
  - `components/shell/user-menu.tsx`
  - `lib/auth/{routes,server}.ts`
  - `lib/config/server-env.ts`
  - `lib/utilities/format.ts`
  - `tests/{auth.test.tsx,proxy.test.ts}`
  - `e2e/{auth.setup,auth.spec,support}.ts`
- **Web, modified:**
  - `app/layout.tsx`
  - `app/(app)/{layout,providers}.tsx`
  - `app/(app)/control-center/page.tsx`
  - `components/shell/top-bar.tsx`
  - `features/system-status/system-status-provider.tsx`
  - `lib/api/{client,contracts}.ts`
  - `Dockerfile`, `playwright.config.ts`, `.env.example`
  - `tests/{api-client.test.ts,helpers.tsx,setup.ts,shell.test.tsx}`
  - `e2e/smoke.spec.ts`
- **Web, removed:** `lib/config/env.ts` (public API URL no longer needed)
- **Repo:** `docker-compose.yml`, `.env.example`, `.gitignore`, `.gitleaks.toml`, `.github/workflows/ci.yml`, `infra/scripts/smoke.sh`, `README.md`, `docs/**`

## Sign-off recommendation

- [ ] Ready for Phase 3
- [x] **Not ready for Phase 3 until:** (1) ADR-201–204 are approved, (2) the MFA deferral is approved or MFA is scheduled as Phase 2.8, and (3) CI passes once on GitHub. No critical or high defects are known.
