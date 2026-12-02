# Phase 7 Completion Report: Mobile-Style Dialer

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_07_MOBILE_STYLE_DIALER.md`
- **Authorization:** the owner chose both audio channels on 2026-11-30 (phone bridge first, then browser softphone) and asked on 2026-11-30 to complete the rest of Phase 7.

## Status

- [x] **Complete (automated scope), pending owner review.** Subphases 7.1–7.9 are implemented and verified locally by API, UI and E2E tests.
- [ ] **Manual carrier QA**: needs a Twilio trial account, your own verified mobile and a public HTTPS tunnel. See "Pending" below.
- [ ] **Compliance review before production calling** (inherited from Phase 6 §20).
- [ ] GitHub CI run (no remote; the repo has no commits yet).

## Architecture

- [ADR-701](../architecture/decisions/ADR-701-dialer-audio-channels.md): two audio channels, both placed by the backend through Phase 6.
  - **Phone bridge:** the provider rings your own phone, then dials the customer.
  - **Browser softphone:** Twilio Voice SDK with a short-lived, outgoing-only token and a signed voice webhook that connects only the one call it authorised.
  - **Live state:** 2 s polling while a call is active, with refresh recovery and reconcile. WebSockets are deferred to Phase 8.
- No call data is duplicated. Calls are Phase 6 `telephony_calls` rows; the dialer adds settings, favorites, notes, dispositions and follow-ups (migration `20261130_0006_dialer.py`, RLS on every table).

Code:

- API: `app/services/dialer.py`, `app/api/v1/endpoints/dialer.py`, `app/db/models_dialer.py`; bridge/softphone support in `app/services/telephony/service.py` and `adapters/twilio.py`.
- Web: `apps/web/features/dialer/*`, route `app/(app)/(workspace)/dialer/`.

## Acceptance criteria (spec §24)

| Criterion                                            | Evidence                                                                                                                                                     |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Dialer workspace complete and responsive             | E2E `dialer.spec.ts` on desktop, tablet and mobile                                                                                                           |
| Keypad works with mouse, touch and keyboard          | Web "enters numbers by keypad, keyboard and paste"; E2E keypad on 3 viewports                                                                                |
| Paste, clear, backspace                              | Same tests                                                                                                                                                   |
| Destination validation and normalisation tested      | `test_destination_validation_is_region_aware`; E2E region formatting                                                                                         |
| CRM contact search tenant-safe                       | `test_contact_search_and_lead_correction`, `test_permissions_visibility_and_tenant_isolation`                                                                |
| Contact details permission-aware                     | Masking without `crm.leads.contact_details`; consent gating in E2E ("Use this number" disabled)                                                              |
| Provider and caller resource selection validated     | `test_config_channels_and_default_selection`; web "never auto-selects an unusable caller number"                                                             |
| Backend call initiation uses Phase 6                 | `place_call` → `telephony.service.initiate_call`; `test_phone_bridge_call_tracks_customer_leg`                                                               |
| Calling permissions enforced                         | `test_permissions_visibility_and_tenant_isolation` (viewer 403, other agent's call 404)                                                                      |
| Consent / opt-out / suppression enforced             | `test_manual_number_follows_lead_eligibility`, Phase 6 `test_call_policy_gates`                                                                              |
| Call state from authoritative provider/backend state | Agent leg vs customer leg kept apart; `test_phone_bridge_call_tracks_customer_leg`                                                                           |
| Timer reliable or clearly qualified                  | Starts only at the provider's `answered_at`, frozen at the final duration; web timer test; `--:--` with an explanation before answer                         |
| Mute/hold/DTMF capability-gated                      | Bridge: done on the handset (disabled with a reason). Softphone: in-browser mute/DTMF/devices. Hold: disabled with a reason (needs conference)               |
| Hangup implemented and reconciled                    | `test_bridge_agent_no_answer_cancels_and_hangup_reconcile`; web live-state test                                                                              |
| Notes and dispositions saved securely                | `test_notes_disposition_follow_up` (note text never in audit log)                                                                                            |
| Follow-up metadata timezone-aware                    | API offset/zone validation; web zone ↔ UTC conversion test                                                                                                   |
| Recent call list and filtering                       | `test_recent_calls_filters_pagination_and_timeline_reference`                                                                                                |
| Favorites implemented and permission-safe            | `test_favorites_are_private_per_user`; E2E favorites                                                                                                         |
| CRM timeline integration                             | Timeline entries reference `call_id`, with no copied numbers or note text (`test_recent_calls_…`); lead History labels them and links "View call" (web test) |
| Realtime updates and polling fallback                | 2 s visible-tab polling, live/offline indicator (ADR-701)                                                                                                    |
| Refresh/reconnect recovers authoritative state       | Web "recovers the authoritative active call after a page refresh"                                                                                            |
| Cross-tenant tests                                   | `test_permissions_visibility_and_tenant_isolation`                                                                                                           |
| Accessibility and responsive checks                  | axe WCAG 2 A/AA: zero violations on desktop, tablet and mobile                                                                                               |
| Provider failure / unsupported capability states     | Controls disabled with reasons; API errors shown (web "shows the API's reason when a call is blocked")                                                       |
| Sensitive data not leaked                            | Masked numbers in audit; no note text in audit or timeline; softphone secret never returned                                                                  |
| No fake calls or statuses                            | E2E: Call stays disabled without a working provider; "connected" only after the provider's customer-leg answer                                               |
| Documentation and QA report                          | This report, ADR-701, [API](../api/dialer-endpoints.md), [test plan](../testing/dialer-test-plan.md), [permissions](../security/permissions.md)              |
| Formally signed off                                  | **Pending owner review**                                                                                                                                     |

## Completion work (this session)

- **CRM timeline gap fixed.** Lead History showed raw codes (`call.placed`, `call.ended`, …) and had no way to reach the call.
  - Call events now have labels and details (channel, final status and duration, outcome, callback time) plus a "View call" link (`features/crm/labels.ts`, `lead-profile.tsx`).
  - New web test in `tests/crm.test.tsx`.
- **Stale copy fixed** on the CRM overview, which still said calling "arrives in Phases 6–7".
- **New API test** `test_recent_calls_filters_pagination_and_timeline_reference` covers:
  - pagination and ordering, and the `page_size` cap;
  - filters on lead, direction, provider, status, `q`, date range and invalid owner;
  - note/outcome indicators;
  - CRM timeline entries reference the call and contain no phone number or note text.
- **E2E fix:** the dialer journey created its test lead with a fixed phone number. Desktop, tablet and mobile share one workspace, so tablet and mobile were refused as duplicates and then timed out searching. The test now uses a unique number per run and asserts that lead creation succeeded (`e2e/dialer.spec.ts`).
- **Docs:** ADR-701, `docs/api/dialer-endpoints.md`, `docs/testing/dialer-test-plan.md`, and a dialer section in the permission catalog. The telephony table now shows that managers and agents hold `telephony.calls.initiate`/`hangup` since Phase 7.

## Test results (2026-11-30, local)

| Suite                                        | Result                                                                               |
| -------------------------------------------- | ------------------------------------------------------------------------------------ |
| API `pytest` (PostgreSQL, RLS as `kvl_app`)  | Full suite 217 passed; then `tests/test_dialer.py` 13 passed, including the new test |
| API lint / types (`ruff`, `mypy`)            | Clean                                                                                |
| Web unit (`vitest`)                          | 106 passed                                                                           |
| Web `tsc --noEmit`, `eslint`, Prettier       | Clean                                                                                |
| E2E (Playwright, desktop/tablet/mobile, axe) | 39 passed, 16 skipped (by design per project), 0 failed                              |

The first E2E run had 2 failures (dialer on tablet and mobile), both caused by the duplicate-phone test bug above. After the fix the full suite passed.

## Pending (cannot be automated here)

1. **Manual carrier QA**, following the steps in the [test plan](../testing/dialer-test-plan.md#manual-qa-needs-a-twilio-trial-account-and-a-public-https-tunnel): a bridge call to a verified number, a softphone call over a tunnel, then a note, outcome and callback, checked on the lead's History.
2. **Compliance review** before production calling (TRAI/DLT/NCPR for India, plus destination rules).
3. ADR-701 owner approval.

## Known issues

- **Hold is not available.** It needs conference-based calls (Phase 15).
- **Bridge-mode controls are on the handset.** Mute and keypad tones during a phone-bridge call are done on your phone; the app says so.
- **Twilio only.** It is the only adapter with bridge and softphone support.
- **Polling, not WebSockets.** Live updates poll every 2 s. WebSockets arrive with Phase 8.
