# KVL AI CALL — PHASE 07
# MOBILE-STYLE DIALER
**Implementation Specification | Developer Execution Document**

---

## 1. Phase Objective

Build a polished, responsive, mobile-phone-inspired calling interface inside KVL AI CALL. The Dialer is the user's primary manual calling workspace: users can enter a destination, select an authorized telephony resource, initiate a permitted call, manage the active call state, and record useful follow-up information.

This phase uses the telephony foundation delivered in Phase 6. It must not pretend that a call is real unless the provider confirms the relevant state. If the provider is not configured or does not support a capability, the interface must explain this accurately.

**Phase 7 focuses on the manual dialer UX and calling controls.** It does not build the autonomous AI conversation engine (Phase 8), campaign management (Phase 13), predictive/automatic dialing engine (Phase 14), or full call-center workspace (Phase 15).

### Completion principle
Complete every subphase, test, security review, accessibility check, documentation task and sign-off before marking Phase 7 complete.

---

## 2. Design Direction

Design the Dialer as a premium, realistic telecom workstation with a familiar mobile-phone interaction model, integrated into the KVL AI CALL desktop console.

### UX principles
- Functional and purposeful; no decorative fake phone hardware.
- Use a clear keypad, call controls, active-call status and contact information.
- Visually distinguish idle, validating, initiating, ringing, connected, on hold, ending and failed states.
- Restrained visual styling; avoid excessive gradients, glow, glassmorphism and generic AI graphics.
- Animate meaningful transitions only: call-state changes, keypad interactions, incoming/outgoing status and panel transitions.
- Make controls usable with mouse, touch, keyboard and screen readers.
- Support mobile, tablet and desktop layouts.
- Display truthful provider state and call state.

### Layout suggestion
Desktop:
- Left: contact search / recent calls / favorites.
- Center: dialer keypad and destination input.
- Right: selected contact, call context, notes and activity.

Mobile:
- One compact workspace.
- Keypad, call state and controls must be reachable without excessive scrolling.
- Touch targets must be comfortable.
- Avoid small buttons and dense desktop-only tables.

---

## 3. Scope

### Included
- Dialer workspace UI.
- Phone number input and keypad.
- E.164-aware input formatting and validation.
- Country/region selector where needed.
- Provider and authorized caller-resource selector.
- Contact/lead search.
- Contact details and call context.
- Call initiation using Phase 6 APIs.
- Live normalized call-state display.
- Active-call controls, subject to provider capability.
- Mute, hold, keypad/DTMF, speaker selection if supported by the calling channel.
- Hangup.
- Call timer based on reliable call state.
- Call outcome and disposition capture.
- Notes.
- Callback/follow-up metadata.
- Recent calls.
- Favorites/speed dial.
- Contact call history.
- Realtime updates and polling fallback.
- Permission and eligibility checks.
- Error, offline and unsupported-capability states.
- Keyboard accessibility.
- QA, tests, documentation and sign-off.

### Not included
- AI realtime voice engine or AI talking during a call (Phase 8).
- AI caller personality builder (Phase 10).
- Voice design studio (Phase 11).
- AI call testing lab (Phase 12).
- Campaign management (Phase 13).
- Automatic/predictive dialer (Phase 14).
- Full call-center agent workspace and queue management (Phase 15).
- Advanced call intelligence/transcription (Phase 16).
- Workflow automation (Phase 17).
- Advanced analytics (Phase 18).
- Billing (Phase 19).

---

## 4. Architecture

```text
Dialer UI
  |
  +--> Typed Dialer API Client
  |
  v
Backend API
  |
  +--> Auth / RBAC / Tenant Context
  +--> Contact & CRM Lookup
  +--> Contact Eligibility / Suppression Checks
  +--> Telephony Service (Phase 6)
  +--> Call Lifecycle Service
  +--> Call Notes / Disposition Service
  +--> Favorites / Recent Calls
  +--> Realtime Event Gateway
  |
  +--> PostgreSQL
  +--> Redis / Realtime / Queue as already established
  |
  v
Approved Provider / Calling Channel
```

### Rules
- Do not call provider SDKs directly from the frontend.
- All call initiation and call control must go through backend APIs.
- Tenant ID must be derived from authenticated context.
- Provider/caller-resource access must be validated server-side.
- Use Phase 6 normalized call states and events.
- Reuse existing CRM, RBAC, audit and realtime services.
- Do not duplicate Phase 6 telephony logic.

