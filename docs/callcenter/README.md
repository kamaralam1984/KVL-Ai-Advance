# Call center guide (Phase 15)

Open **Call center** in the sidebar (`/call-center`).

## Set up (manager / admin)

1. **Setup → Teams:** create a team, add people with a team role and skills (e.g. `hindi, sales`).
2. **Agents set how calls reach them** in the Dialer settings: a bridge phone number, or the browser softphone (provider must have the softphone enabled).
3. **Setup → New queue:** team, routing, required skills, priority, max wait, max callers, overflow queue, greeting, closed message, agent script, business hours, and the phone numbers that ring it. Saving points those numbers' incoming calls at KVL (Twilio Voice URL). Problems (e.g. inactive provider) are shown, not hidden.
4. **Setup → Call handling:** wrap-up time, offer timeout, back-to-available after wrap-up; **recording** (every queue call; per-queue override), **supervisor monitoring**, the **disclosure** callers hear first (required for either), and how long recordings are kept. Check local law before recording or monitoring.
5. **Re-test the Twilio provider** (Telephony) once after updating, so it reports conference and recording support.

## Agent

- Keep the Call center tab open: it renews your presence every 15 s. If it closes, you go offline after ~45 s.
- Choose **Available** to receive calls. An offer shows the queue, caller (CRM name if matched) and a countdown. **Accept** connects the caller to your phone or browser; **Decline** sends it to the next agent.
- During the call: CRM context, the queue script, who is on the line, **Hang up**, **Hold/Resume**, **Mute** (works on your phone too), **Transfer** (blind: queue, agent or number), **Consult** (customer on hold → talk to a colleague or number → *Complete transfer*, *Join all (3-way)* or *Cancel consult*), keypad tones on the softphone, **AI assist** (knowledge-base search, labelled AI — check before you say it). A red *Recording* lamp shows when the call is recorded; a banner shows when a supervisor is listening, whispering or has joined.
- After the call: **wrap-up** — choose an outcome (some need a note or follow-up), notes, optional follow-up. "Do not call me again" marks the contact do-not-contact.
- **Follow-ups** tab: your pending call-backs; **History**: your calls.

## Supervisor

**Supervisor** tab (needs `callcenter.team.view`): agent statuses and time in status, waiting callers with real wait times, active calls with **Listen / Whisper / Barge** (your phone or browser is dialled in; the agent always sees it), today's queue outcomes, provider status, alerts, queue pause/resume, and changing an agent's status with a reason (audited). Refreshed every 3 s; marked stale if not updated for 10 s.

**History:** recorded calls have *Play* (and *Download* with that permission); links expire after 5 minutes and every play is audited.

## Limits (honest)

- Inbound needs a Twilio number, a public HTTPS `PUBLIC_API_BASE_URL`, and the provider active. Not verified with a real call yet.
- Transcription is not built (optional; Phase 16).
