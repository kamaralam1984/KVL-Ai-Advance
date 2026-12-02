# ADR-601 — Telephony Provider Adapter Contract

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 06

## Context

KVL AI CALL must work with more than one carrier, and later phases (dialer, AI voice, campaigns) must not depend on any single vendor's SDK or status vocabulary (Phase 6 spec §4–5).

## Decision

1. **One protocol, one adapter per provider.** `app/services/telephony/adapters/base.py` defines `ProviderAdapter` (`validate_credentials`, `get_capabilities`, `list_numbers`, `initiate_call`, `get_call_status`, `find_calls`, `hangup_call`, `verify_webhook`, `parse_webhook`). Core services only call this protocol; no module outside `adapters/` talks to a provider.
2. **Plain HTTP, no vendor SDK.** The Twilio adapter (`adapters/twilio.py`) uses `httpx` against Twilio's documented REST API (2010-04-01). This keeps timeouts, retries and error mapping under our control and lets contract tests inject an `httpx.MockTransport`.
3. **Normalised results.** Adapters return dataclasses (`AccountStatus`, `Capabilities`, `NumberInfo`, `CallInfo`, `WebhookEvent`) and raise `ProviderError` with a fixed `ErrorCode` set (`auth_failed`, `rate_limited`, `timeout`, `unavailable`, `invalid_destination`, …). `timeout` and `unavailable` are **ambiguous** for writes: the provider may or may not have acted.
4. **Explicit capability flags** (`outbound_calls`, `inbound_calls`, `hangup`, `number_listing`, `status_callbacks`, `call_lookup`, `recording_metadata`) are discovered during a connection test and stored on the provider. Features check the flag; nothing assumes support.
5. **Normalised call lifecycle** (`app/services/telephony/lifecycle.py`): `created → queued → initiating → ringing → answered → in_progress → {completed | busy | no_answer | failed | cancelled | rejected}`, plus `unknown`. Transitions are forward-only by rank; terminal states never regress; `unknown` is never success and can resolve to any state. Provider raw status is stored next to the normalised one.
6. **Registry** (`registry.py`) holds each provider's config schema (public vs secret fields, validation patterns) and builds adapters. Adding a provider = adapter + registry entry + contract tests.

## Retries and ambiguity

- Safe reads use bounded retries inside the adapter.
- **Call initiation is never retried automatically.** The call row is committed _before_ the provider request; on an ambiguous error it becomes `unknown / request_ambiguous` and must be **reconciled** (lookup by provider call ID, or by from/to/time window) before anyone retries.
- A per-provider circuit breaker (5 availability failures / 60 s → open 30 s) fails fast during outages. Auth errors don't trip it.

## Consequences

- A second provider is additive. Only Twilio ships in Phase 6. Others (Exotel, Plivo, Vonage, SIP trunks) are planned once a customer needs them.
- Provider-specific behaviour (e.g. Twilio has no webhook timestamp-freshness field; replay protection uses the `CallSid:SequenceNumber` idempotency key) is documented in the adapter.
