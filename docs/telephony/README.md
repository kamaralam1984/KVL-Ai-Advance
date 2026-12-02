# Telephony (Phase 6)

Provider-agnostic telephony layer: tenants connect a carrier account, verify it live, sync their numbers and place **test calls**. Provider events flow back through signed webhooks into a normalised call lifecycle. Campaign dialing, AI voice and the call-center workspace build on this in later phases.

- API: [docs/api/telephony-endpoints.md](../api/telephony-endpoints.md)
- Decisions: [ADR-601 adapter contract](../architecture/decisions/ADR-601-telephony-adapter-contract.md) · [ADR-602 credential encryption](../architecture/decisions/ADR-602-telephony-credential-encryption.md) · [ADR-603 event pipeline & realtime](../architecture/decisions/ADR-603-telephony-event-pipeline.md)
- Tests: [docs/testing/telephony-test-plan.md](../testing/telephony-test-plan.md)

## Supported providers

| Provider | Adapter              | Capabilities                                                             |
| -------- | -------------------- | ------------------------------------------------------------------------ |
| Twilio   | `adapters/twilio.py` | outbound, inbound, hangup, number listing, status callbacks, call lookup |

Twilio has no separate sandbox API. "Sandbox" in KVL means **trial or test credentials**: Twilio trial accounts can only call verified numbers. Twilio _test credentials_ can't list numbers or look up calls, so use a trial account for end-to-end checks.

## Setup (user flow)

**Telecom → Providers → Add provider**, a 7-step setup:

1. **Provider**: choose the adapter.
2. **Environment**: sandbox (trial/test credentials) or production. Also a display name.
3. **Credentials**: checked against the adapter's format before continuing. Secret fields are password inputs.
4. **Save securely**: review (secrets shown as `•••• (hidden)`), then save. The provider is stored as _Not tested_ and **disabled**.
5. **Connection test**: a live request to the provider. Only a successful response marks it _Connected_. Failures show the provider's reason (e.g. rejected credentials, suspended account).
6. **Capabilities**: what the provider reported during the test.
7. **Activate**: allowed only after a passing test in the last 24 h.

Then **Sync numbers**: numbers the provider confirms on the account become available for calling. Turn off any you don't want used under **Numbers**. Then use **Calls → Place test call**.

The provider page also shows the webhook URL, diagnostics (credential/test/webhook/circuit checks, 24 h counts, latency), recent webhook events with **Replay**, and the **audit history**. Screens refresh every 15–30 s while the tab is visible, and every 4–5 s for active calls.

## Configuration

| Variable                    | Purpose                                                                                                          |
| --------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `TELEPHONY_ENCRYPTION_KEYS` | Fernet key(s), comma-separated, newest first. **Required** in staging/production. Keep out of git and DB backups |
| `PUBLIC_API_BASE_URL`       | Public base URL providers post webhooks to. Must be `https://` in staging/production. Locally, use a tunnel      |
| `TELEPHONY_HTTP_TIMEOUT_S`  | Provider request timeout (1–60 s, default 10)                                                                    |

Generate a key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

Local webhooks: providers can't reach `localhost`. Run a tunnel (e.g. `cloudflared tunnel --url http://localhost:8000`), set `PUBLIC_API_BASE_URL` to its HTTPS URL, and restart the API. Diagnostics shows a failing _Webhook URL is public HTTPS_ check until you do. The signature is computed over that exact URL.

## Operations

| Task                      | Command / schedule                                                                                           |
| ------------------------- | ------------------------------------------------------------------------------------------------------------ |
| Recover stuck webhooks    | `python -m app.cli telephony-process-pending`, every 5 min (exit code 1 if any failed)                       |
| Webhook payload retention | `python -m app.cli telephony-purge-events --days 30`, daily                                                  |
| Encryption key rotation   | Prepend the new key → deploy → `python -m app.cli telephony-reencrypt-secrets` → remove the old key → deploy |
| Dead-lettered event       | Fix the cause, then **Replay** on the provider page (needs `telephony.webhooks.replay`)                      |
| Call stuck / `unknown`    | **Check status with provider** on the call page (reconcile). Never re-dial blindly                           |

Logs are structured JSON with `request_id`. Secret-named keys are redacted and E.164 numbers are masked (`+91••••••••10`) in messages, extras and exceptions. Useful log events: `webhook_signature_invalid`, `webhook_processing_failed`, `webhook_dead_lettered`, `tenant_audit_event`.

## Security model (summary)

- Tenant isolation: every table is tenant-scoped with PostgreSQL RLS. Webhooks resolve the tenant from the provider UUID in the URL through a SECURITY DEFINER function, never from the payload.
- Credentials: encrypted (ADR-602), never sent to the browser, never logged or audited by value, destroyed on rotation and removal.
- Calling: permission + provider state + capability + number ownership + CRM consent/DNC + rate limits + idempotency, all checked server-side before the provider is contacted.
- Audit (`tenant_audit_events`): provider created/updated/rotated/tested/activated/disabled/deleted, numbers synced/updated, call accepted/ambiguous/failed/blocked/hangup/reconciled, webhook replayed.

## Compliance — required before production calling

This is a technical control set, **not legal advice**. Before enabling production calling for a workspace, the operator must confirm with qualified compliance review:

- **India:** TRAI TCCCPR 2018 (commercial communication, DLT registration of headers/templates and consent where applicable), NCPR/DND scrubbing, and approved number series (e.g. 140/160 series for promotional/transactional voice) as they apply to the provider, number type and calling purpose.
- **Other destinations:** e.g. TCPA / FCC rules and STIR/SHAKEN (US), Ofcom (UK), plus the provider's acceptable-use policy.
- Recording and transcription consent and notice (no recording is stored in Phase 6).
- Retention, access and deletion for call metadata.

KVL enforces in code: no calls without an eligible lead or a manual number, DNC-suppressed numbers blocked, no caller-ID spoofing (only provider-verified numbers owned by the tenant), no SIM-bank routing (only provider APIs), and no consent inferred from imports.
