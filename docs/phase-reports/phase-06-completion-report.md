# Phase 6 Completion Report: Telephony & Provider Integration

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_06_TELEPHONY_PROVIDER_INTEGRATION.md`
- **Authorization:** the owner instructed (2026-11-30) to run Phases 5 → 8 back to back, and (2026-11-30) to complete Phase 6.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 6.1–6.9 are implemented and verified locally by API, UI and E2E tests.
- [ ] **Manual carrier QA**: needs a real Twilio trial account and a public HTTPS tunnel. See "Pending" below.
- [ ] **Compliance review before production calling** (spec §20). This is a legal/operational sign-off, not code. Production calling stays gated until it is done.
- [ ] GitHub CI run (no remote; the repo has no commits yet).

## Architecture

- [ADR-601](../architecture/decisions/ADR-601-telephony-adapter-contract.md): provider adapter contract, capability flags, normalised errors and ambiguity handling.
- [ADR-602](../architecture/decisions/ADR-602-telephony-credential-encryption.md): Fernet credential encryption with keys kept outside the database, plus rotation.
- [ADR-603](../architecture/decisions/ADR-603-telephony-event-pipeline.md): webhook pipeline, idempotency, dead-lettering, and polling as the realtime strategy.

Code: `apps/api/app/services/telephony/` (adapters/base, adapters/twilio, registry, secrets, lifecycle, circuit, service), `app/api/v1/endpoints/telephony.py`, `app/db/models_telephony.py`, migration `20261130_0005_telephony.py`. Web: `apps/web/features/telephony/*`, routes under `app/(app)/(workspace)/telephony/`.

## Acceptance criteria (spec §25)

| Criterion                                         | Evidence                                                                                      |
| ------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Adapter interface documented and contract-tested  | ADR-601, `test_adapter_contract_success_paths`, `test_adapter_auth_and_account_state`         |
| Provider configuration tenant-scoped              | RLS on all telephony tables, `test_telephony_tenant_isolation`                                |
| Secrets stored securely, never exposed            | ADR-602, `test_provider_lifecycle_and_secret_safety`, `test_secret_key_rotation`, E2E masking |
| Connection test verifies actual connectivity      | E2E against live Twilio with fake credentials → fails, never "Connected"                      |
| Capability discovery                              | Reported by provider during test; "Not verified" until then (UI + E2E)                        |
| Number inventory tenant-scoped, verified          | `test_number_sync_and_management`                                                             |
| Call record and normalised lifecycle              | `test_lifecycle_rules`                                                                        |
| Call initiation: permissions, policy, idempotency | `test_call_policy_gates`, `test_call_idempotency_ambiguity_and_reconcile`                     |
| Consent / DNC / suppression enforced              | `test_call_policy_gates` (`contact_not_eligible`, `dnc_suppressed`)                           |
| Webhook signature validation                      | `test_webhook_signature_and_parsing`, `test_webhooks_signature_dedupe_order_and_replay`       |
| Webhooks idempotent and replay-protected          | `test_webhooks_signature_dedupe_order_and_replay`                                             |
| Out-of-order handling and reconciliation          | same, plus `test_call_idempotency_ambiguity_and_reconcile`                                    |
| Queue failure, dead-letter, recovery              | `test_webhook_bounded_retry_dead_letter_and_recovery`, `test_stuck_events_recovered_by_sweep` |
| Realtime updates tenant-isolated                  | Tenant-scoped polling (ADR-603); web test "Telephony polling"                                 |
| Logs and diagnostics redact sensitive data        | `test_logs_mask_phone_numbers`                                                                |
| RBAC and audit logging                            | `test_call_policy_gates`, `test_provider_audit_history`                                       |
| Cross-tenant security tests                       | `test_telephony_tenant_isolation` (API 404 + raw SQL as `kvl_app`)                            |
| Outage and rate-limit handling                    | `test_call_rate_limit_capability_and_circuit_breaker`, `test_adapter_error_normalisation`     |
| API documentation                                 | `docs/api/telephony-endpoints.md`                                                             |
| UI loading / empty / error / offline states       | Web unit tests + E2E                                                                          |
| Compliance reviewed for production use            | **Pending** (owner/legal), controls listed in `docs/telephony/README.md`                      |
| No fake or simulated provider status              | E2E live failure check; dashboard `test_dashboard_reflects_real_telephony`                    |
| Developer QA report                               | This document                                                                                 |

Full mapping: [telephony test plan](../testing/telephony-test-plan.md).

## Sign-off fixes (this session)

- **Accessibility (WCAG AA):** axe flagged two contrast failures on the provider page.
  - `FormAlert` tints were translucent over the dark shell (3.02:1). It now has an opaque panel underlay (`features/auth/auth-ui.tsx`).
  - The `danger` button used white on `#e5484d` (≈3.9:1). It now uses `danger-ink` (`components/ui/button.tsx`).
- **E2E:** the masked-credential assertion matched two elements (the credential field and the diagnostics check). It now targets the first one (`e2e/telephony.spec.ts`).
- **Dev auto-login (developer convenience, owner request):** `DEV_AUTO_LOGIN=true` opens the app without the sign-in form.
  - The API refuses the flag in staging/production, and the endpoint returns 404 when the flag is off.
  - Files: `app/api/v1/endpoints/dev.py`, `app/core/config.py`, `apps/web/proxy.ts`, `apps/web/lib/auth/routes.ts`, the login page, `docker-compose.yml`, `.env.example`.
  - Tests: `tests/test_dev_login.py` and `tests/proxy.test.ts`.
  - The web healthcheck now accepts a redirect from `/login`.
  - Docs: `docs/development/setup.md`.

## Test results (2026-11-30, local)

| Suite                                        | Result                                                  |
| -------------------------------------------- | ------------------------------------------------------- |
| API `pytest` (PostgreSQL, RLS as `kvl_app`)  | 205 passed                                              |
| API lint / types (`ruff`, `mypy`)            | Clean                                                   |
| Web unit (`vitest`)                          | 95 passed                                               |
| Web `tsc --noEmit`, `eslint`                 | Clean                                                   |
| E2E (Playwright, desktop/tablet/mobile, axe) | 36 passed, 16 skipped (by design per project), 0 failed |

E2E needs `DEV_AUTO_LOGIN=false`, because it registers and signs in through the real flow. If it is re-run many times within an hour, clear `rate_limit_buckets` locally (10 registrations/hour per IP).

## Pending (cannot be automated here)

1. **Manual carrier QA** with a Twilio trial account and a tunnel (`PUBLIC_API_BASE_URL`). Steps: connect → test → activate → sync numbers → test call to a verified number → confirm that the webhook-driven status timeline matches the Twilio console.
2. **Compliance review** (TRAI/DLT/NCPR for India, plus destination rules) before any production calling.
3. ADR-601…603 owner approval.

## Known issues

- Only the Twilio adapter exists. Other carriers (e.g. Exotel, Plivo) can be added against the ADR-601 contract.
- Realtime uses polling (15–30 s, or 4–5 s for active calls), not WebSockets (ADR-603 decision).
