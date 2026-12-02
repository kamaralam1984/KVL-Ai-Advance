# ADR-1401: Auto Dialing Engine

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Phase:** 14 (`phase/KVL_AI_CALL_PHASE_14_AUTO_DIALING_ENGINE.md`)

## Context

Phase 13 produces approved, immutable campaign versions and audience snapshots. Phase 14 executes them: it places AI calls through the Phase 6 telephony adapter, runs each call on the Phase 8 voice runtime with the pinned Phase 10 agent version and Phase 11 voice version, and records outcomes. Auto dialing is not permission to call anyone: consent, suppression, contact windows and limits must be enforced at the moment of every dispatch.

## Decisions

1. **Reuse, don't duplicate.**
   - Every attempt is a Phase 6 `telephony_calls` row (`source_type = system`, `channel = ai_voice`) plus a Phase 8 `voice_sessions` row.
   - Provider callbacks stay on the existing signed webhook (`/api/v1/webhooks/telephony/{key}/{provider_id}`) and in `telephony_webhook_events`. The spec's `provider_events` table is therefore not created.
   - The campaign is read only through its approved version, config hash and audience snapshot.
2. **Tables** (migration `0015`, RLS on all):
   - `campaign_execution_runs`: the execution snapshot (mode, route, limits, schedule, attempt policy, agent and voice version), with one live run per campaign enforced by a partial unique index, and an idempotency key.
   - `campaign_execution_jobs`: one per eligible audience record, with lease, priority, attempt count and next eligible time.
   - `call_attempts`: each attempt with its eligibility snapshot, correlation id and retry decision.
   - `execution_event_log`: append-only (UPDATE is rejected by a trigger).
   - `execution_control_requests`.
   - `execution_limits`: per-workspace limits and the workspace emergency stop.
3. **Worker.**
   - The existing worker process (`kb-worker`) runs one dialer tick per loop.
   - `kvl_dialer_live_runs()`, a SECURITY DEFINER function, lists live runs across tenants. Each run is then processed inside its tenant's RLS context.
   - Each tick holds a **per-tenant advisory lock on a dedicated connection**, so concurrent workers cannot overshoot a workspace's limits.
   - Job reservation uses `FOR UPDATE SKIP LOCKED` with a lease. The lease is committed before anything else happens.
4. **Dispatch order (fail closed).**
   - Run-level checks: campaign still approved with the same version and hash; no workspace or platform stop; voice engine keys present; provider active with its circuit closed; agent version resolvable with a voice.
   - Limits: campaign, workspace, provider, platform, rate per minute and the campaign's daily cap.
   - Then the job is claimed and its contact is revalidated **live from the CRM**: consent granted (unknown is never consent), not DNC, not opted out, phone unchanged since the snapshot, eligibility `eligible`, sandbox allowlist, maximum attempts, cooldown, contact-local window, attempts per day, and no active call to the same number.
   - Deferring codes move `next_eligible_at`. All other codes exclude the job with a structured reason.
5. **Idempotent dispatch.**
   - The attempt row is committed before the provider is contacted. The provider call's idempotency key is `dialer:{attempt_id}`.
   - An ambiguous provider result (timeout or outage) becomes `unknown`. It is reconciled with the provider and **never re-sent**.
   - A crashed dispatch is recovered by looking up the call through its idempotency key. If no call exists, the attempt is cancelled and the job requeued, not counted.
   - `unknown` attempts occupy a call slot for 30 minutes (the call may be live). After that the job is marked failed for review.
6. **Outcome mapping.**
   - Provider status (busy, no-answer, failed, invalid number, completed) is combined with the runtime session (never connected, opt-out, handoff, runtime failure) and any Phase 7 disposition.
   - Statuses the provider has not confirmed are never mapped.
   - Runtime safety: an answered call whose AI did not connect within 30 s, or whose AI session ended more than 20 s earlier, is hung up.
7. **Retries are bounded.**
   - Only `no_answer`, `busy` and provider failure can retry, and only if the campaign policy lists them as retryable.
   - Opt-out, answered, technical failure, handoff, invalid number and unknown are never retried.
   - Each decision, with its reason and next eligible time, is persisted on the attempt and revalidated at the next dispatch.
8. **Execution modes.**
   - `sequential`: one call at a time.
   - `parallel`: bounded by the campaign, workspace and provider limits.
   - `sandbox`: sandbox-environment provider plus an approved destination allowlist only.
   - The dry run (`/preview`) never contacts a provider.
   - Live modes require a production provider; sandbox mode requires a sandbox provider (credential separation).
   - No predictive dialing.
9. **Controls.**
   - Pause (let calls finish or hang up), resume (revalidates everything), drain (queued contacts expire), cancel (queued contacts cancelled), campaign emergency stop (always hangs up), and workspace emergency stop.
   - Clearing the workspace stop needs `campaigns.execution.limits`. Runs never resume automatically after an emergency stop.
   - Late callbacks never reopen cancelled, expired or excluded jobs.
10. **Campaign status follows the run** while a run is live (active, paused, completed, cancelled). The Phase 13 pause, resume and cancel actions, and material edits, are refused with `execution_live`.
11. **Phase 8 fix.** AI-voice calls (`channel = ai_voice`) are now treated as direct-leg calls in webhook processing, hangup and reconcile. Previously their callbacks went down the bridge "agent leg" path and could end them as cancelled.

## Consequences

- Real calls need a provider with `media_streams`, `status_callbacks` and `hangup`, a public HTTPS `PUBLIC_API_BASE_URL`, and voice engine keys.
- Without these, the preview and start report the blockers and nothing is dialed.
- Voicemail detection is not used (not verified), so a voicemail is an `answered` outcome.
- Realtime is 3-second polling with an explicit stale state. SSE can replace it without API changes.
- The platform ceiling can be exceeded by up to (number of worker processes − 1) for an instant: the advisory lock is per tenant, not global.

## Rollback

Migration `0015` downgrades cleanly: it drops the tables, functions, trigger and permissions. Phase 13 campaigns keep working. Campaigns left in `active` can be cancelled or archived from Phase 13.
