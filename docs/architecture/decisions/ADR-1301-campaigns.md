# ADR-1301: Campaign Management

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Phase:** 13 (`phase/KVL_AI_CALL_PHASE_13_CAMPAIGN_MANAGEMENT.md`)

## Context

Campaigns define who to contact, why, with which approved agent, and under which rules and schedule. The dialer that executes them is Phase 14, so **Phase 13 must never place calls** and must not show execution metrics.

## Decisions

1. **Editable configuration plus immutable versions.**
   - `campaigns.configuration` is a strict, bounded JSON document holding goals, outcomes, agent binding, audience source, schedule, attempt policy and rules. It is edited with an optimistic `revision`.
   - **Validate** runs the readiness checks. If nothing is blocked, it freezes an immutable `campaign_versions` row containing the configuration, agent binding snapshot, policy version, audience snapshot id and a SHA-256 `config_hash`.
2. **State machine only.**
   - `transition()` implements the spec's transitions. `active` and `completed` are reserved for Phase 14.
   - A generic PATCH never changes the status.
   - Every transition writes `campaign_activity` and a tenant audit event.
   - Cancelling and archiving drafts is allowed, as a convenience.
3. **Approval.**
   - Approval applies to the current version. Its `config_hash` must still match, otherwise re-validation is required.
   - Self-approval is refused unless the policy allows it.
   - Rejecting needs a comment.
   - If the policy does not require approval, an `auto_approved` record is written.
   - Any material change to an approved, pending, scheduled or paused campaign needs an explicit `confirm_invalidate`. It then writes an `invalidated` approval record and returns the campaign to draft. Description-only edits are not material.
4. **Audience snapshots** (immutable: a trigger rejects UPDATE on snapshots and records).
   - Sources:
     - CRM filters, reusing Phase 5 `filtered_query`;
     - explicit lead ids;
     - a CSV/XLSX file, matched to existing CRM leads by phone. Unmatched rows are excluded as `not_in_crm`, so consent and ownership stay in the CRM.
   - Eligibility is computed on the server:
     - **Excluded:** archived; no or invalid phone; DNC; consent withdrawn or denied; **consent unknown** (never treated as consent); suppression tag; duplicate phone; already in another live campaign (policy).
     - **Time zone:** taken from the phone number with libphonenumber, using only single-zone results. An unknown zone becomes `review` or `excluded` according to policy, never a guess.
   - Only `phone_e164`, first name, time zone, consent status and priority are copied (needed by Phase 14).
   - Refreshing creates a new version, records the change summary, and invalidates approval.
5. **Schedule and attempt policy are stored, not executed.**
   - **Contact windows:** checked against the platform bounds (08:00–21:00 contact local time) and the workspace's narrower hours.
   - **Schedule preview:** a calendar and the per-time-zone window translation. No volume or completion estimates.
   - **Attempt policy:** maximum 5 attempts, 3 per day, a minimum gap. `not_interested`, `wrong_number`, `connected` and `qualified` are never retried.
6. **Readiness integrates Phases 8–12.**
   - The agent and its immutable version must be published and enabled.
   - AI campaign types need a pinned voice profile, resolved by the Phase 11 resolver.
   - Knowledge collections are checked for availability (Phase 9).
   - Voice engine keys are checked (Phase 8, warning).
   - The agent version must capture the campaign's required fields.
   - Testing Lab evidence (Phase 12) is checked per policy (`off`, `warn` or `block`) against an age window: failed critical evaluations, critical suite failures, or no passing evidence.
7. **Phase 14 contract.**
   - `GET /campaigns/{id}/execution-contract` returns the approved version, config hash, agent version, audience snapshot id (eligible only), schedule, attempt policy, rules and outcomes.
   - `execution-status` returns `available: false` with the reason.
8. **Templates** keep goals, filters, schedule and policies. Lead lists are stripped and no contact data is kept. Applying a template creates a draft.
9. **Policy** (`campaign_settings`, versioned):
   - approval required (plus an optional minimum audience size);
   - self-approval;
   - test evidence mode and age;
   - unknown time zone handling;
   - overlap exclusion;
   - contact hours.

## Consequences

- Phase 14 reads only approved versions and eligible snapshot records. It does not re-interpret the CRM.
- Changing the workspace policy flags existing snapshots as outdated (warning) until they are refreshed.

## Rollback

Migration `0014` downgrades cleanly: it drops the tables, triggers and permissions. No other module depends on campaigns yet.
