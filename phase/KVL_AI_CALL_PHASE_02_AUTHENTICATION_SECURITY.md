# KVL AI CALL — Phase 02: Authentication & Security
## Detailed Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 02 of 20  
**Phase name:** Authentication & Security  
**Dependency:** Phase 01 — Project Foundation must be completed, tested and approved.  
**Objective:** Implement a secure, maintainable identity and access foundation for KVL AI CALL users, with authentication, session management, account recovery, basic authorization foundations, security controls, audit events and testing.

> **Phase completion rule:** Authentication and security foundations must be implemented, tested and verified. UI-only login screens or mocked authentication are not sufficient.

---

# 1. Phase 2 Goals

By the end of this phase:

- [ ] Users can register through an approved registration flow.
- [ ] Users can sign in and sign out securely.
- [ ] Email verification is implemented if required by the chosen policy.
- [ ] Password reset and recovery flow works.
- [ ] Session lifecycle and revocation are implemented.
- [ ] Authentication APIs and frontend guards work.
- [ ] Basic role/permission framework is established for later expansion.
- [ ] Security-sensitive actions are protected.
- [ ] Authentication events are logged safely.
- [ ] Rate limiting and abuse controls are implemented.
- [ ] MFA foundation or first supported MFA method is implemented if included in approved scope.
- [ ] Secure configuration and secret management are reviewed.
- [ ] Automated tests and manual security checks pass.
- [ ] Phase 2 documentation and completion report are ready.

---

# 2. Scope

## In Scope

- Registration.
- Login.
- Logout.
- Email verification, if enabled by policy.
- Password reset.
- Session management.
- Authenticated frontend routing.
- Basic role/permission architecture.
- Authentication middleware/dependencies.
- Security event logging.
- Rate limiting and abuse prevention.
- Account/session controls.
- Authentication-related notifications.
- MFA groundwork and/or implementation based on approved scope.
- Tests, documentation and review.

## Not In Scope Yet

- Full multi-tenant workspace implementation (Phase 3).
- Full CRM permission matrix (later modules).
- Complete team management interface.
- Enterprise SSO/SAML unless separately approved.
- Full production security/compliance certification.
- Full billing/entitlement logic.
- Telephony provider credential management (Phase 6).
- AI agent and calling features.

---

# 3. Authentication Architecture Decisions

Create and update ADRs in `docs/architecture/decisions/`.

## ADR-201 — Authentication Strategy

Choose and document one primary authentication approach. Do not implement overlapping authentication systems without a clear reason.

Document:
- Authentication provider or self-managed identity approach.
- Password policy.
- Email verification policy.
- Token/session model.
- Session storage.
- Account recovery model.
- MFA plan.
- Frontend and backend integration.
- Account lifecycle.
- Migration and future compatibility.

The chosen solution must be maintained, security-reviewed and compatible with the project architecture.

## ADR-202 — Session & Token Strategy

Document:
- Session expiration.
- Idle timeout, where implemented.
- Session revocation.
- Refresh strategy, if tokens are used.
- Secure cookie policy, if cookie-based authentication is selected.
- Token storage and exposure risks.
- Device/session management.
- Logout semantics.
- CSRF protection requirements for cookie-based auth.
- Authentication across API and realtime connections.

**Preferred security principle:** Avoid storing sensitive long-lived authentication tokens in browser local storage. Use a security-reviewed session/cookie approach where feasible.

## ADR-203 — Email Delivery

Document:
- Email provider.
- Verification email.
- Password-reset email.
- Security alerts.
- Rate limits and delivery failures.
- Template management.
- Link expiration.
- Avoid exposing whether an account exists in sensitive recovery responses.

## ADR-204 — Authorization Foundation

Establish a minimal authorization model for later phases:

- User.
- Role.
- Permission.
- Role-to-permission mapping.
- User-to-role assignment.
- Resource/action checks.

Phase 2 should establish the reusable mechanism. The full tenant/team/resource authorization matrix is built in later phases.

---

# 4. Authentication UX

## 4.1 Sign-Up Page

Fields, based on approved product policy:

- Full name.
- Email.
- Password.
- Confirm password, if used.
- Terms/privacy acknowledgement where legally and operationally required.

Requirements:
- Validate input on client and server.
- Clear validation messages.
- Password strength guidance.
- Do not reveal sensitive account state.
- Prevent repeated abusive submissions.
- Display success, error and loading states.
- Verification-required flow must be clearly explained.

## 4.2 Login Page

Fields:
- Email/username identifier, depending on decision.
- Password.
- Remember-me option only if designed securely.
- Forgot password.
- Sign-up link if registration is enabled.

