# Security Controls (Phase 2)

What is enforced today, where, and how it is verified. Architecture rationale lives in ADR-201–204.

## Checklist

| Control                    | Implementation                                                                                                                     | Verified by                                                                           |
| -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Password storage           | Argon2id, rehash on parameter change                                                                                               | `test_register_creates_unverified_viewer…`                                            |
| Password policy            | ≥12 / ≤128 chars, blocklist, no name/email; no composition rules                                                                   | `test_register_enforces_password_policy`, web `auth.test.tsx`                         |
| Account enumeration        | Generic 202 for register/resend/reset; identical login failure message; dummy hash for unknown emails                              | `test_duplicate_registration_is_indistinguishable`, `test_login_failures_are_generic` |
| Session tokens             | 256-bit random, SHA-256 at rest, HttpOnly + SameSite=Lax (+ Secure/`__Host-` in prod)                                              | `test_login_sets_hardened_cookies…`, E2E step 11                                      |
| Session lifecycle          | 12 h idle, 7 d absolute, revoke one/others/all, rotation on password change                                                        | `test_idle_and_absolute_session_expiry`, `test_session_listing_and_revocation`        |
| Session fixation           | Presented session revoked at sign-in; new token always issued                                                                      | `test_login_rotates_session_to_prevent_fixation`                                      |
| CSRF                       | SameSite + Origin allow-list + session-bound `X-CSRF-Token`                                                                        | `test_logout_requires_csrf…`, `test_cross_site_state_change_blocked…`, E2E            |
| CORS                       | Allow-list only, credentials, no wildcard/http in staging/prod (config fails fast)                                                 | `test_cors_allows_csrf_header_for_trusted_origin_only`, config tests                  |
| Authorization              | Deny by default, server-side `require_permission`, escalation guards                                                               | `test_authorization.py` (7 tests)                                                     |
| Rate limiting              | Central rules, Postgres-backed, temporary (no permanent lockout)                                                                   | `test_registration_rate_limited_per_ip`, `test_login_throttles_*`, resend/reset tests |
| Security headers (API)     | CSP `default-src 'none'`, nosniff, DENY framing, no-referrer, `Cache-Control: no-store`, HSTS in staging/prod                      | `test_api_security_headers`                                                           |
| Security headers (web)     | Nonce-based CSP (`strict-dynamic`), frame-ancestors none, nosniff, Referrer-Policy, Permissions-Policy, HSTS when `KVL_HTTPS=true` | `proxy.test.ts`, smoke script                                                         |
| Sensitive caching          | API `no-store`; authenticated pages are dynamic (`private, no-store`)                                                              | headers test                                                                          |
| Security events            | `security_events` table + structured log line; no secrets/emails                                                                   | `test_logs_never_contain_passwords_tokens_or_links`                                   |
| Secrets                    | `.env*` git-ignored, placeholders only, `SecretStr`, gitleaks in CI                                                                | `gitleaks` (0 findings in tracked files)                                              |
| Open redirect              | `next` accepts only same-site relative paths                                                                                       | `auth.test.tsx` route helpers                                                         |
| Tenant isolation (Phase 3) | Membership-validated context + PostgreSQL RLS as restricted role `kvl_app`; append-only audit                                      | `docs/security/cross-tenant-test-plan.md` (18 scenarios)                              |

## Rate limits

Defined once in `apps/api/app/core/rate_limit.py` (`RULES`). Fixed windows; counters keyed by SHA-256 fingerprints, shared across API instances.

| Rule                                       | Limit                  | Window     | Key                 |
| ------------------------------------------ | ---------------------- | ---------- | ------------------- |
| `login_ip`                                 | 30 attempts            | 15 min     | client IP           |
| `login_account_failures`                   | 10 **failed** attempts | 15 min     | email               |
| `register_ip`                              | 10                     | 1 h        | client IP           |
| `verification_resend_ip` / `_account`      | 10 / 3                 | 1 h        | IP / email          |
| `password_reset_request_ip` / `_account`   | 10 / 3                 | 1 h        | IP / email          |
| `token_redeem_ip` (verify, reset complete) | 20                     | 15 min     | client IP           |
| `password_change_user`                     | 5                      | 15 min     | user ID             |
| `tenant_create_user`                       | 10 workspaces          | 24 h       | user ID             |
| `slug_check_user`                          | 120                    | 15 min     | user ID             |
| `invite_tenant` / `invite_actor`           | 100 / 30               | 24 h / 1 h | workspace / inviter |
| `invitation_redeem_ip` (preview, accept)   | 30                     | 15 min     | client IP           |

Responses: HTTP 429, `code: rate_limited`, `Retry-After` header. The per-account login throttle is temporary by design: it expires with its window, so an attacker cannot permanently lock a user out.

`RATE_LIMIT_ENABLED=false` is rejected in staging and production.

### Client IP and proxies

`X-Forwarded-For` is honoured only when the direct peer matches `TRUSTED_PROXIES` (CIDRs or host names). In docker compose the API trusts only the `web` container. In production, put the web tier behind a load balancer that **overwrites** `X-Forwarded-For`, and list that load balancer in the web tier's network path. Next.js keeps a client-supplied header when present. If the web server is exposed directly, per-IP limits could be spoofed, though per-account limits still hold.

## Security events

Types: `registration`, `email_verification`, `verification_resend`, `login`, `logout`, `password_reset_request`, `password_reset_complete`, `password_change`, `session_revoked`, `sessions_revoked_all`, `role_assigned`, `role_removed`.

Each row stores: type, outcome, user, actor (for admin actions), IP, user agent, request ID, and small allow-listed `details` (e.g. `reason: bad_password`). Failed sign-ins for unknown emails store a non-reversible fingerprint, never the address.

Access: `GET /api/v1/security/events` (permission `security.events.read`, UI at `/security/events`); users see their own recent events at `/account/security`.

## Secrets handling

- Real values only in the deployment secret store (ADR-006) or untracked `.env` files.
- Settings that hold secrets are `SecretStr` (`DATABASE_URL`, `SMTP_PASSWORD`) and never logged or returned.
- No secrets in the browser bundle: the web app has **no** `NEXT_PUBLIC_*` variables; `API_INTERNAL_URL` is server-only.
- Rotation: DB and SMTP credentials are rotated in the secret store and picked up on restart. Session tokens are invalidated by revoking rows. There is no signing key to rotate, because sessions are opaque.
- Scan: `docker run --rm -v "$PWD":/repo:ro zricethezav/gitleaks:v8.28.0 dir /repo --config /repo/.gitleaks.toml`

## Known limitations

- **MFA deferred** (ADR-201); needs owner approval.
- **No CAPTCHA.** Rate limits and generic responses only. Add a challenge if abuse is observed.
- **Fixed-window** limiter allows up to 2× burst at a window boundary.
- **Email has no retry queue** (ADR-203).
- `style-src 'unsafe-inline'` in the web CSP: React style attributes cannot be nonce-protected. Scripts remain nonce-only.
