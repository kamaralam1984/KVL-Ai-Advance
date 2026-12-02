# Testing

| Suite                  | Location                          | Command                                                                                                       | Needs                                                                         |
| ---------------------- | --------------------------------- | ------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| API unit               | `apps/api/tests`                  | `cd apps/api && .venv/bin/pytest -q`                                                                          | nothing (DB tests skip)                                                       |
| API DB + migrations    | `apps/api/tests/test_database.py` | `KVL_TEST_DATABASE_URL=postgresql://kvl:kvl_dev_password@localhost:5440/kvl_ai_call_test .venv/bin/pytest -q` | compose Postgres                                                              |
| Web unit/component     | `apps/web/tests`                  | `pnpm --filter @kvl/web test`                                                                                 | nothing                                                                       |
| E2E / responsive smoke | `apps/web/e2e`                    | `pnpm --filter @kvl/web test:e2e`                                                                             | running stack; `pnpm --filter @kvl/web exec playwright install chromium` once |
| Stack smoke            | `infra/scripts/smoke.sh`          | `infra/scripts/smoke.sh`                                                                                      | running stack                                                                 |

`SCREENSHOT_DIR=/some/dir pnpm --filter @kvl/web test:e2e` also saves full-page screenshots per viewport.

## What is covered (Phase 6 additions)

See **[telephony-test-plan.md](../testing/telephony-test-plan.md)** for the spec-to-test map.

| Layer | Suite                           | Covers                                                                                                                                                                                                                                                            |
| ----- | ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API   | `tests/test_telephony.py` (23)  | Adapter contract + error mapping, lifecycle, secrets + key rotation, provider lifecycle, numbers, call policy/consent/DNC/idempotency/reconcile, webhooks (signature, dedupe, order, replay, retry, dead-letter, sweep, retention), audit, isolation, log masking |
| Web   | `tests/telephony.test.tsx` (12) | Setup wizard + masking, activation gate, capabilities, audit, managers read-only, call form blocking, idempotent retry, unknown/late events, visibility polling                                                                                                   |
| E2E   | `e2e/telephony.spec.ts`         | Wizard → save → live test with fake credentials must fail → activation and calling blocked → cleanup; axe-core                                                                                                                                                    |

## What is covered (Phase 3 additions)

| Layer | Suite                                 | Covers                                                                                                                                                                                |
| ----- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API   | `tests/test_tenant_isolation.py` (22) | **Mandatory gate:** A-vs-B read/update/delete, ID tampering, switch validation, raw-SQL RLS as `kvl_app`, pool context leakage, append-only audit, cache/object/job/channel isolation |
| API   | `tests/test_tenants.py` (20)          | Creation (transactional, slugs, validation, rate limit), settings, archive, switching, sign-in restore                                                                                |
| API   | `tests/test_tenant_roles.py` (12)     | Role catalog drift, 5-role permission matrix, rank/escalation rules, last owner, transfer, invitations, audit                                                                         |
| API   | `tests/test_platform_tenants.py` (1)  | Platform suspend/reactivate, metadata-only access, separation from tenant roles                                                                                                       |
| Web   | `tests/tenants.test.tsx` (11)         | Switcher, wizard, settings tabs per role, invitation accept (signed in/out), rank helpers                                                                                             |
| E2E   | `e2e/tenants.spec.ts`                 | Owner invites → teammate accepts through Mailpit → switcher → isolation → removal → audit                                                                                             |

The `db_session` test fixture connects as the database **owner** so tests can observe state. The application under test always runs as `kvl_app`.

## What is covered (Phase 2 additions)

| Layer | Suite                                                                    | Covers                                                                                                         |
| ----- | ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------- |
| API   | `tests/test_auth_flows.py` (32)                                          | Registration, verification, login, throttling, fixation, sessions, logout, recovery, password change           |
| API   | `tests/test_authorization.py` (7)                                        | Catalog drift, deny-by-default, escalation guards, last owner, admin session revoke, CLI                       |
| API   | `tests/test_security_controls.py` (21)                                   | Trusted proxies, password policy, prod config guards, headers, CORS, origin checks, no secrets in logs         |
| Web   | `tests/auth.test.tsx`, `tests/proxy.test.ts`, `tests/api-client.test.ts` | Forms and validation, single-use token handling, open-redirect guard, CSP nonce and auth redirect, CSRF header |
| E2E   | `e2e/auth.spec.ts`                                                       | The full spec §13.7 journey with real email through Mailpit, plus the expired-session redirect                 |

Auth tests need PostgreSQL (`KVL_TEST_DATABASE_URL`); they truncate auth tables before each test. E2E runs a `setup` project first: it registers and verifies a user through Mailpit, then reuses the signed-in session for the UI smoke tests. If you rerun E2E many times within an hour, the per-IP registration limit (10/hour) can trip. Clear `rate_limit_buckets` locally.

## What is covered (Phase 1)

**API:** health/version contracts; readiness with DB down (503, safe detail) and up (200, revision); no credential leakage from any endpoint; error schema for 404/422/AppError/unhandled 500; request ID generation, reuse and rejection of malformed IDs; CORS allow/deny; config validation (required URL, PostgreSQL only, env enum, staging/production CORS rules, docs disabled in production, secret masking); log redaction and JSON structure; migrations up/down/up on a clean DB; ORM ↔ migration drift.

**Web:** shell and all 15 sidebar modules; current-page and planned-phase labelling; skip link and main landmark; mobile drawer open/close; disabled header controls with reasons; live status (online/degraded/offline); no sample metrics; call controls disabled with reasons; dial pad input; session events and manual refresh; API client (URL, 503 handling, error schema, network/timeout/contract errors); env validation; primitives (button, input, toggle, tabs keyboard nav, dialog, status LED pulse rules, empty/error/loading/skeleton, table, toast with reduced motion).

**E2E (desktop 1600px, tablet 900px, Pixel 7):** redirect to Control Center; browser → API → DB round trip; no horizontal overflow; navigation to a planned module (drawer on small screens); keyboard skip link; 404; design-system page.

## Rules

- Do not mark checks green when tests were skipped. DB tests skip **with a visible reason** if `KVL_TEST_DATABASE_URL` is unset; CI always sets it.
- New features ship with tests in the same PR.