Requirements:
- Input validation.
- Secure server-side verification.
- Generic failure messages to reduce account enumeration.
- Rate limiting.
- Loading/error states.
- Keyboard-accessible form.
- No password logging.

## 4.3 Email Verification

If enabled:

- Generate secure, unpredictable, time-limited verification token or use provider-managed verification.
- Store token securely or rely on the selected auth provider.
- Verify token expiration.
- Avoid logging token or URL.
- Resend-verification rate limit.
- Handle already-verified accounts.
- Handle expired/invalid links safely.
- Avoid enumeration where applicable.

## 4.4 Password Reset

Flow:

1. User enters email.
2. System responds with a privacy-safe generic message.
3. If account is eligible, send secure reset email.
4. Reset link/token expires.
5. User enters new password.
6. Password is validated.
7. Password reset is completed securely.
8. Existing sessions are revoked or managed according to the security policy.
9. User receives a security notification.

Requirements:
- Rate limiting.
- Token expiration.
- One-time token use.
- Secure token storage.
- No tokens in logs.
- Generic response to prevent account enumeration.
- Tests for expired, invalid and reused tokens.

## 4.5 Logout

- Logout must invalidate/revoke the relevant session according to the chosen architecture.
- Clear browser session state.
- Redirect to an appropriate public page.
- Handle expired sessions.
- Add logout tests.
- Provide an all-sessions logout mechanism if supported by the chosen session system.

---

# 5. Session Management

## Requirements

- Secure session lifecycle.
- Expiration policy.
- Session revocation.
- Session/device metadata where appropriate.
- Current session visibility if supported.
- Logout.
- Optional revoke-all-sessions action.
- Security alerts for sensitive session events.
- Protection against session fixation.
- Reauthentication for sensitive account actions where appropriate.

## Security considerations

- HTTPS required in production.
- Cookie flags, if cookies are used: `Secure`, `HttpOnly`, appropriate `SameSite`.
- Domain/path scoping reviewed.
- CSRF protection for cookie-authenticated state-changing requests.
- Refresh-token rotation and reuse detection, if applicable.
- Avoid exposing tokens to client-side scripts.
- Never log raw tokens.
- Never embed secrets in frontend code.

---

# 6. Basic Authorization Framework

## 6.1 Initial Roles

Roles may include:

- `owner`
- `admin`
- `manager`
- `agent`
- `viewer`

These are initial role concepts only. Their final permissions should be validated in Phase 3 and subsequent feature phases.

## 6.2 Permission Naming

Use a consistent permission naming convention, such as:

- `dashboard.read`
- `users.read`
- `users.manage`
- `settings.read`
- `settings.manage`
- `security.sessions.manage`

The actual permission catalog must be documented and reviewed.

## 6.3 Authorization Requirements

- Deny by default.
- Validate authorization on the server for protected actions.
- UI hiding is not authorization.
- Protect API endpoints.
- Avoid privilege escalation.
- Audit privileged actions.
- Add authorization tests.
- Prepare the framework for tenant/resource checks in Phase 3.

## 6.4 Role/Permission Foundation

Create a reusable authorization service or equivalent abstraction.

Suggested entities (exact schema to be finalized):

### `roles`

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `name` | VARCHAR | Role identifier |
| `description` | TEXT | Role description |
| `created_at` | TIMESTAMPTZ | Creation time |
| `updated_at` | TIMESTAMPTZ | Update time |

### `permissions`

| Field | Type | Purpose |
|---|---|---|
| `id` | UUID | Primary key |
| `key` | VARCHAR | Permission key |
| `description` | TEXT | Permission description |

### `role_permissions`

| Field | Type | Purpose |
|---|---|---|
| `role_id` | UUID | Role reference |
| `permission_id` | UUID | Permission reference |

### `user_roles`

| Field | Type | Purpose |
|---|---|---|
| `user_id` | UUID | User reference |
| `role_id` | UUID | Role reference |
| `created_at` | TIMESTAMPTZ | Assignment time |

The selected authentication provider may own some of these tables or structures. Do not duplicate provider-owned data. Document integration boundaries and use migrations for any application-owned schema.

---

# 7. Security Controls

## 7.1 Password Policy

Define and document:
- Minimum password length.
- Password strength validation.
- Compromised-password checking approach if available.
- Password reset behavior.
- Password change behavior.
- Avoid forced complexity rules that encourage predictable password patterns; use current security guidance.
- Avoid password storage in application logs or analytics.