---

## 5. Dialer Workspace

### 5.1 Workspace elements
1. Destination number input.
2. Numeric keypad.
3. Country/region context, when needed.
4. Provider selector.
5. Caller-resource selector.
6. Contact lookup.
7. Contact details panel.
8. Call button.
9. Recent calls.
10. Favorites.
11. Active-call panel.
12. Call controls.
13. Notes and disposition.
14. Follow-up/callback fields.
15. Call status and error display.

### 5.2 Default state
- No active call.
- Dialer number empty.
- Selected provider/resource only if valid and permission-authorized.
- Show provider availability accurately.
- Call action disabled until destination and required configuration are valid.
- No auto-selected production caller ID if selection could cause unintended calls; use a safe, documented default-selection policy.

---

## 6. Keypad & Number Entry

### Keypad
Provide buttons:
- 1
- 2 (ABC)
- 3 (DEF)
- 4 (GHI)
- 5 (JKL)
- 6 (MNO)
- 7 (PQRS)
- 8 (TUV)
- 9 (WXYZ)
- *
- 0 (+)
- #

### Behavior
- Click/tap appends the symbol.
- Keyboard input may append allowed symbols.
- Backspace removes one character.
- Clear resets the input.
- Long-press behavior is optional and must be accessible if implemented.
- Keypresses must not trigger unintended browser shortcuts.
- Support paste.
- Normalize before validation.
- Formatting must not alter the underlying canonical destination unexpectedly.
- Display a clear validation error for malformed input.
- Use E.164 normalization where appropriate, with region context when required.
- Do not assume country code if user context is ambiguous.
- Prevent invalid destinations from reaching provider APIs.

---

## 7. Contact Search & Selection

### Search
- Search by name, phone number, company or other authorized CRM fields.
- Debounce search.
- Paginate server-side where appropriate.
- Respect tenant isolation and field permissions.
- Do not expose sensitive fields without permission.

### Selected contact
Display, when authorized:
- Contact name.
- Company.
- Primary phone.
- Tags.
- Lead status/pipeline.
- Assigned owner.
- Recent activity.
- Contact call history.
- Consent/suppression state summary.

### Rules
- A contact selection may populate the destination only after user confirmation or a documented interaction.
- Contact records do not automatically imply consent.
- Suppression and eligibility must be checked before every call request.
- Avoid showing sensitive contact fields to unauthorized users.

---

## 8. Provider & Caller Resource Selection

### Selector fields
- Provider.
- Provider status.
- Calling resource/number.
- Capability status.
- Environment where relevant.

### Behavior
- Show only resources the user/tenant is authorized to use.
- Disable unusable resources and explain why.
- Do not permit production calls through sandbox configuration or vice versa.
- Revalidate provider and resource status on the backend at call initiation.
- If the provider/resource is unavailable, block initiation with a clear message.
- Avoid silently switching caller resources.

---

## 9. Call Initiation

### User flow
1. Enter or select destination.
2. Select provider and caller resource if required.
3. Search/select contact if applicable.
4. Confirm destination and caller identity.
5. Click Call.
6. Frontend sends idempotent call request.
7. Backend performs validation and policy checks.
8. Provider call request is made.
9. UI displays accepted/initiation status—not connected unless the provider confirms.
10. Realtime event updates the call state.

### Before call initiation
Backend checks must include:
- User authentication.
- Tenant membership.
- `telephony.calls.initiate` permission.
- Provider/resource authorization and status.
- Destination validation.
- Provider capability validation.
- Rate limiting and calling limits.
- Contact eligibility and consent/suppression checks where applicable.
- Opt-out/DNC restrictions.
- Caller resource authorization.
- Idempotency.
- Applicable policy and provider requirements.

### Safety and compliance
- A lead import, contact record or possession of a number does not establish consent.
- Do not bypass DND, opt-out or provider restrictions.
- Do not spoof caller IDs or use unauthorized numbers.
- Production calling requires compliance review for the relevant jurisdiction and provider.
- Do not initiate calls from a test interface to real destinations unless explicitly authorized and protected.

---

## 10. Active Call Screen

Show a focused active-call panel when a call is in progress.

