# ADR-201 — Authentication Strategy: Application-Managed Identity

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29
- **Phase:** 02

## Context

KVL AI CALL needs registration, sign-in, email verification, recovery and a role foundation that Phase 3 (multi-tenant workspaces) extends. The stack is FastAPI + PostgreSQL + Next.js (ADR-002/003/004). There is no approved external identity provider, no budget decision for one, and enterprise SSO is out of scope for Phase 2.

Options considered:

| Option                                          | Pros                                                                                                 | Cons                                                                                                                     |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| **A. App-managed identity in FastAPI** (chosen) | One system, data stays in our Postgres, full control over tenancy in Phase 3, no vendor cost/lock-in | We own password storage, recovery and rate limiting (mitigated below)                                                    |
| B. Hosted IdP (Auth0, Clerk, Cognito…)          | Mature MFA/SSO out of the box                                                                        | Vendor cost and data-residency decision not made; tenant model must be mapped to the vendor's; two sources of user truth |
| C. Next.js auth library (Auth.js)               | Quick UI integration                                                                                 | Splits identity between the web tier and the API; the API is the security boundary for every later module                |

## Decision

**Self-managed authentication in the FastAPI API, built on maintained, security-reviewed primitives.** The API is the single source of truth and the only security boundary; the web app never decides who is authenticated on its own.

| Concern                    | Decision                                                                                                                                                                                                                                              |
| -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Identifier                 | Email address, stored lower-case and unique                                                                                                                                                                                                           |
| Password hashing           | **Argon2id** via `argon2-cffi` (RFC 9106 low-memory profile defaults: t=3, m=64 MiB, p=4); transparent rehash on login when parameters change                                                                                                         |
| Password policy            | Length-based (NIST SP 800-63B): min **12**, max 128 characters, no composition rules; reject common/predictable passwords and passwords containing the user's name or email local part                                                                |
| Compromised-password check | Local blocklist now. Optional HIBP k-anonymity range check is **deferred**: it sends a hash prefix to a third party and needs an owner privacy decision                                                                                               |
| Email verification         | **Required before first sign-in.** Unverified accounts cannot sign in; completing a password reset also verifies (it proves inbox control)                                                                                                            |
| Registration               | Open self-registration behind `REGISTRATION_ENABLED` (can be closed per environment). New users get the least-privilege `viewer` role                                                                                                                 |
| Recovery                   | Emailed single-use reset link, 30-minute expiry, generic response for unknown emails, all sessions revoked on reset                                                                                                                                   |
| Sessions                   | Server-side sessions with opaque cookie tokens — see ADR-202                                                                                                                                                                                          |
| Account lifecycle          | `active` / `disabled` status; disabled accounts cannot sign in and their sessions stop validating immediately                                                                                                                                         |
| Bootstrap                  | First owner is granted by a trusted operator CLI: `python -m app.cli assign-role --email … --role platform_owner` (no "first user becomes owner" race). _Phase 3: this is now a platform role; workspace owners are created by creating a workspace._ |

### MFA scope — deferred (needs owner approval)

MFA is **not implemented in Phase 2.** Plan: TOTP (authenticator apps, RFC 6238) with ten single-use recovery codes stored as Argon2 hashes, step-up re-authentication to enrol/remove, rate-limited verification, security-alert emails, and an MFA-pending session state between password and code. The schema needs one `user_mfa_factors` table and one `user_recovery_codes` table, both additive. `GET /auth/me` already returns `mfa: {available: false, enabled: false}` and the UI shows MFA as "Not available", so nothing claims MFA exists.

Risk while deferred: a phished or reused password is sufficient to sign in. Mitigations: verified email, rate limiting, new-device sign-in alerts, session visibility and revocation, and a 12-character minimum.

## Consequences

- We own security-sensitive code; it is concentrated in `app/core/security.py`, `app/core/auth.py`, `app/services/auth_service.py` and covered by 50+ API tests.
- Migration path: a hosted IdP or SSO can be added later as an additional login method. `users` stays the application identity, and external identities would link to it.
- Phase 3 adds workspaces without changing the identity model (see ADR-204).
