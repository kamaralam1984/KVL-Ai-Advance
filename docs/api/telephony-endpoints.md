# Telephony API (Phase 6)

Base: `/api/v1/tenants/{tenant_id}/telephony`. Every route needs a signed-in session, membership of `{tenant_id}` (the tenant comes from the path and is checked against the session; it is never taken from a request body), the listed permission, and CSRF + trusted origin for writes. Errors use the standard schema `{"error": {"code", "message", "request_id", "details?"}}`. Secrets are never returned.

## Providers

| Method & path                             | Permission                     | Notes                                                                                                                             |
| ----------------------------------------- | ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `GET /provider-types`                     | `telephony.providers.view`     | Supported adapters and their config fields (`secret`, `pattern`, `help`)                                                          |
| `GET /providers`                          | `telephony.providers.view`     | Non-deleted providers                                                                                                             |
| `POST /providers`                         | `telephony.providers.manage`   | `{provider_key, display_name, environment: sandbox\|production, config}`. Status `configured`, **disabled**. Unknown fields → 400 |
| `GET /providers/{id}`                     | `telephony.providers.view`     | `credential_hint` = `••••` + last 4 only                                                                                          |
| `PATCH /providers/{id}`                   | `telephony.providers.manage`   | `{display_name?, environment?}`. Changing environment disables and requires a new test                                            |
| `POST /providers/{id}/test`               | `telephony.providers.test`     | **Live** call to the provider (credentials, account status, capabilities). Rate limit 30/h/user. 45 s client timeout              |
| `POST /providers/{id}/activate`           | `telephony.providers.activate` | Requires `connected` + a passing test within 24 h, else `test_required`                                                           |
| `POST /providers/{id}/disable`            | `telephony.providers.disable`  | Stops calling immediately                                                                                                         |
| `POST /providers/{id}/rotate-credentials` | `telephony.providers.manage`   | `{config}`. Old ciphertext destroyed; provider back to `configured` + disabled                                                    |
| `DELETE /providers/{id}`                  | `telephony.providers.manage`   | Soft-delete, crypto-shreds credentials, deactivates its numbers; call history kept                                                |
| `GET /providers/{id}/capabilities`        | `telephony.providers.view`     | `{verified, capabilities}`                                                                                                        |
| `GET /providers/{id}/diagnostics`         | `telephony.diagnostics.view`   | Health checks, webhook counts (24 h), avg webhook latency, calls by status (24 h), answered rate                                  |
| `GET /providers/{id}/events`              | `telephony.diagnostics.view`   | Last 50 stored webhook events (redacted) with processing status and attempts                                                      |
| `GET /providers/{id}/audit?limit=`        | `telephony.diagnostics.view`   | Audit history for this provider, newest first (≤ 100)                                                                             |
| `POST /webhook-events/{event_id}/replay`  | `telephony.webhooks.replay`    | Re-process an `ignored`/`failed` event (audited). `already_processed` for processed ones                                          |

Provider `status`: `not_configured`, `configured`, `testing`, `connected`, `degraded`, `disconnected`, `disabled`, `error`. Only a successful provider response sets `connected`.

## Numbers

| Method & path                       | Permission                 | Notes                                                                                                                                                                                   |
| ----------------------------------- | -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /numbers?provider_id=`         | `telephony.numbers.view`   | Full E.164 only with `numbers.manage` or `calls.initiate`; others get `+14•••••••00` and `masked: true`                                                                                 |
| `POST /providers/{id}/numbers/sync` | `telephony.numbers.manage` | Pulls the provider's numbers. Ones the provider confirms are `active` and enabled; ones gone from the account become `released` and disabled. Turn off any number that must not be used |
| `GET /numbers/{id}`                 | `telephony.numbers.view`   |                                                                                                                                                                                         |
| `PATCH /numbers/{id}`               | `telephony.numbers.manage` | `{display_label?, purpose?, enabled?}`. Only `active` numbers can be enabled                                                                                                            |

## Calls

| Method & path                                               | Permission                 | Notes                                                                                            |
| ----------------------------------------------------------- | -------------------------- | ------------------------------------------------------------------------------------------------ |
| `POST /calls`                                               | `telephony.calls.initiate` | Test-call foundation. See below. 201 on create; the same `idempotency_key` returns the same call |
| `GET /calls?status=&provider_id=&lead_id=&page=&page_size=` | `telephony.calls.view`     | `status=active` = all non-terminal. `page_size` ≤ 100                                            |
| `GET /calls/{id}`                                           | `telephony.calls.view`     | `{call, events}`. `events[].applied=false` = late/out-of-order, recorded only                    |
| `POST /calls/{id}/hangup`                                   | `telephony.calls.hangup`   | Capability-gated                                                                                 |
| `POST /calls/{id}/reconcile`                                | `telephony.calls.initiate` | Ask the provider for the truth (missing webhooks / ambiguous initiation)                         |

`POST /calls` body: `{provider_id, from_number_id, to? | lead_id?, idempotency_key (8–80 chars, [A-Za-z0-9_.:-])}`.

Checks, in order, before the provider is contacted (blocked attempts are audited as `telephony.call.blocked` and return **422** with a code):

| Code                     | Rule                                                                              |
| ------------------------ | --------------------------------------------------------------------------------- |
| (429) `rate_limited`     | 20 calls/h per user, 200/day per workspace                                        |
| `provider_not_active`    | Provider must be enabled and `connected`/`degraded`                               |
| `capability_unsupported` | Provider must report `outbound_calls`                                             |
| `caller_not_authorized`  | From-number must belong to this tenant + provider, be `active`, enabled, outbound |
| `lead_not_found`         | Lead in this workspace, not archived                                              |
| `contact_not_eligible`   | Lead's `contact_eligibility` must be `eligible` (recorded consent, no DNC)        |
| `invalid_destination`    | Valid E.164; a number cannot call itself                                          |
| `dnc_suppressed`         | A manual number matching a restricted (DNC) lead in this workspace is blocked     |
| `provider_unavailable`   | Circuit breaker open after repeated provider failures                             |

Response: the call. `status` is the provider's answer (e.g. `queued`), **never** `answered` just because the request was accepted. On a provider timeout the call becomes `unknown` with `error_code: timeout` → reconcile before retrying.

Call `status`: `created`, `queued`, `initiating`, `ringing`, `answered`, `in_progress`, `completed`, `busy`, `no_answer`, `failed`, `cancelled`, `rejected`, `unknown`.

## Webhook receiver (public)

`POST /api/v1/webhooks/telephony/{provider_key}/{provider_id}`. No session; authenticity comes from the provider signature (`X-Twilio-Signature`). Form-encoded only, ≤ 64 KB, 1200 requests / 5 min per provider. Returns **204** for stored and duplicate events, **403** for a bad signature, **404** for an unknown provider, **400** for the wrong content type or size. See ADR-603 for processing.

## Operator CLI

```bash
python -m app.cli telephony-process-pending          # recover stuck/failed webhook events (cron: every 5 min)
python -m app.cli telephony-purge-events --days 30   # webhook payload retention (cron: daily)
python -m app.cli telephony-reencrypt-secrets        # after adding a new TELEPHONY_ENCRYPTION_KEYS key
```