### Information
- Contact/destination.
- Provider and calling resource (permission-aware).
- Call state.
- Call duration, only when based on reliable timing.
- State-change timeline.
- Connection/Realtime status.
- Call notes.
- Call controls.
- Call-ending action.

### State labels
Use Phase 6 normalized lifecycle states, for example:
- `created`
- `queued`
- `initiating`
- `ringing`
- `answered`
- `in_progress`
- `completed`
- `busy`
- `no_answer`
- `failed`
- `cancelled`
- `rejected`
- `unknown`

### Timer
- Timer should start from the reliable provider-confirmed answered/connected timestamp if available.
- If provider timing is unavailable, clearly indicate an estimated or unavailable duration rather than falsely representing it as precise.
- Timer must not continue after terminal state.
- Handle reconnects and page refreshes by querying backend call state.

---

## 11. Call Controls

Implement only controls supported by the provider/calling channel and verified capability flags.

### Mute
- Toggle microphone mute state if supported.
- Show clear enabled/disabled state.
- Handle failure and revert UI to confirmed state.
- Do not claim mute is active until control is confirmed where confirmation is available.

### Hold
- Hold/resume if supported.
- Clearly display on-hold state.
- Prevent unsupported hold action.
- Handle provider failure and state reconciliation.

### DTMF
- In-call keypad for sending tones if supported.
- Validate DTMF symbols.
- Do not expose DTMF controls if unsupported.
- Respect provider restrictions and active call state.

### Speaker / audio device
- Provide device selection only where the frontend calling technology supports it.
- For provider-managed calls without browser audio, do not display meaningless speaker controls.
- Device switching must reflect actual device capabilities.

### Hangup
- Confirmation may be used where appropriate, but ending a call should remain accessible.
- Send hangup request through backend.
- Display ending state.
- Reconcile final provider state.
- Avoid duplicate hangup requests.
- Record the final state accurately.

### Transfer
Transfer is not required in Phase 7 unless a provider capability is already available and a narrowly scoped implementation is approved. Full call-center transfer workflows belong to Phase 15.

---

## 12. Call Notes, Disposition & Follow-up

### Call disposition
Capture after call completion or when the user is permitted to save an outcome:
- Connected / conversation completed.
- No answer.
- Busy.
- Failed.
- Callback requested.
- Not interested.
- Qualified.
- Unqualified.
- Other (with configurable options later).

These options must be tenant-configurable only if a shared configuration system is available; avoid building a large customization engine in Phase 7.

### Notes
- Plain text notes.
- Optional character limit.
- Save/update.
- Timestamp.
- Author.
- Associated call and contact.
- Tenant-scoped access.
- Edit history/audit policy where appropriate.
- Prevent unauthorized access to notes.

### Follow-up
- Optional callback date/time.
- Optional follow-up note.
- Follow-up status.
- Timezone-aware storage and display.
- Validation that follow-up time is meaningful.
- Do not automatically place a callback call in this phase.

---

## 13. Recent Calls

### List fields
- Contact/destination (masked according to permission).
- Direction.
- Status/outcome.
- Date/time.
- Duration (if reliable).
- Provider.
- Caller resource (permission-aware).
- Call owner.
- Associated contact.
- Note/disposition indicator.

### Actions
- View call details.
- View timeline.
- Open contact.
- Add/edit permitted notes.
- Add callback reminder metadata.
- Redial only after fresh policy, permission, provider and eligibility checks.

### Filters
- Date range.
- Status.
- Direction.
- Contact.
- Owner.
- Provider.
- Search.

Use server-side filtering and pagination. Do not allow redial to bypass consent/opt-out or eligibility checks.

---

## 14. Favorites & Speed Dial

### Favorites
- User-scoped favorites.
- Add/remove favorite.
- Optional contact association.
- Display name.
- Destination.
- Sort order.
- Tenant-safe authorization.

### Speed dial
- Optional user-configurable entries.
- Validate destination and permissions.
- Require confirmation before calling.
- No automatic calling.
- Avoid exposing favorites to other users unless explicitly shared and authorized.

---

## 15. Call History & Contact Timeline

Integrate manual calls into the CRM activity timeline, using the existing Phase 5 CRM and Phase 6 call foundation.

### Timeline entry
- Call ID.
- Contact ID, if applicable.
- Date/time.
- Direction.
- Call state/outcome.
- Duration (if reliable).
- Authorized call owner.
- Note.
- Follow-up metadata.

