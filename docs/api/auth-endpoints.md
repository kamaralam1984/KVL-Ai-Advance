# Auth, Session & Security Endpoints (`/api/v1`)

Browsers call these through the web app's same-origin proxy (`https://<web>/api/v1/...`). All errors use the standard schema `{"error": {code, message, request_id, details?}}`.

**Conventions.** "Auth" means a valid session cookie is required (otherwise 401 `not_authenticated` or `session_expired`). "CSRF" means the `X-CSRF-Token` header must match the session. Every unsafe method rejects a disallowed browser `Origin` with 403 `origin_not_allowed`.

| Method & path                                                   | Auth                       | CSRF         | Success                             | Notable errors                                                                                  |
| --------------------------------------------------------------- | -------------------------- | ------------ | ----------------------------------- | ----------------------------------------------------------------------------------------------- |
| `POST /auth/register` `{full_name, email, password}`            | –                          | –            | 202 generic message                 | 422 `validation_error` / `weak_password` (`details.problems`), 403 `registration_disabled`, 429 |
| `POST /auth/verify-email` `{token}`                             | –                          | –            | 200                                 | 400 `token_invalid` / `token_expired`, 429                                                      |
| `POST /auth/resend-verification` `{email}`                      | –                          | –            | 202 generic                         | 429                                                                                             |
| `POST /auth/login` `{email, password}`                          | –                          | –            | 200 `Me` + cookies                  | 401 `invalid_credentials`, 403 `email_not_verified` / `account_disabled`, 429                   |
| `POST /auth/logout`                                             | optional                   | if signed in | 204, cookies cleared                | 403 `csrf_failed`                                                                               |
| `GET /auth/me`                                                  | ✓                          | –            | 200 `Me`                            | 401                                                                                             |
| `POST /auth/password-reset/request` `{email}`                   | –                          | –            | 202 generic                         | 429                                                                                             |
| `POST /auth/password-reset/complete` `{token, new_password}`    | –                          | –            | 200, all sessions revoked           | 400 `token_*`, 422 `weak_password` (token stays valid), 429                                     |
| `POST /auth/password/change` `{current_password, new_password}` | ✓                          | ✓            | 200 `Me` + rotated cookies          | 403 `invalid_current_password`, 422, 429                                                        |
| `GET /auth/sessions`                                            | ✓                          | –            | 200 `{sessions[]}` (`current` flag) |                                                                                                 |
| `DELETE /auth/sessions/{id}`                                    | ✓                          | ✓            | 204                                 | 404 (also for other users' sessions)                                                            |
| `POST /auth/sessions/revoke-all`                                | ✓                          | ✓            | 200 `{revoked}` (keeps current)     |                                                                                                 |
| `GET /auth/activity`                                            | ✓                          | –            | 200 own last 20 events              |                                                                                                 |
| `GET /security/events?limit&before&event_type&user_id`          | `security.events.read`     | –            | 200 `{events[], next_before}`       | 403 `forbidden`                                                                                 |
| `GET /authz/roles`                                              | `users.read`               | –            | 200 roles + permissions             | 403                                                                                             |
| `POST /authz/users/{id}/roles` `{role}`                         | `roles.manage`             | ✓            | 200 `{roles, changed}`              | 403 `self_role_change` / `privilege_escalation`, 404                                            |
| `DELETE /authz/users/{id}/roles/{role}`                         | `roles.manage`             | ✓            | 200                                 | 400 `last_owner`, 403, 404                                                                      |
| `POST /authz/users/{id}/sessions/revoke-all`                    | `security.sessions.manage` | ✓            | 200 `{revoked}`                     | 403, 404                                                                                        |

`Me` = `{user: {id, email, full_name, email_verified, created_at}, roles[], permissions[], session: {id, created_at, expires_at, idle_expires_at}, mfa: {available: false, enabled: false}}`.

Mapping to the spec's illustrative table: `sessions/revoke` is implemented as `DELETE /auth/sessions/{id}`; everything else matches. There is no external identity provider, so no provider endpoints conflict (ADR-201).
