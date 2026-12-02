# Telephony Test Plan (Phase 6)

Maps the Phase 6 spec §23 to automated tests. No test uses a real carrier or network. Twilio is emulated with `httpx.MockTransport` using Twilio's documented response shapes (`FakeTwilio` in `apps/api/tests/test_telephony.py`). The E2E journey talks to the real Twilio API with **fake** credentials, so the connection test must fail. That proves nothing is marked connected without the carrier.

Run: `cd apps/api && KVL_TEST_DATABASE_URL=… .venv/bin/pytest -q tests/test_telephony.py` · `pnpm --filter @kvl/web exec vitest run tests/telephony.test.tsx` · `pnpm --filter @kvl/web test:e2e e2e/telephony.spec.ts`.

## Unit

| Spec item                       | Test                                                                                   |
| ------------------------------- | -------------------------------------------------------------------------------------- |
| Adapter contract                | `test_adapter_contract_success_paths`, `test_adapter_auth_and_account_state`           |
| Error normalisation / ambiguity | `test_adapter_error_normalisation` (parametrised: 401, 403, 404, 429, 5xx, timeout, …) |
| Status mapping / event parsing  | `test_webhook_signature_and_parsing`                                                   |
| State transitions               | `test_lifecycle_rules`                                                                 |
| Config validation / masking     | `test_provider_lifecycle_and_secret_safety`                                            |
| Destination validation          | `test_call_policy_gates`                                                               |
| Log redaction of phone numbers  | `test_logs_mask_phone_numbers`                                                         |
| Encryption key rotation         | `test_secret_key_rotation`, `test_reencrypt_all_rotates_stored_credentials_per_tenant` |
| Production config guards        | `test_production_requires_encryption_keys`                                             |

## Integration (PostgreSQL, app role `kvl_app` under RLS)

| Spec item                                                 | Test                                                  |
| --------------------------------------------------------- | ----------------------------------------------------- |
| Provider test endpoint / activation gate                  | `test_provider_lifecycle_and_secret_safety`           |
| Number sync, release, enable rules                        | `test_number_sync_and_management`                     |
| Permission + policy + consent/DNC + rate limit            | `test_call_policy_gates`                              |
| Call idempotency, ambiguous initiation, reconcile         | `test_call_idempotency_ambiguity_and_reconcile`       |
| Webhook signature, duplicate, out-of-order, replay        | `test_webhooks_signature_dedupe_order_and_replay`     |
| Processing failure → bounded retry → dead-letter → replay | `test_webhook_bounded_retry_dead_letter_and_recovery` |
| Stuck-event recovery sweep                                | `test_stuck_events_recovered_by_sweep`                |
| Payload retention                                         | `test_webhook_payload_retention_purge`                |
| Audit history                                             | `test_provider_audit_history`                         |
| Hangup (capability gated)                                 | `test_hangup`                                         |
| Dashboard reflects real telephony data                    | `test_dashboard_reflects_real_telephony`              |

## Security

| Spec item                                    | Test                                                                                                                                  |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| Cross-tenant provider / number / call access | `test_telephony_tenant_isolation` (API 404s + raw SQL as `kvl_app` sees no rows)                                                      |
| Webhook spoofing / replay / malformed        | `test_webhooks_signature_dedupe_order_and_replay` (bad signature 403, unknown provider 404, JSON body 400, duplicate not reprocessed) |
| Secret leakage                               | `test_provider_lifecycle_and_secret_safety`, `test_provider_audit_history`, UI wizard test                                            |
| Unauthorised call / replay                   | `test_call_policy_gates`, manager replay → 403                                                                                        |
| Consent / DNC enforcement                    | `test_call_policy_gates` (`contact_not_eligible`, `dnc_suppressed`)                                                                   |
| Rate limiting                                | `test_call_policy_gates`                                                                                                              |

## Reliability

| Spec item                       | Test                                                                    |
| ------------------------------- | ----------------------------------------------------------------------- |
| Provider timeout                | `test_call_idempotency_ambiguity_and_reconcile` (→ `unknown`, no retry) |
| Provider outage / circuit       | `test_call_policy_gates` (`provider_unavailable`)                       |
| Provider rate limit (429)       | `test_adapter_error_normalisation`                                      |
| Queue failure, retry exhaustion | `test_webhook_bounded_retry_dead_letter_and_recovery`                   |
| Duplicate processing            | `test_webhooks_…`, `test_stuck_events_recovered_by_sweep` (idempotent)  |
| Reconciliation                  | `test_call_idempotency_ambiguity_and_reconcile`                         |
| Realtime fallback (polling)     | Web: `Telephony polling (ADR-603)`                                      |

## UI (`apps/web/tests/telephony.test.tsx`, `e2e/telephony.spec.ts`)

| Spec item                                    | Test                                                                              |
| -------------------------------------------- | --------------------------------------------------------------------------------- |
| Add provider wizard, save + mask credentials | "walks the setup wizard…", E2E                                                    |
| Failed test result                           | "requires a passing test before activation…", E2E (live Twilio, fake credentials) |
| Successful test result                       | "enables activation right after a passing test"                                   |
| Capability display / unverified state        | "enables activation…", "shows capabilities as unverified…"                        |
| Audit history                                | "enables activation…", E2E                                                        |
| Disabled / permission states                 | "shows a truthful empty state…", "lets managers view but not change numbers"      |
| Number inventory, call list, call detail     | "Numbers and calls" suite                                                         |
| Empty / error / loading                      | Empty states in unit + E2E. Error/loading via shared `ErrorState`/`Skeleton`      |
| Accessibility                                | E2E axe-core (WCAG 2 A/AA) on list, wizard and provider pages                     |

## Manual QA (needs a real Twilio trial account + public HTTPS tunnel)

Not automatable without a live account. Record evidence in the phase report when done:

1. Connect a trial account → test passes → capabilities shown → activate.
2. Sync numbers → the trial number appears.
3. Place a test call to a verified number → status moves queued → ringing → in progress → completed through real webhooks. Timeline and duration match the Twilio console.
4. Stop the tunnel during a call → call stays non-terminal → restore → **Check status with provider** reconciles it.
5. Rotate the Auth Token in Twilio → test fails → rotate in KVL → test passes.