### Requirements
- Do not duplicate call records across modules.
- CRM timeline should reference the call record.
- Tenant isolation.
- Permission-aware visibility.
- Updates must reconcile with the call lifecycle.
- If a contact association is incorrect, provide a controlled correction flow with audit logging.

---

## 16. Realtime & Recovery

### Realtime events
- Call initiation accepted.
- Ringing.
- Answered.
- Connected/in-progress.
- Hold state.
- Mute state (if confirmed).
- Ended.
- Failed.
- Provider status changed.

### Requirements
- Tenant-scoped realtime channels.
- Call ID correlation.
- UI state reconciliation.
- Polling fallback.
- Reconnect handling.
- On refresh, fetch authoritative backend state.
- Prevent stale state from overwriting newer call events.
- Handle duplicate and out-of-order events.
- Show realtime connection status.

---

## 17. Suggested API Endpoints

Use existing Phase 6 endpoints where possible. Add Dialer-specific endpoints only when necessary.

### Dialer
- `GET /api/v1/dialer/config`
- `GET /api/v1/dialer/search-contacts`
- `POST /api/v1/dialer/validate-destination`
- `POST /api/v1/dialer/call` (may delegate to Phase 6 call endpoint)
- `GET /api/v1/dialer/active-call`
- `GET /api/v1/dialer/recent-calls`
- `GET /api/v1/dialer/recent-calls/{call_id}`

### Call control
- `POST /api/v1/telephony/calls/{call_id}/mute` (only if supported)
- `POST /api/v1/telephony/calls/{call_id}/unmute` (only if supported)
- `POST /api/v1/telephony/calls/{call_id}/hold` (only if supported)
- `POST /api/v1/telephony/calls/{call_id}/resume` (only if supported)
- `POST /api/v1/telephony/calls/{call_id}/dtmf` (only if supported)
- `POST /api/v1/telephony/calls/{call_id}/hangup`

### Notes/dispositions
- `POST /api/v1/telephony/calls/{call_id}/notes`
- `PATCH /api/v1/telephony/calls/{call_id}/notes/{note_id}`
- `POST /api/v1/telephony/calls/{call_id}/disposition`
- `POST /api/v1/telephony/calls/{call_id}/follow-up`

### Favorites
- `GET /api/v1/dialer/favorites`
- `POST /api/v1/dialer/favorites`
- `PATCH /api/v1/dialer/favorites/{favorite_id}`
- `DELETE /api/v1/dialer/favorites/{favorite_id}`

### Requirements
- Consistent response format.
- Validation.
- Tenant scope.
- RBAC.
- Rate limiting.
- Idempotency where appropriate.
- Safe error messages.
- Audit logging for sensitive operations.
- Pagination and filtering.

---

## 18. Database Tables (Suggested)

Reuse Phase 6 call records and Phase 5 CRM tables. Do not duplicate call data.

### `dialer_favorites`
- `id` UUID primary key
- `tenant_id` UUID not null
- `user_id` UUID not null
- `contact_id` UUID nullable
- `display_name` varchar
- `destination` varchar
- `sort_order` integer
- timestamps

### `call_notes`
- `id` UUID primary key
- `tenant_id` UUID not null
- `call_id` UUID not null
- `contact_id` UUID nullable
- `author_user_id` UUID not null
- `note_text` text
- timestamps

### `call_dispositions`
- `id` UUID primary key
- `tenant_id` UUID not null
- `call_id` UUID not null
- `contact_id` UUID nullable
- `user_id` UUID not null
- `disposition_code` varchar
- `disposition_note` text nullable
- timestamps

### `call_follow_ups`
- `id` UUID primary key
- `tenant_id` UUID not null
- `call_id` UUID not null
- `contact_id` UUID nullable
- `created_by` UUID not null
- `follow_up_at` timestamptz
- `follow_up_note` text nullable
- `status` varchar
- timestamps

### Design considerations
- Add appropriate indexes and constraints.
- Ensure tenant-scoped uniqueness where applicable.
- Consider existing shared activity timeline tables before creating new tables.
- Apply retention and access controls.
- Avoid unnecessary duplicate destination fields; only store what the use case requires.

---

## 19. Permissions & Audit

