# ADR-005 — Realtime Strategy

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29

## Phase 1 implementation

**No realtime transport is built in Phase 1.** No feature needs it yet. The System Status panel uses visibility-aware HTTP polling of `/api/v1/health|ready|version` every 30 s, plus manual refresh.

## Future direction (to be confirmed when first needed, Phase 4/6)

- **Transport:** WebSockets served by the API at `/api/v1/realtime` (FastAPI/Starlette native). SSE is acceptable for one-way dashboard feeds if it proves simpler behind proxies.
- **Event envelope:**
  ```json
  {
    "type": "call.state_changed",
    "version": 1,
    "id": "evt_…",
    "occurred_at": "2026-…Z",
    "tenant_id": "…",
    "data": {}
  }
  ```
  `type` is dot-namespaced `<domain>.<event>` in past tense (`call.connected`, `campaign.progressed`, `system.health_changed`). Payloads are versioned and additive.
- **Reconnect:** the client uses exponential backoff with jitter (1 s → 30 s cap), resumes with `last_event_id` where supported, and falls back to polling while disconnected. The UI shows a "reconnecting" state and never shows stale data as live.
- **AuthN/AuthZ:** the handshake authenticates the session (Phase 2). Every channel subscription is checked against tenant membership and permissions (Phase 3). The server only emits events for the caller's tenant.
- **Fan-out:** Redis pub/sub between API instances when more than one replica runs.
- **Use cases:** call state (ringing/connected/hold/ended), campaign progress, live transcript fragments (Phase 8/16), system telemetry (Phase 20).

## Consequences

Phase 1 stays simple. The envelope and auth rules are fixed now so later phases don't invent incompatible formats.