If passwords are managed by an external identity provider, document the provider's controls and the application's responsibility.

## 7.2 Rate Limiting

Apply limits to sensitive endpoints, including:

- Registration.
- Login.
- Password reset request.
- Verification resend.
- Token/verification endpoints.
- MFA endpoints, if implemented.

Requirements:
- Per-IP and/or per-account risk-based controls.
- Avoid permanent account lockouts that attackers can abuse.
- Use temporary throttling and progressive safeguards.
- Log security events without logging secrets.
- Configure limits centrally and document them.

## 7.3 Abuse Protection

- Automated abuse detection.
- Repeated failed-login monitoring.
- CAPTCHA or equivalent challenge only where risk or policy requires it.
- IP/network abuse controls.
- Safe account lockout or throttle policy.
- Security alerts.
- Recovery protection.
- Admin visibility into security events where appropriate.

## 7.4 CSRF / CORS

- CORS allowlist for approved frontend origins.
- No permissive production wildcard configuration for credentialed requests.
- CSRF defense for cookie-based authentication.
- Validate origin and other relevant signals according to architecture.
- Document frontend/backend origins per environment.

## 7.5 Security Headers

Configure and validate appropriate headers, including:
- Content-Security-Policy (CSP), carefully reviewed.
- Strict-Transport-Security (production HTTPS).
- X-Content-Type-Options.
- Referrer-Policy.
- Frame protection via CSP or appropriate header.
- Permissions-Policy.
- Cache policy for sensitive pages and responses.

Do not copy an overly restrictive CSP without testing the application's actual assets and integrations.

## 7.6 Secrets

- Secret values are stored only in approved secret storage or protected environment files.
- No secrets in Git.
- No secrets in logs.
- No secrets in browser bundles.
- Document rotation and access controls.
- Use placeholders in examples.
- Scan the repository for accidental secret exposure.

## 7.7 Security Event Logging

Capture suitable events:

- Login success.
- Login failure.
- Logout.
- Password reset request/completion.
- Email verification.
- MFA enrollment or removal, if supported.
- Session revocation.
- Role/permission changes.
- Sensitive account setting changes.

Event records should contain minimal useful context and should not include passwords, raw tokens, reset URLs or unnecessary personal information.

---

# 8. Authentication API Contracts

Exact routes depend on the chosen auth provider. Document and test the routes actually implemented.