Suggested permissions:
- `dialer.view`
- `dialer.use`
- `dialer.search_contacts`
- `dialer.view_recent_calls`
- `dialer.manage_favorites`
- `dialer.add_call_notes`
- `dialer.edit_call_notes`
- `dialer.set_disposition`
- `dialer.create_follow_up`
- `telephony.calls.mute` (if applicable)
- `telephony.calls.hold` (if applicable)
- `telephony.calls.dtmf` (if applicable)
- `telephony.calls.hangup`

Integrate with Phase 2 RBAC and Phase 6 telephony permissions. Do not introduce a separate permission system.

### Audit events
- Call initiation requested.
- Call initiation blocked.
- Call control requested/failed.
- Call ended.
- Call note created/updated.
- Disposition saved.
- Follow-up created/updated.
- Favorite created/updated/deleted.
- Contact association changed.

Audit records must not include secrets or unnecessary sensitive data.

---

## 20. UI Component Structure (Suggested)

```text
app/(dashboard)/dialer/
  page.tsx
  components/
    DialerWorkspace.tsx
    NumberInput.tsx
    DialerKeypad.tsx
    CountrySelector.tsx
    ProviderSelector.tsx
    CallerResourceSelector.tsx
    ContactSearch.tsx
    ContactContextPanel.tsx
    ActiveCallPanel.tsx
    CallStatusIndicator.tsx
    CallControls.tsx
    InCallKeypad.tsx
    CallNotesPanel.tsx
    CallDispositionForm.tsx
    FollowUpForm.tsx
    RecentCallsList.tsx
    FavoritesPanel.tsx
    CallTimeline.tsx
```

Adjust to the existing repository structure.

---

## 21. Backend Structure (Suggested)

```text
backend/
  dialer/
    service.py
    schemas.py
    validation.py
    search.py
    favorites.py
    notes.py
    dispositions.py
    followups.py
    policy.py
    routes.py
    tests/
```

Call control must reuse the existing telephony service and provider adapters from Phase 6.

---

## 22. Testing Plan

### Unit tests
- Number input parsing.
- E.164 normalization.
- Region-aware validation.
- Contact search validation.
- Permission checks.
- Eligibility/suppression checks.
- Favorites validation.
- Notes validation.
- Disposition validation.
- Follow-up timezone handling.
- Call-state UI mapping.
- Timer calculations.
- State reconciliation.

### Integration tests
- Dialer config endpoint.
- Contact search and tenant boundaries.
- Call initiation through Phase 6.
- Provider/resource selection.
- Idempotency.
- Call-state updates.
- Mute/hold/DTMF/hangup capability gating.
- Call notes.
- Disposition.
- Follow-up.
- Favorites.
- Recent call list.
- Contact timeline integration.
- Realtime updates and polling fallback.

### UI tests
- Keypad input.
- Keyboard input.
- Paste.
- Backspace and clear.
- Destination validation.
- Provider/resource selection.
- Call initiation.
- Active-call state.
- Mute/hold controls (mocked provider tests; no fake UI claims).
- Hangup.
- Notes and disposition.
- Follow-up.
- Recent calls.
- Favorites.
- Mobile layout.
- Responsive behavior.
- Accessible controls.
- Empty/error/offline states.

### Security tests
- Cross-tenant contact lookup.
- Cross-tenant call access.
- Unauthorized call initiation.
- Unauthorized call control.
- DNC/opt-out enforcement.
- Consent/eligibility enforcement.
- Caller-resource authorization.
- Rate limits.
- Input validation.
- Note privacy.
- Audit logging.
- Sensitive-data leakage.

### Reliability tests
- Realtime disconnection.
- Page refresh during active call.
- Duplicate events.
- Out-of-order events.
- Provider failure.
- Provider timeout.
- Call state reconciliation.
- Failed call control.
- Browser/device capability unsupported state.

---

## 23. Phase 7 Subphases

### 7.1 — Dialer UX & Architecture
- Review Phase 5 CRM and Phase 6 telephony.
- Design desktop/mobile dialer workspace.
- Define states and interactions.
- Document component architecture.
- Accessibility plan.

**Deliverable:** Approved UX and architecture.

### 7.2 — Keypad & Destination Input
- Keypad.
- Keyboard support.
- Paste.
- Clear/backspace.
- Region-aware validation.
- Canonical destination normalization.

**Deliverable:** Functional validated number-entry system.

