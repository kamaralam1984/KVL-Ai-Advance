# Metric Definitions

**Version:** `2026-11-30.1` (returned as `definitions_version` by `/dashboard/overview`; bump on any change).

**Periods** are calendar-aligned in the **workspace time zone** (Settings → General): _Today_ = local midnight → now; _Last 7/30 days_ = local midnight 6/29 days ago → now. **Trend** compares with the immediately preceding window of equal length (Today vs yesterday up to the same time) and is shown as an **absolute change** — never a percentage, which would mislead on small or zero bases.

## Live metrics (real data)

| Key                   | Label               | Definition                                                           | Source                | Period-based       | Who sees it                    |
| --------------------- | ------------------- | -------------------------------------------------------------------- | --------------------- | ------------------ | ------------------------------ |
| `members_active`      | Active members      | Memberships with status `active` right now                           | `tenant_memberships`  | No (point in time) | `tenant.members.read`          |
| `members_joined`      | New members         | Current (non-removed) memberships whose `joined_at` is in the period | `tenant_memberships`  | Yes, with trend    | `tenant.members.read`          |
| `invitations_pending` | Pending invitations | Status `pending` and not expired at query time                       | `tenant_invitations`  | No                 | `tenant.members.invite`        |
| `workspace_activity`  | Workspace activity  | Audited workspace events in the period                               | `tenant_audit_events` | Yes, with trend    | everyone with `dashboard.read` |

Without the listed permission the metric is returned as `status: "restricted"` with no value.

## Not yet available (status `unavailable`)

| Key                   | Label        | Planned definition                             | Phase |
| --------------------- | ------------ | ---------------------------------------------- | ----- |
| `leads_interested`    | Interested   | Calls whose classified outcome is "interested" | 16    |
| `appointments_booked` | Demos booked | Appointments booked from calls                 | 17    |
| `call_cost`           | Call cost    | Provider-billed cost, billing currency, period | 19    |

Connection rate, conversion and campaign progress will only be shown once numerator, denominator and counting rules are defined in their phases.

## Chart

_Workspace activity_: count of `tenant_audit_events` per local **hour** (Today) or **day** (7d/30d), zero-filled, bucketed with `date_trunc(unit, created_at AT TIME ZONE <workspace tz>)`. _Calls_: unavailable until Phase 6.

## Calling metrics (Phase 6)

| Key               | Definition                                                                                                                                                    | Source                        |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------- |
| `calls_initiated` | Outbound call attempts sent to a provider in the period. Attempts blocked by policy (consent, DNC, inactive provider) create no call row and are not counted. | `telephony_calls.created_at`  |
| `calls_connected` | Calls in the period the provider reported as answered (`answered_at` set). Acceptance by the provider (`queued`) is never counted as connected.               | `telephony_calls.answered_at` |
