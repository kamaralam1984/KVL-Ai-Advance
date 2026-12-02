# ADR-603 — Telephony Event Pipeline & Realtime Delivery

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 06

## Context

Providers report call progress through webhooks. The spec (§12, §16, §18) requires signature verification, idempotency, replay protection, out-of-order safety, non-blocking handlers, a retryable failure store and tenant-isolated realtime updates, with polling as fallback. The stack has no Redis or job queue yet (ADR-003/005).

## Decision

### Ingestion (synchronous, cheap)

`POST /api/v1/webhooks/telephony/{provider_key}/{provider_id}`:

1. Body ≤ 64 KB, `application/x-www-form-urlencoded`, per-provider rate limit (1200 / 5 min).
2. Tenant resolved by the `kvl_telephony_provider_tenant()` SECURITY DEFINER function from the **unguessable provider UUID in the URL**, never from the payload. Then the RLS context is set.
3. Signature verified with that tenant's decrypted credential **before** the payload is trusted (Twilio: HMAC-SHA1 over URL + sorted params, constant-time compare). Bad signature: 403, nothing stored.
4. Parsed, redacted (phone numbers masked, allow-listed keys only) and stored in `telephony_webhook_events` with a unique `(provider_id, provider_event_id)`. A duplicate returns 204 and is not reprocessed.
5. Response 204. Processing is scheduled after the response.

### Processing (asynchronous, idempotent)

- FastAPI `BackgroundTasks` runs `process_with_retry`: up to **3 attempts** with backoff (0.5 s, 2 s). Processing only updates internal state and never contacts the provider, so a retry can't place or duplicate a call.
- Lifecycle rules make late or out-of-order events harmless: they're recorded in `telephony_call_events` with `applied=false`.
- After the attempts run out, the event stays `failed` with a safe message ("Retries exhausted; held for review"). That is the **dead-letter** state. Diagnostics flag it.
- **Recovery:** admins with `telephony.webhooks.replay` can replay from the provider page (audited). Operators run `python -m app.cli telephony-process-pending` (cron, e.g. every 5 min) to pick up events stuck in `received` (e.g. the process died after storing) or `failed` with attempts left. Dead-lettered events are left for human replay.
- **Missing events:** `POST …/calls/{id}/reconcile` asks the provider for the truth.
- **Retention:** `python -m app.cli telephony-purge-events --days 30` (daily cron) deletes stored webhook envelopes past the window. Call records and their normalised timeline stay.

### Realtime

Phase 6 uses **visibility-aware polling** as the delivery mechanism. ADR-005 lists polling as the required fallback, and the Control Center already polls. Telephony screens refresh on actions and on an interval while visible. Every poll is an authenticated, tenant-scoped API call, so isolation is the same as the REST API.

The WebSocket transport in ADR-005 is deferred to **Phase 7/8**, where live call control (dialer, AI voice) needs sub-second updates. The event types emitted into `telephony_call_events` (`call.created`, `call.ringing`, `call.answered`, `call.completed`, `call.failed`, `call.cancelled`) already match the ADR-005 envelope `type` naming, so the socket layer can publish them without a schema change.

## Consequences

- Without a separate worker, an API process crash between storing and processing leaves events `received`. The sweep recovers them. A real queue (Redis/RQ or similar) replaces `BackgroundTasks` when the dialer arrives (Phase 14) and volume justifies it; the `process_webhook_event` function stays the unit of work.
- The circuit breaker is per-process and resets on restart. That's acceptable at the current single-instance scale.
