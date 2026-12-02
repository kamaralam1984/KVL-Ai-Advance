# ADR-202 — Session & Token Strategy: Server-Side Sessions in HttpOnly Cookies

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29
- **Phase:** 02

## Context

The spec prefers avoiding long-lived tokens in browser storage. We need instant revocation (logout, "sign out other sessions", password reset), device visibility, and CSRF protection. The web app (Next.js) and API (FastAPI) are separate services.

## Decision

### Opaque server-side sessions, not JWTs

- Sign-in creates a `user_sessions` row and returns a **256-bit random token** in a cookie. The database stores only `sha256(token)`; a DB leak yields no usable sessions.
- No access/refresh token pair: there is nothing to rotate or detect reuse of, and revocation is a single `UPDATE`. Every request validates against the database (indexed lookup), which is acceptable at this scale and is what makes revocation immediate.

### Lifetimes

| Limit               | Value                                          | Setting                               |
| ------------------- | ---------------------------------------------- | ------------------------------------- |
| Idle timeout        | 12 hours since last activity                   | `SESSION_IDLE_TIMEOUT_MINUTES=720`    |
| Absolute lifetime   | 7 days from sign-in                            | `SESSION_ABSOLUTE_LIFETIME_HOURS=168` |
| Activity resolution | `last_seen_at` updated at most once per minute | —                                     |

There is no "remember me" option. Sessions already last 7 days without it, and a longer-lived variant would need its own risk review.

### Cookies

| Cookie                                           | Purpose                                         | Flags                                                                                                             |
| ------------------------------------------------ | ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `kvl_session` (`__Host-kvl_session` when Secure) | Session token                                   | `HttpOnly`, `SameSite=Lax`, `Path=/`, no `Domain`, `Secure` in staging/production (enforced by config validation) |
| `kvl_csrf` (`__Host-kvl_csrf` when Secure)       | CSRF token (readable by JS so it can be echoed) | Same, but **not** HttpOnly                                                                                        |

The `__Host-` prefix (Secure, Path=/, no Domain) prevents subdomain cookie injection.

### Same-origin delivery (BFF proxy)

The browser talks **only to the web origin**. Next.js proxies `/api/v1/*` to the API (`app/api/v1/[...path]/route.ts`, header allow-list in both directions). Cookies are therefore first-party, and CORS is not involved for browser traffic. Server components validate the session by calling `GET /api/v1/auth/me` server-to-server. `proxy.ts` only does a fast "is there a cookie at all" redirect; it is a UX shortcut, not a security check.

### CSRF

1. **SameSite=Lax** blocks cookies on cross-site sub-requests.
2. **Origin allow-list** on every state-changing auth/admin endpoint: a browser `Origin` not in `CORS_ORIGINS`, or `Sec-Fetch-Site: cross-site`, gets a 403. This also stops login CSRF.
3. **Synchronizer token bound to the session:** authenticated writes must send `X-CSRF-Token`; the API compares `sha256(header)` with `user_sessions.csrf_token_hash` in constant time.

### Revocation and logout semantics

| Action                  | Effect                                                                      |
| ----------------------- | --------------------------------------------------------------------------- |
| Logout                  | Current session revoked, cookies cleared; idempotent                        |
| Revoke one session      | Own sessions only; another user's session ID returns 404 (no probing)       |
| Sign out other sessions | All of the user's sessions except the current one                           |
| Password change         | Other sessions revoked; **current session rotated** (new token + CSRF)      |
| Password reset          | **All** sessions revoked                                                    |
| Admin                   | `security.sessions.manage` revokes every session for a user                 |
| Sign-in (fixation)      | Any session presented at sign-in is revoked; a fresh token is always issued |

### Realtime (future)

WebSocket/SSE connections (ADR-005, later phases) authenticate with the same session cookie during the handshake (same origin) and re-validate periodically; no separate token is minted.

## Consequences

- One DB read per authenticated request. Redis caching can be added later behind `validate_session` without API changes.
- Cross-origin API clients (mobile, integrations) will need a separate token scheme in a later phase. Out of scope here.
- Behind a proxy or load balancer, `TRUSTED_PROXIES` must be set so per-IP rate limits see real client IPs (see `docs/security/README.md`).