### 7.3 — Contact Search & Context
- CRM search.
- Contact selection.
- Contact details.
- Call-history context.
- Eligibility summary.

**Deliverable:** Integrated CRM context.

### 7.4 — Provider & Caller Resource Selection
- Provider selector.
- Number/resource selector.
- Status/capability display.
- Backend validation.

**Deliverable:** Secure provider/resource selection.

### 7.5 — Call Initiation & Active Call UI
- Call request.
- Idempotency.
- Call lifecycle UI.
- Active-call panel.
- Timer.
- Recovery on refresh.

**Deliverable:** Manual calling flow connected to Phase 6.

### 7.6 — Call Controls
- Mute.
- Hold/resume.
- DTMF.
- Hangup.
- Capability-based control availability.

**Deliverable:** Supported, verified active-call controls.

### 7.7 — Notes, Disposition & Follow-up
- Call notes.
- Disposition.
- Follow-up metadata.
- CRM timeline integration.

**Deliverable:** Manual-call documentation and follow-up records.

### 7.8 — Recent Calls & Favorites
- Call list.
- Filtering.
- Pagination.
- Call detail.
- Favorites/speed dial.

**Deliverable:** Efficient manual calling workspace.

### 7.9 — QA, Security, Accessibility & Sign-Off
- Automated tests.
- Security checks.
- Responsive/accessibility audit.
- Realtime/recovery tests.
- Documentation.
- Final sign-off.

**Deliverable:** Phase 7 formally approved.

---

## 24. Acceptance Criteria

Phase 7 is complete only when:

- [ ] Dialer workspace is complete and responsive.
- [ ] Keypad works with mouse, touch and keyboard.
- [ ] Paste, clear and backspace work.
- [ ] Destination validation and normalization are tested.
- [ ] CRM contact search is tenant-safe.
- [ ] Contact details are permission-aware.
- [ ] Provider and caller resource selection are validated.
- [ ] Backend call initiation uses Phase 6.
- [ ] Calling permissions are enforced.
- [ ] Consent, opt-out and suppression checks are enforced where applicable.
- [ ] Call state is based on authoritative provider/backend state.
- [ ] Active-call timer is reliable or clearly qualified.
- [ ] Mute/hold/DTMF controls are capability-gated.
- [ ] Hangup is implemented and reconciled.
- [ ] Notes and dispositions can be saved securely.
- [ ] Follow-up metadata is timezone-aware.
- [ ] Recent call list and filtering work.
- [ ] Favorites are implemented and permission-safe.
- [ ] CRM timeline integration is complete.
- [ ] Realtime updates and polling fallback work.
- [ ] Page refresh/reconnect recovers authoritative call state.
- [ ] Cross-tenant tests pass.
- [ ] Accessibility and responsive checks pass.
- [ ] Provider failure and unsupported capability states are handled.
- [ ] Sensitive data is not leaked.
- [ ] No fake calls or statuses are shown as real.
- [ ] Documentation and QA report are complete.
- [ ] Phase 7 is formally signed off.

---

## 25. Developer Execution Rules

1. Work strictly within Phase 7 scope.
2. Inspect and reuse completed Phase 1–6 modules.
3. Reuse CRM, telephony, tenant, RBAC, realtime, audit and API infrastructure.
4. Do not duplicate call records or telephony provider logic.
5. Implement one subphase at a time.
6. Test each subphase before proceeding.
7. Do not use real production destinations during development without explicit authorization.
8. Use sandbox/test calls where available.
9. Never fake a call, provider status, connection or call timer.
10. Do not bypass consent, opt-out, DNC or applicable regulations.
11. Do not expose provider secrets or sensitive CRM fields.
12. Do not silently switch caller numbers/resources.
13. Do not mark Phase 7 complete until all acceptance criteria are met.

---

## 26. Final Developer Report Template

```text
KVL AI CALL — PHASE 7 REPORT

Subphase:
Status: PASS / FAIL / BLOCKED

Implemented:
- ...

Files changed:
- ...

Database / migrations:
- ...

API:
- ...

Tests executed:
- ...

Test results:
- ...

Security / privacy notes:
- ...

Known issues:
- ...

Evidence:
- ...

Next subphase:
- ...

Approval:
- Pending / Approved
```

---

# END OF PHASE 7 SPECIFICATION