Illustrative API/application endpoints:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/auth/register` | POST | Registration, if app-managed |
| `/api/v1/auth/login` | POST | Login, if app-managed |
| `/api/v1/auth/logout` | POST | Logout/session revocation |
| `/api/v1/auth/me` | GET | Current authenticated user |
| `/api/v1/auth/verify-email` | POST/GET | Verification handling |
| `/api/v1/auth/resend-verification` | POST | Resend verification |
| `/api/v1/auth/password-reset/request` | POST | Request recovery |
| `/api/v1/auth/password-reset/complete` | POST | Complete recovery |
| `/api/v1/auth/password/change` | POST | Change password |
| `/api/v1/auth/sessions` | GET | Session list, if supported |
| `/api/v1/auth/sessions/revoke` | POST/DELETE | Revoke session, if supported |
| `/api/v1/auth/sessions/revoke-all` | POST | Revoke all sessions, if supported |
| `/api/v1/security/events` | GET | Security event access, permission-gated |

Do not create application-owned endpoints that conflict with the selected identity provider's native endpoints. Document provider/API mapping.

---

# 9. Frontend Authentication Integration

## Requirements

- Auth state abstraction.
- Current user retrieval.
- Session-aware UI.
- Protected route handling.
- Server-side protection for protected pages and APIs where applicable.
- Logout behavior.
- Expired-session handling.
- Loading state.
- Error state.
- Redirect behavior.
- Authentication form validation.
- Accessible form controls.

## Suggested frontend structure

```text
apps/web/
├── app/
│   ├── (public)/
│   │   ├── login/
│   │   ├── register/
│   │   ├── forgot-password/
│   │   └── reset-password/
│   └── (protected)/
│       └── control-center/
├── features/
│   └── auth/
│       ├── components/
│       ├── hooks/
│       ├── services/
│       ├── schemas/
│       └── types/
├── lib/
│   ├── auth/
│   └── api/
└── tests/
```

This structure is illustrative and may be adapted to the project conventions established in Phase 1.

---

# 10. Backend Authentication Integration

## Requirements

- Auth provider integration or application-managed authentication.
- Authentication middleware/dependency.
- Current-user resolution.
- Protected API endpoints.
- Authorization checks.
- Session validation.
- Error handling.
- Security event service.
- Rate limiting.
- Tests.

## Suggested backend structure

```text
apps/api/app/
├── api/
│   └── v1/
│       └── endpoints/
│           └── auth.py
├── core/
│   ├── auth.py
│   ├── security.py
│   └── rate_limit.py
├── services/
│   ├── auth_service.py
│   └── security_event_service.py
├── repositories/
├── schemas/
├── db/
└── tests/
```

Adapt to the architecture established in Phase 1.

---

# 11. MFA (Multi-Factor Authentication)

MFA scope must be decided and documented during implementation.

If implemented in Phase 2, include:
- Enrollment.
- Verification.
- Recovery codes or an equivalent recovery mechanism.
- Secure recovery-code storage.
- MFA removal flow.
- Reauthentication for sensitive changes.
- User guidance.
- Rate limiting.
- Tests.

If MFA is deferred, Phase 2 must document the chosen provider's capabilities, risks and plan for a later implementation. Do not display an MFA feature as available if it has not been implemented.

---

# 12. Notifications & Security Messaging

Implement appropriate notification templates and flows:

- Email verification.
- Password reset.
- Password changed notification.
- New or unusual session alert, where supported.
- MFA/security change notification, where supported.

Requirements:
- Clear, professional messages.
- Avoid sensitive information in emails.
- Do not include raw passwords.
- Links should be time-limited and secure.
- Verify templates in test environment.
- Document delivery provider and failure behavior.

---

# 13. Testing Plan

## 13.1 Registration Tests
- Valid registration.
- Invalid email.
- Password validation.
- Duplicate-account behavior.
- Verification-required behavior.
- Abuse/rate limit.
- Generic response where enumeration prevention is required.

## 13.2 Login Tests
- Valid login.
- Invalid password.
- Unknown account.
- Rate limiting.
- Session creation.
- Secure session handling.
- Error message privacy.

## 13.3 Logout & Session Tests
- Logout.
- Session invalidation.
- Expired session.
- Revoke session.
- Revoke all sessions if supported.
- Session fixation protection.

## 13.4 Password Recovery Tests
- Request recovery.
- Unknown account privacy.
- Valid reset.
- Invalid token.
- Expired token.
- Reused token.
- Session revocation policy.
- Notification.

## 13.5 Authorization Tests
- Unauthenticated access denied.
- Authorized access succeeds.
- Unauthorized role denied.
- Privileged actions protected.
- Role/permission assignment tests.
- No privilege escalation.

## 13.6 Security Tests
- CSRF behavior if applicable.
- CORS configuration.
- Security headers.
- Rate limits.
- Secret exposure checks.
- Logs do not contain sensitive tokens.
- Sensitive response caching behavior.

## 13.7 End-to-End Tests

1. Register.
2. Verify account if required.
3. Login.
4. Access protected Control Center.
5. Refresh or re-enter session.
6. Navigate protected pages.
7. Logout.
8. Confirm protected pages no longer accessible.
9. Recover password.
10. Login with the new password.
11. Verify session/security behavior.

---

# 14. Implementation Subphases

## Subphase 2.1 — Authentication Architecture & Policy
- [ ] Review Phase 1 architecture.
- [ ] Select auth provider or implementation.
- [ ] Document session/token approach.
- [ ] Document email verification policy.
- [ ] Document recovery policy.
- [ ] Document MFA scope.
- [ ] Document role/permission foundation.
- [ ] Approve ADRs.

**Evidence:** Reviewed architecture decisions and security policy.

## Subphase 2.2 — Auth Backend Integration
- [ ] Integrate auth provider or implement selected auth service.
- [ ] Configure secure authentication.
- [ ] Configure current-user endpoint.
- [ ] Configure session lifecycle.
- [ ] Configure backend auth middleware.
- [ ] Configure protected endpoints.
- [ ] Add tests.

**Evidence:** Backend authentication tests pass.

## Subphase 2.3 — Registration & Verification
- [ ] Implement registration flow.
- [ ] Implement validation.
- [ ] Implement verification if required.
- [ ] Implement resend flow.
- [ ] Implement rate limiting.
- [ ] Implement error states.
- [ ] Test.

**Evidence:** Registration/verification journey passes.

## Subphase 2.4 — Login & Logout
- [ ] Implement login UI.
- [ ] Implement login service.
- [ ] Implement session handling.
- [ ] Implement logout.
- [ ] Implement protected-route handling.
- [ ] Implement expired-session behavior.
- [ ] Test.

**Evidence:** Login/logout end-to-end journey passes.

## Subphase 2.5 — Password Recovery
- [ ] Implement recovery request.
- [ ] Implement secure email.
- [ ] Implement reset link/token.
- [ ] Implement password reset.
- [ ] Implement session policy after reset.
- [ ] Implement notifications.
- [ ] Test.

**Evidence:** Password recovery end-to-end journey passes.

## Subphase 2.6 — Authorization Foundation
- [ ] Define role concepts.
- [ ] Define permission catalog.
- [ ] Create application-owned schema if needed.
- [ ] Implement permission checks.
- [ ] Protect endpoints.
- [ ] Add tests.

**Evidence:** Permission tests pass.

## Subphase 2.7 — Security Controls
- [ ] Rate limiting.
- [ ] Abuse controls.
- [ ] Security headers.
- [ ] CORS.
- [ ] CSRF where applicable.
- [ ] Secrets scan.
- [ ] Security-event logging.
- [ ] Review sensitive data handling.

**Evidence:** Security checklist and test results.

## Subphase 2.8 — MFA (If Included)
- [ ] Implement enrollment.
- [ ] Implement verification.
- [ ] Implement recovery.
- [ ] Implement rate limits.
- [ ] Implement security notification.
- [ ] Test.

**Evidence:** MFA tests pass or documented deferral approved.

## Subphase 2.9 — QA & Sign-Off
- [ ] Run frontend tests.
- [ ] Run backend tests.
- [ ] Run integration tests.
- [ ] Run end-to-end auth journey.
- [ ] Run security checks.
- [ ] Review logs and errors.
- [ ] Review documentation.
- [ ] Fix critical/high defects.
- [ ] Complete report.

**Evidence:** Phase 2 sign-off report.

---

# 15. Phase 2 Acceptance Criteria

- [ ] Authentication architecture documented and approved.
- [ ] Registration works according to policy.
- [ ] Login works securely.
- [ ] Logout revokes/invalidates session appropriately.
- [ ] Verification flow works if enabled.
- [ ] Password reset works.
- [ ] Session lifecycle is implemented.
- [ ] Protected routes and API endpoints are secured.
- [ ] Server-side authorization checks exist.
- [ ] Role/permission foundation is implemented.
- [ ] Rate limits are implemented for sensitive endpoints.
- [ ] CORS/CSRF/security headers are reviewed and configured.
- [ ] Security events are logged safely.
- [ ] Secrets are not exposed in Git or client code.
- [ ] MFA is implemented or its deferral is documented and approved.
- [ ] Tests pass.
- [ ] Documentation is complete.
- [ ] No critical/high Phase 2 defects remain.

---

# 16. Developer Execution Rules

1. Review the Master Roadmap and Phase 1 completion report.
2. Do not implement Phase 3 features except required auth/authorization foundations.
3. Do not store plaintext passwords or tokens.
4. Never log passwords, tokens, reset links or secrets.
5. Do not rely on frontend-only route hiding for security.
6. Enforce authorization on the server.
7. Use migrations for schema changes.
8. Do not fake authentication or security states.
9. Do not claim MFA, verification or security features are enabled if they are not.
10. Test all sensitive flows.
11. Document architecture deviations.
12. Report changed files, test results, security findings and known issues.
13. Do not begin Phase 3 until Phase 2 is reviewed and approved.

---

# 17. Developer Completion Report Template

```markdown
# Phase 2 Completion Report

## Status
- [ ] Complete
- [ ] Incomplete

## Authentication architecture
- ...

## Implemented features
- ...

## Files changed
- ...

## Database migrations
- ...

## Authentication flows tested
| Flow | Result | Notes |
|---|---|---|
| Registration | | |
| Verification | | |
| Login | | |
| Logout | | |
| Password reset | | |
| Session revoke | | |
| Authorization | | |
| MFA | | |

## Security checks
| Check | Result | Notes |
|---|---|---|
| Rate limiting | | |
| CORS | | |
| CSRF | | |
| Security headers | | |
| Secret scan | | |
| Sensitive logging | | |

## Tests run
- ...

## Issues remaining
- ...

## Deviations
- ...

## Evidence
- ...

## Sign-off recommendation
- [ ] Ready for Phase 3
- [ ] Not ready for Phase 3
```

---

## Phase 2 Definition of Done

Phase 2 is complete only after the authentication, session, recovery and authorization foundation has been implemented and verified against its acceptance criteria.

**Next phase:** Phase 03 — Multi-Tenant SaaS System. Do not begin Phase 3 until Phase 2 sign-off is approved.
