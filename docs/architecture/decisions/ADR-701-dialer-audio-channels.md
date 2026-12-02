# ADR-701: Manual dialer audio channels and live call state

- **Status:** Accepted (owner chose both channels on 2026-11-30); pending owner approval of this record
- **Phase:** 7 (Mobile-Style Dialer)
- **Related:** [ADR-601](ADR-601-telephony-adapter-contract.md), [ADR-603](ADR-603-telephony-event-pipeline.md), [ADR-005](ADR-005-realtime.md)

## Context

Phase 6 can only place test calls that play a recorded message. For a manual dialer, the agent has to actually talk to the customer, so the call needs a real audio path. The spec (§11) also says the app may only show controls that the calling channel really supports, and must never fake call state (§10, rule 9).

## Decision

### Two channels, both placed and controlled by the backend

| Channel                        | How audio flows                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | In-app controls                                                                                              | Needs                                                                                                                                 |
| ------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------- |
| **Phone bridge** (built first) | The provider rings the agent's own phone (`dialer_settings.bridge_phone_e164`). When the agent answers, TwiML `<Dial answerOnBridge>` dials the customer from the caller number.                                                                                                                                                                                                                                                                                                                    | Hang up, check status. Mute, hold and keypad tones are done on the handset; the UI says so.                  | A tested, active provider with the `phone_bridge` capability and the agent's phone number.                                            |
| **Browser softphone** (second) | Twilio Voice SDK in the browser. The SDK only receives a short-lived, outgoing-only access token from `POST /dialer/softphone/token`; the API first records the authorised call (all policy checks run there), then the browser connects through the provider's TwiML App. Our signed voice webhook only connects that exact call: it must be a softphone call still in `created`, for the same user identity, on the same provider, within the connect window. Anything else gets a refusal TwiML. | Mute, keypad tones (DTMF), microphone/speaker choice (only where the browser supports `setSinkId`), hang up. | `POST /telephony/providers/{id}/softphone/enable` (API key + TwiML App), a public HTTPS `PUBLIC_API_BASE_URL`, microphone permission. |

- All call initiation goes through `telephony.service.initiate_call` (Phase 6). Consent, DNC, eligibility, caller-number authorization, rate limits and idempotency are not duplicated in the dialer.
- **Hold is not offered.** True hold needs conference-based calls. The button stays disabled and explains why. Conference calling belongs to the call-center phase (15).
- **Two legs, one call record.** For both channels, the `telephony_calls` row tracks the customer leg (`normalized_status`, `answered_at`, `duration_seconds`). The agent leg is stored separately (`agent_leg_status`). If the agent leg rings or answers, the customer is **not** shown as connected. If the agent never answers, the call is `cancelled`: the customer was never dialled.
- **Timer.** The timer starts only from the provider's `answered_at` for the customer leg and stops at the final `duration_seconds`. Until then the UI shows `--:--` with an explanation.

### Live state: polling (2 s) instead of WebSockets

The WebSocket transport (ADR-005), which ADR-603 deferred to Phase 7/8, is deferred again to **Phase 8**. Until then:

- While a call is active and the tab is visible, the active-call panel polls `GET /dialer/calls/{id}` every 2 s. Config and recent calls poll every 30 s.
- On refresh or reconnect, the UI asks `GET /dialer/active-call` for the authoritative state.
- `POST /dialer/calls/{id}/reconcile` reads the provider directly when webhooks are missing.
- Duplicate and out-of-order events are handled by the Phase 6 pipeline (sequence numbers and monotonic lifecycle rules), so a stale poll response cannot overwrite a newer state.
- The panel shows whether it is live or offline, and when it last synced.

**Why:** human-speed state changes (ringing → answered → ended) are well served by 2 s polling. Phase 8 (AI voice) needs sub-second, bidirectional media and events anyway, and will add the socket layer once, for both features.

## Consequences

- The phone bridge works with no browser audio and no public HTTPS for the browser. It does need public webhooks to follow call state live; without them, "Check status" (reconcile) still gives truthful results.
- The softphone cannot work on plain localhost: the provider has to reach the voice webhook, so `PUBLIC_API_BASE_URL` must be a public HTTPS tunnel. Until an admin enables the softphone on an active provider, the channel shows as unavailable with the reason.
- Each provider adapter must implement `phone_bridge` and/or `provision_softphone` + `access_token` to offer these channels. Only Twilio does today.
