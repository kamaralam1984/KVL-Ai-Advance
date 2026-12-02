# Dialer Test Plan (Phase 7)

Maps the Phase 7 spec §22 to automated tests. No test uses a real carrier or a real destination. Twilio is emulated with `httpx.MockTransport` (`DialerTwilio` in `apps/api/tests/test_dialer.py`, which extends Phase 6 `FakeTwilio` with API keys, TwiML Apps and child-call lookup). Webhooks are signed exactly as Twilio signs them.

Run:

- `cd apps/api && KVL_TEST_DATABASE_URL=… .venv/bin/pytest -q tests/test_dialer.py`
- `pnpm --filter @kvl/web exec vitest run tests/dialer.test.tsx tests/crm.test.tsx`
- `pnpm --filter @kvl/web test:e2e e2e/dialer.spec.ts` (stack running with `DEV_AUTO_LOGIN=false`)

## Unit

| Spec item                                    | Test                                                                                                                           |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Number parsing, E.164, region awareness      | `test_destination_validation_is_region_aware`                                                                                  |
| Keypad (accessible, reports presses)         | web "keypad buttons are accessible and report presses"                                                                         |
| Follow-up time-zone handling                 | web "converts follow-up wall times in a zone to UTC and back"; API `test_notes_disposition_follow_up` (offset, past, > 1 year) |
| Timer from provider answer, frozen at end    | web "times calls only from the provider's answer and freezes at the final duration"                                            |
| Softphone token (signed, outgoing only)      | `test_access_token_is_signed_outgoing_only_jwt`                                                                                |
| Bridge TwiML escaping, customer-leg callback | `test_dial_twiml_escapes_and_reports_customer_leg`                                                                             |
| CRM history labels for call events           | web "labels manual-call events and links each one to its call record"                                                          |

## Integration (PostgreSQL, app role `kvl_app` under RLS)

| Spec item                                                     | Test                                                                                                                                                        |
| ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Config endpoint, channel availability, safe default selection | `test_config_channels_and_default_selection`                                                                                                                |
| Call initiation through Phase 6, bridge call flow             | `test_phone_bridge_call_tracks_customer_leg`                                                                                                                |
| Agent leg vs customer leg (no false "connected")              | `test_phone_bridge_call_tracks_customer_leg`                                                                                                                |
| Duplicate / unexpected / out-of-order leg events              | `test_phone_bridge_call_tracks_customer_leg` (second child leg ignored)                                                                                     |
| Hangup, cancellation, reconcile from provider                 | `test_bridge_agent_no_answer_cancels_and_hangup_reconcile`                                                                                                  |
| Softphone enable, token, signed voice webhook                 | `test_softphone_enable_token_voice_webhook`                                                                                                                 |
| Eligibility of typed numbers (no consent bypass)              | `test_manual_number_follows_lead_eligibility`                                                                                                               |
| Contact search, context, controlled lead correction           | `test_contact_search_and_lead_correction`                                                                                                                   |
| Notes, disposition, follow-up, audit                          | `test_notes_disposition_follow_up`                                                                                                                          |
| Favorites (private per user)                                  | `test_favorites_are_private_per_user`                                                                                                                       |
| Recent calls: filters, pagination, indicators                 | `test_recent_calls_filters_pagination_and_timeline_reference`                                                                                               |
| CRM timeline references the call (no copy)                    | `test_phone_bridge_call_tracks_customer_leg`, `test_recent_calls_filters_pagination_and_timeline_reference`                                                 |
| Policy, idempotency, rate limits (shared with Phase 6)        | `tests/test_telephony.py`: `test_call_policy_gates`, `test_call_idempotency_ambiguity_and_reconcile`, `test_call_rate_limit_capability_and_circuit_breaker` |

## UI (Vitest + Testing Library)

| Spec item                                             | Test (`tests/dialer.test.tsx`)                                      |
| ----------------------------------------------------- | ------------------------------------------------------------------- |
| Hidden without permission                             | "is hidden from roles without dialer access"                        |
| Keypad, keyboard, paste, backspace, clear, validation | "enters numbers by keypad, keyboard and paste; validates; edits"    |
| Blocked destinations explained, never called          | "explains blocked numbers instead of calling"                       |
| Idempotent call request, truthful live state, hangup  | "places an idempotent call, shows truthful live state and hangs up" |
| Refresh recovers the authoritative call               | "recovers the authoritative active call after a page refresh"       |
| API block reason shown                                | "shows the API's reason when a call is blocked"                     |
| No unusable caller number auto-selected               | "never auto-selects an unusable caller number"                      |

## E2E (Playwright: desktop, tablet, mobile, with axe WCAG 2 A/AA)

`e2e/dialer.spec.ts` covers keypad, keyboard, backspace and clear; region-aware formatting; invalid input; the Call button staying disabled without a working provider (no fake call); bridge-phone validation; favorites; lead lookup with consent gating; and zero axe violations at every viewport.

## Security

| Spec item                                                 | Test                                                                                     |
| --------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Cross-tenant call, contact and config access              | `test_permissions_visibility_and_tenant_isolation`                                       |
| Unauthorized initiation and control (viewer, other agent) | `test_permissions_visibility_and_tenant_isolation` (403 / 404)                           |
| DNC / consent / eligibility                               | `test_manual_number_follows_lead_eligibility`, Phase 6 `test_call_policy_gates`          |
| Caller-number authorization                               | `test_config_channels_and_default_selection`, Phase 6 `test_call_policy_gates`           |
| Voice webhook forgery / replay                            | `test_softphone_enable_token_voice_webhook` (bad signature, wrong identity, reused call) |
| Note privacy (text never in audit)                        | `test_notes_disposition_follow_up`                                                       |
| No phone numbers or note text in CRM timeline             | `test_recent_calls_filters_pagination_and_timeline_reference`                            |

## Reliability

| Spec item                                      | Covered by                                                                                       |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Realtime disconnect / offline                  | Active-call panel shows "Offline: showing the last known state" and resumes polling when visible |
| Page refresh during an active call             | web "recovers the authoritative active call after a page refresh"                                |
| Duplicate and out-of-order events              | Phase 6 pipeline tests plus `test_phone_bridge_call_tracks_customer_leg`                         |
| Provider failure / timeout                     | Phase 6 `test_adapter_error_normalisation`, `test_call_idempotency_ambiguity_and_reconcile`      |
| Unsupported capability (hold, bridge controls) | Controls disabled with a reason (`active-call.tsx`); web live-state test                         |

## Manual QA (needs a Twilio trial account and a public HTTPS tunnel)

1. Set `PUBLIC_API_BASE_URL` to the tunnel, connect and test the provider, activate it, and sync numbers.
2. In dialer settings, save your own verified mobile number as the bridge phone.
3. Call a verified destination through the phone bridge. Check: your phone rings first, the customer status changes only after the customer answers, the timer starts on answer, and hangup works from the app.
4. Enable the softphone on the provider, choose "Browser softphone", allow the microphone, and call. Check mute, keypad tones and device selection.
5. Save a note, an outcome and a callback. Confirm they show on the lead's History with "View call" links.
