# Auto dialer: operator guide (Phase 14)

The auto dialer executes an **approved** campaign: it calls each eligible contact with the campaign's pinned AI agent version and voice, records outcomes, and retries only when the campaign policy allows. Open it from a campaign's **Monitor** tab (**Open execution console**) or go to `/campaigns/{id}/execution`. Workspace limits are under **Campaigns → Dialing limits**.

## Before the first real call

1. **Telephony provider.** A Twilio account set up on the Telephony page, tested and activated. It needs outbound calls, real-time audio (media streams), status callbacks and hang-up; re-test it to refresh the capabilities.
   - Live modes need a **production** provider.
   - Sandbox mode needs a provider added with **sandbox** environment credentials.
2. **Public HTTPS URL.** `PUBLIC_API_BASE_URL` must be reachable by the provider for callbacks and the audio stream. `localhost` works only for dry runs.
3. **Voice engine keys** in `.env` (never in chat): `DEEPGRAM_API_KEY`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`.
4. **An approved AI campaign** whose agent version has a voice profile bound.
5. For sandbox mode, add your own test phone numbers under **Dialing limits → Sandbox test destinations**.

## Running a campaign

1. Choose the provider route, caller number and mode:
   - **sequential:** one call at a time;
   - **parallel:** a bounded number of calls at once;
   - **sandbox:** test numbers only.
2. Set the concurrency and maximum-duration knobs. Concurrency cannot exceed the workspace and provider limits.
3. Click **Dry run (no calls)**. It lists every check, and how many contacts are eligible _right now_ after a live re-check of consent, do-not-contact and phone. Nothing is dialed.
4. Click **Start…**, review any warnings, and confirm that real calls will be placed.
5. The console refreshes every 3 seconds and shows **Stale — not live** if refreshing fails.
   - The meters show real concurrency (campaign, workspace, provider) and dispatches in the last minute.
   - **Waiting** explains why nothing is being dialed: outside contact hours, a limit reached, provider unhealthy, voice engine not ready, and so on.

## Every call, right before it is placed

Consent must be recorded as **granted** (unknown is never consent). The contact must not be on do-not-contact or have opted out. The phone must be unchanged since the snapshot. The call must fall inside the contact's local hours and the schedule, and within the attempt limits, cooldown and per-day limit. Nobody else may be calling that number at the same moment. Sandbox runs only call the allowlist.

## Controls

| Control                      | What happens                                                                                                                  |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| Pause                        | No new calls. Calls in progress finish (or are hung up, if you choose).                                                       |
| Resume                       | Re-checks the approval, agent, provider, voice engine and stops first.                                                        |
| Drain                        | No new calls. Queued contacts expire; the run completes when active calls end.                                                |
| Cancel run                   | No new calls. Queued and retry-pending contacts are cancelled; the campaign becomes cancelled.                                |
| Emergency stop (campaign)    | Pauses immediately and hangs up active calls. Needs a reason.                                                                 |
| Stop all dialing (workspace) | Every live run is paused and active calls are hung up. Only an admin can clear it, and each run must then be resumed by hand. |
| End call / Skip              | End one call in progress, or remove one queued contact.                                                                       |

## Outcomes and retries

- **Outcomes** come from the provider (busy, no answer, failed, invalid number, completed) combined with the AI session (opt-out, asked for a person, technical failure).
- **Retries** are allowed only for _no answer_, _busy_ and _provider failure_, if the campaign lists them as retryable, up to the maximum attempts and after the minimum interval.
- **Never retried:** an opt-out (the lead is also flagged do-not-contact), an answered call, a technical failure, a request for a person, an invalid number, or an **unknown** provider state.
- **Unknown state:** if the provider never confirmed a call, it is reconciled with the provider and never re-sent automatically.
- **Voicemail** detection is not used. A voicemail counts as answered.

## Platform settings (`.env`)

| Variable                          | Default | Meaning                                            |
| --------------------------------- | ------- | -------------------------------------------------- |
| `DIALER_ENABLED`                  | `true`  | `false` blocks all execution                       |
| `DIALER_PLATFORM_STOP`            | `false` | Platform-wide emergency stop                       |
| `DIALER_PLATFORM_MAX_CONCURRENCY` | `20`    | Ceiling over every workspace                       |
| `DIALER_LEASE_S`                  | `120`   | Job reservation lease                              |
| `DIALER_RECONCILE_AFTER_S`        | `180`   | Ask the provider about calls with no status update |

The dialer runs inside the existing worker (`python -m app.cli kb-worker`, the `kb-worker` service). If that worker is down, runs show "Worker last checked … ago" and nothing is dialed.
