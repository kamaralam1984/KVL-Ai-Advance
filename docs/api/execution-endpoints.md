# Campaign execution API (Phase 14, auto dialer)

Base path: `/api/v1/tenants/{tenant_id}`. Every route is tenant-scoped (RLS), checks RBAC on the server and is rate-limited. Writes need CSRF and a trusted origin. Controls are recorded in `execution_control_requests` and in the tenant audit log. Provider callbacks use the existing Phase 6 signed webhook (`POST /api/v1/webhooks/telephony/{provider_key}/{provider_id}`); there is no second callback endpoint.

| Method & path | Permission | Notes |
| --- | --- | --- |
| `POST /campaigns/{id}/execution/preview` `{provider_id?, from_number_id?, mode?, max_concurrency?}` | `campaigns.execution.view` | **Dry run, never dials.** Returns `checks[]` (`ok`/`warning`/`blocked`/`info`), version, audience (snapshot counts plus live re-check: `eligible_now`, `excluded_now` by reason code), agent and voice version, route, limits, runtime status, `estimate: null` with a note |
| `POST /campaigns/{id}/execution/start` `{provider_id, from_number_id, mode, max_concurrency, max_duration_hours, idempotency_key, confirm: true, acknowledge_warnings}` | `campaigns.execute` | 201 creates the run and its queue in one transaction; 200 for the same key. Errors: 409 `execution_blocked` (blocked checks in `details.checks`), 400 `execution_warnings_unacknowledged`, `invalid_execution_config`, 409 `execution_no_contacts`, `idempotency_conflict` |
| `GET /campaigns/{id}/execution` | view | Console: campaign, latest run (status, waiting reason, controls available), summary, live usage `[used, cap]` per limit, runtime status, limits, recent runs, `server_time` |
| `GET /campaigns/{id}/execution/summary?run_id=` | view | Contacts and attempts counted separately, with definitions |
| `POST /campaigns/{id}/execution/pause · resume · drain · cancel` `{reason?, active_calls: let_finish \| hang_up}` | `campaigns.execute` | 409 `execution_invalid_transition`, `execution_not_live`; resume revalidates and returns 409 `execution_resume_blocked` with `details.problems` |
| `POST /campaigns/{id}/execution/emergency-stop` `{reason?, confirm: true}` | `campaigns.emergency_stop` | Pauses the run and hangs up active calls (provider permitting) |
| `GET /campaigns/{id}/execution/events?run_id=&level=&before=&limit=` | view | Append-only event log, newest first |
| `GET /campaigns/{id}/execution/limits` | view | Workspace limits plus this run's limit snapshot and deadline |
| `GET /campaigns/{id}/jobs?run_id=&status=&offset=&limit=` | view | `status` may be a job status or `open` / `active` / `final`. Phones masked |
| `GET /campaigns/{id}/jobs/{job_id}` | view | Job plus its attempts |
| `POST /campaigns/{id}/jobs/{job_id}/cancel` | `campaigns.execute` | Only queued or retry-pending jobs (409 `job_not_open`) |
| `GET /campaigns/{id}/attempts?run_id=&status=` | view | `status=active` for in-progress attempts |
| `GET /attempts/{attempt_id}` | view | Includes `retry_decision`, `eligibility` snapshot, `correlation_id`; the call and session ids appear only with telephony / voice view permissions |
| `POST /attempts/{attempt_id}/terminate` | `campaigns.execute` | Provider hangup. 409 `attempt_not_active`, `attempt_not_sent`; 400 `unsupported` |
| `GET /execution/limits` | view | Plus `live_runs` and `bounds`. Sandbox numbers are masked without `crm.leads.contact_details` |
| `PUT /execution/limits` `{version, max_concurrent_calls?, provider_max_concurrency?, dispatch_per_minute?, sandbox_destinations?}` | `campaigns.execution.limits` | Optimistic `version` (400 `limits_conflict`); bounds 1–50 / 1–50 / 1–60; up to 20 E.164 sandbox numbers |
| `POST /execution/emergency-stop` `{reason, confirm: true}` | `campaigns.emergency_stop` | Workspace-wide: pauses every live run and hangs up active calls |
| `POST /execution/emergency-stop/clear` `{confirm: true}` | `campaigns.execution.limits` | Runs stay paused; each must be resumed |
| `GET /execution/providers` | view | Dialer view of each provider: required capabilities, environment, circuit state, usable numbers, problems |

## States

- **Run:** `starting → running ⇄ pausing → paused`, `draining → completed`, `stopping → cancelled`, `needs_attention` (operator action), `failed`.
- **Job:** `queued`, `reserved`, `dispatching`, `provider_pending`, `ringing`, `connected`, `runtime_starting`, `in_call`, `retry_pending`, then a final `completed`, `excluded`, `failed`, `cancelled` or `expired`.
- **Attempt:** `created`, `dispatching`, `provider_pending`, `ringing`, `answered`, `runtime_connecting`, `in_call`, `terminating`, then `completed`, `failed`, `cancelled` or `unknown`.

## Exclusion and waiting codes

`NO_VALID_CONSENT`, `OPTED_OUT`, `DNC_SUPPRESSED`, `INVALID_CONTACT`, `UNKNOWN_TIMEZONE`, `OUTSIDE_CONTACT_WINDOW`, `MAX_ATTEMPTS_REACHED`, `COOLDOWN_ACTIVE`, `DAILY_LIMIT`, `DUPLICATE_ACTIVE_ATTEMPT`, `CAMPAIGN_NOT_APPROVED`, `PROVIDER_LIMIT`, `PROVIDER_UNAVAILABLE`, `TENANT_LIMIT`, `RATE_LIMIT`, `CAMPAIGN_LIMIT`, `CAMPAIGN_DAILY_CAP`, `GLOBAL_LIMIT`, `EMERGENCY_STOP`, `RUNTIME_UNAVAILABLE`, `AGENT_UNAVAILABLE`, `POLICY_BLOCK`, `CONTACT_NOT_ELIGIBLE`, `SCHEDULE_ENDED`.
