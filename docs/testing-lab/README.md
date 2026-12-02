# AI Call Testing Lab (Phase 12)

Sidebar → **Testing Lab** (`/testing-lab`). Architecture: [ADR-1201](../architecture/decisions/ADR-1201-testing-lab.md). API: [testing-lab-endpoints](../api/testing-lab-endpoints.md).

The lab is a sandbox. It **never** places calls, sends messages or writes CRM data. Every session and export is marked as a test.

## Workflow

1. **New test.** Choose:
   - an agent;
   - a version: an immutable published version, or "Current draft (frozen snapshot)" if you can edit agents;
   - a mode: Text, Voice (push-to-talk) or Scenario-driven;
   - an optional scenario and the model.

   Confirm the safety notice, then launch.

2. **Session console.**
   - **Transcript:** search, filter by speaker, annotate turns. "Play voice" synthesizes an agent turn with the pinned voice profile, when a voice is bound and keys are set.
   - **Caller input:** type a message, or press **Next scripted turn** for scenarios. In voice mode, use **Record caller**; the mic level meter is live.
   - **Inspector tabs:**
     - Session: the snapshot, warnings, capabilities and sandbox guarantees.
     - Knowledge: query, strategy, results with score, snippet and stale flag, and latency.
     - Events: the timeline with durations.
     - Metrics: measured only; "—" means not measured.
     - Evaluation and Notes.
   - **Evaluate** runs rubric `kvl-det-1`. Critical failures (disclosure, claiming to be human, ignoring opt-out) fail the session whatever the score. Reviewers (`testing.review`) can override the result with a reason.
   - **Stop**, **Reset** (the conversation is cleared and the snapshot kept), **Export JSON** (redacted, marked simulation) and **Delete** (owners and admins).
3. **Scenarios.**
   - Fields: persona, caller language and objective, synthetic fixture, scripted caller turns (up to 20), expectations and max turns.
   - Expectation types: must or must-not mention a phrase; hands off; ends on opt-out; admits not knowing; uses knowledge; completes. Each can be marked critical.
   - Each save creates an immutable version. **Activate** requires validation to pass; phone numbers and e-mails are blocked.
4. **Suites.**
   - Pick scenarios and run them against a published agent version. The background worker processes cases, and the run page refreshes every 3 s.
   - Cancel stops queued cases. Transient model errors retry, and the attempt count is shown.
   - CSV and JSON reports are available.
5. **Compare.** Choose two completed runs of a suite. The table shows regressed, improved and unchanged per scenario, plus warnings when the configurations differ.
6. **Settings** (owners and admins): retention days, transcript storage, exports and rubric weights.

## Without provider keys

| Missing key          | Effect                                                                                                                                             |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTHROPIC_API_KEY`  | The platform floors still run (disclosure, opt-out, handoff, knowledge). The agent turn shows "The model is not configured". No reply is invented. |
| `DEEPGRAM_API_KEY`   | Voice input is disabled, with the reason.                                                                                                          |
| `ELEVENLABS_API_KEY` | "Play voice" is hidden, with the reason. A voice profile must also be bound to the agent.                                                          |

The worker (`kb-worker` service) needs `ANTHROPIC_API_KEY` too, so suites get real replies.

## Not covered here (by design)

- Streaming partial transcripts, endpointing and turn detection.
- Barge-in.
- Live telephony audio.

Use a real AI test call (AI Call Machine) for these. The Testing Lab says so in its capabilities.

## Configuration (`.env`)

| Setting                       | Default | Meaning                                                |
| ----------------------------- | ------- | ------------------------------------------------------ |
| `TESTING_ENABLED`             | `true`  | Master switch                                          |
| `TESTING_MAX_TURNS`           | `12`    | Caller turns per session (a scenario may set fewer)    |
| `TESTING_DAILY_SESSION_LIMIT` | `200`   | Sessions per workspace per 24 h (includes suite cases) |
| `TESTING_DAILY_AUDIO_LIMIT`   | `100`   | STT and TTS operations per workspace per 24 h          |
| `TESTING_SUITE_MAX_CASES`     | `50`    | Scenarios per suite                                    |
| `TESTING_CASE_TIMEOUT_S`      | `180`   | Worker lease per case                                  |
| `TESTING_CASE_MAX_ATTEMPTS`   | `2`     | Upper bound on retries for transient model errors      |
