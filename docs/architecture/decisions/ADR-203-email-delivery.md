# ADR-203 — Email Delivery: Provider-Agnostic SMTP

- **Status:** Proposed — awaiting project-owner review (production provider not yet chosen)
- **Date:** 2026-11-29
- **Phase:** 02

## Context

Verification, password reset and security alerts require reliable email. No provider contract has been chosen yet.

## Decision

- **Transport: standard SMTP** (`app/services/email.py`). Almost every provider (Amazon SES, Postmark, SendGrid, Mailgun, Resend…) offers an SMTP relay, so choosing a provider is a configuration change, not a code change.
- **Local/dev:** Mailpit container (`docker compose`) catches real SMTP deliveries; inbox at `http://localhost:8025`. E2E tests read links from Mailpit's API.
- **Tests:** in-memory `memory` backend.
- **Staging/production:** config validation **requires** `EMAIL_BACKEND=smtp` and `SMTP_SECURITY=starttls|ssl`. Credentials come from the secret store (ADR-006), never git.
- **Owner decision needed:** pick the production provider and set up SPF, DKIM and DMARC for the sending domain.

### Messages

| Template             | Trigger                                                  | Link expiry                |
| -------------------- | -------------------------------------------------------- | -------------------------- |
| `email_verification` | Registration, resend                                     | 24 h, single use           |
| `account_exists`     | Registration attempt with an existing verified email     | — (links to sign-in/reset) |
| `password_reset`     | Reset request                                            | 30 min, single use         |
| `password_changed`   | Password change or reset completed                       | —                          |
| `new_sign_in`        | Sign-in from an IP + device not seen in the last 90 days | —                          |

Templates are plain text + simple HTML in `app/services/email_templates.py`. They contain no passwords or account details beyond the recipient's name.

### Privacy and safety rules

- **Tokens travel in the URL fragment** (`/reset-password#token=…`). Fragments are never sent to servers, so tokens stay out of access logs, proxies and `Referer`. The page reads the token once and removes it from the address bar.
- **No account enumeration:** register, resend and reset always return the same 202 message. A registration attempt for an existing email sends that owner an `account_exists` email instead of revealing it in the response.
- **Sent after the response** (FastAPI background task), so SMTP latency or failure cannot change response timing or content.
- Delivery failures are logged as `email_delivery_failed` with the template and user ID only. The recipient address and link are never logged.
- Rate limits cap resend/reset volume per address and per IP (`docs/security/README.md`).

## Consequences

- No delivery queue or retries yet. A failed send is logged, and the user can request again. A durable outbox and worker belongs with the jobs infrastructure in a later phase.
- Template management is code-reviewed files. A provider template system can be adopted later.
