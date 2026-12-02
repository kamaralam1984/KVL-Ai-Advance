# Threat model & asset register (Phase 20.1)

Reviewed 2026-12-02 against the running code. Status reflects evidence, not intent. Live register: **/operations → Findings**.

## Assets and classification

| Asset                                          | Class        | Where                                                                  | Access path                              | Retention / deletion                          | Protection                                           |
| ---------------------------------------------- | ------------ | ---------------------------------------------------------------------- | ---------------------------------------- | --------------------------------------------- | ---------------------------------------------------- |
| Password hashes, MFA secrets, recovery codes   | Restricted   | Postgres `users`, `user_mfa`                                           | Auth service only                        | Account lifetime                              | Argon2id; MFA secret Fernet-encrypted (separate key) |
| Session / CSRF tokens                          | Restricted   | Cookies (HttpOnly, Secure, SameSite, `__Host-`) + SHA-256 hashes in DB | Browser ↔ API                            | Absolute lifetime, revocable                  | Hashed at rest, rotated on sign-in                   |
| Provider credentials (Twilio etc.)             | Restricted   | `telephony_secrets`                                                    | Telephony adapters                       | Until rotated                                 | Fernet MultiFernet, key rotation supported           |
| Recordings                                     | Restricted   | Provider (Twilio) + signed proxy                                       | Call-center permission + 5-min HMAC link | Workspace policy; erasure deletes at provider | Never public; audited                                |
| Transcripts, AI outputs                        | Restricted   | Postgres (RLS)                                                         | intelligence.* permissions               | Workspace retention; erasure                  | Redaction before storage; RLS                        |
| Contacts (CRM), call metadata                  | Confidential | Postgres (RLS)                                                         | crm._, telephony._ permissions           | Erasure on verified request                   | RLS; permissioned exports                            |
| Knowledge files, agent prompts, voice profiles | Confidential | Local volume + Postgres                                                | agents/kb permissions                    | Until deleted                                 | RLS; upload type/size limits                         |
| Invoices, payments, usage                      | Confidential | Postgres (RLS)                                                         | billing.view / platform billing          | Financial retention                           | Immutable invoices; no card data (Stripe hosted)     |
| Backups                                        | Restricted   | `var/backups` (encrypted) → off-host (pending)                         | Operators                                | Per backup policy                             | AES-256 + PBKDF2, key file, SHA-256 checked          |
| Logs                                           | Internal     | Container stdout                                                       | Operators                                | Platform policy                               | Structured; redaction of secrets/emails/links        |

## Trust boundaries

```mermaid
flowchart LR
  B[Browser] -- HTTPS, cookies, CSRF --> W[Next.js web]
  W -- same-site API --> A[FastAPI API]
  P[Twilio / Stripe / AI providers] -- signed webhooks --> A
  A -- kvl_app role, RLS --> D[(PostgreSQL)]
  K[Worker] -- per-tenant RLS context --> D
  A -- server-side keys --> P
  O[Platform staff + MFA] -- platform permissions --> A
  D -. encrypted dumps .-> BK[(Backups)]
```

## Threat register (summary)

| Threat                                    | Control in place                                                                                         | Evidence                                                | Status                                                 |
| ----------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------ |
| Cross-tenant access / IDOR                | RLS on every tenant table, context from verified membership, worker resets context                       | `test_tenant_isolation.py` + per-module isolation tests | Mitigated                                              |
| Privilege escalation                      | Central permission catalog, deny by default, tenant roles cannot grant platform roles                    | `test_authorization.py`, `test_tenant_roles.py`         | Mitigated                                              |
| Account takeover / credential stuffing    | Argon2id, IP + account rate limits, new-device email, TOTP MFA, session revocation                       | `test_mfa.py`, `test_security_controls.py`              | Mitigated (MFA opt-in for members, required for staff) |
| Session theft                             | HttpOnly/Secure/`__Host-` cookies, fixation defence, revocation, admin incident revoke                   | `test_privacy_ops.py` (revoke), auth tests              | Mitigated                                              |
| Secret leakage                            | Server-side keys, blank-secret validation, gitleaks in CI, log redaction                                 | CI secrets job, `test_security_controls.py`             | Mitigated                                              |
| SQLi / XSS / CSRF                         | ORM + bound parameters, React escaping, strict CSP on API, CSRF header + trusted origin                  | Tests + headers middleware                              | Mitigated                                              |
| SSRF                                      | Registered endpoints, private/metadata ranges blocked, redirect/DNS re-validation                        | `test_workflows.py`                                     | Mitigated                                              |
| Webhook spoofing / replay                 | Provider signatures, timestamp tolerance, event-id dedupe, minimized payloads                            | telephony/workflow/billing tests                        | Mitigated                                              |
| Recording/transcript/export exposure      | Signed short-lived links, permission checks, export tokens expire                                        | callcenter, analytics, privacy tests                    | Mitigated                                              |
| Dialer abuse / consent bypass             | Eligibility re-checked before each attempt, DNC, quiet hours, emergency stop, erased-contact suppression | execution + privacy tests                               | Mitigated                                              |
| Prompt injection in KB/caller input       | Tool allow-list, policy guard, AI never bypasses authorization                                           | `test_voice_security.py`                                | Mitigated                                              |
| Payment abuse / duplicate charging        | Verified webhooks, dedupe, amount/currency cross-check, idempotent invoices                              | `test_billing.py`                                       | Mitigated                                              |
| DoS / resource exhaustion                 | Rate limits, size caps, timeouts, circuit breakers                                                       | Rate-limit tests                                        | Partial — no WAF/edge (finding `edge`)                 |
| Insider misuse / destructive admin action | Platform MFA, four-eyes on refunds and privacy, audit events, key-armed controls                         | Tests above                                             | Mitigated                                              |
| Backup theft / loss                       | Encrypted dumps, checksum-verified restore                                                               | restore-test evidence                                   | Partial — off-host copy pending                        |

Open items with owners are in the findings register (pen test, staging, off-host backups, RPO/RTO approval, branch protection, alert routing, object storage, DB TLS, edge/WAF).
