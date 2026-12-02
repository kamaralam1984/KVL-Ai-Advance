# ADR-1701: Workflow Automation

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-02 · **Phase:** 17

## Decisions

1. **Model (migration `0021`, RLS):** `workflows` (editable draft + revision), immutable `workflow_versions` (definition JSON holds the node graph; nodes/edges tables from the spec are folded into it), `workflow_events` (outbox), `workflow_executions`, `workflow_execution_steps`, `workflow_approvals`, `workflow_webhooks`, `workflow_endpoints`, `workflow_schedules`, `user_notifications`.
2. **Events:** producers write to the outbox inside their own transaction, only when a published workflow or a waiting execution listens. CRM changes flow from the single `record_activity` point; calls (`call.ended`), call center, campaigns and intelligence emit their events. Emitting never breaks the producer (savepoint, logged).
3. **Engine:** worker tick per tenant → events to executions (trigger filter; idempotent per version+event), resume waits, schedules (DST-aware, stored UTC + zone), approval expiry, then execution claiming with `SKIP LOCKED` + 5-minute lease. Steps persist before the next starts; a completed action step is never repeated. Retries: retryable errors only, exponential backoff with jitter, 3 attempts → `dead_letter`; ambiguous external results (timeouts) → `needs_attention`, never re-sent automatically. Replay keeps context and history and re-runs action-time checks. Loop protection: workflow-caused events carry depth; depth 3 is ignored and logged. 31-day timeout.
4. **Conditions:** declarative JSON, allowlisted operators, tri-state (`missing` is explicit), explanations stored per step. No code, eval or SQL.
5. **Actions** (allowlist): CRM tag/status/assign/note/next action, call follow-up, re-run call analysis, in-app / email to team members, signed HTTP POST to registered endpoints, campaign pause. They run with the **publisher's** authority, re-checked at run time, through the modules' own services (consent/DNC/permissions untouched). Not offered: single AI-call requests (no approved Phase 14 single-call interface), SMS/WhatsApp to contacts (no consent-enforcing provider), custom code.
6. **Security:** HMAC-signed inbound webhooks (timestamp window, event-id dedupe, token hashed, secret encrypted); outbound https only, SSRF-checked at registration and on every call, no redirects, signed with `X-KVL-Signature`, `Idempotency-Key`; sensitive actions need explicit confirmation at publish; approvals cannot be self-approved for one's own manual run; rejections need a reason; 14 `workflow.*` permissions; everything audited.
7. **Test mode** simulates the draft without side effects (actions described, waits/approvals passed through).
