# Campaign Manager (Phase 13)

Sidebar → **Campaign Manager** (`/campaigns`). Architecture: [ADR-1301](../architecture/decisions/ADR-1301-campaigns.md). API: [campaign-endpoints](../api/campaign-endpoints.md).

**Campaigns do not place calls.** The auto-dialer is Phase 14. Monitor pages show "Not available" and "—" (no data) instead of invented numbers.

## Steps (campaign page tabs)

1. **Basics & goals:** name, type, objective, tags, notes, primary goal, success definition, required captured fields (the agent's field keys), outcome categories and the completion condition.
2. **Agent:** pick an agent and an immutable published version. The readiness device shows the voice, knowledge, Testing Lab passes and critical failures from the last validation.
3. **Audience:**
   - Choose CRM filters, or upload a CSV/XLSX with a `phone` column. Uploaded numbers are matched to CRM leads.
   - **Create snapshot** checks eligibility on the server and stores an immutable version. The summary shows eligible, excluded, review, duplicates, suppressed and no-consent counts.
   - Filter the records and download the CSV validation report. Numbers are masked without the contact-details permission, and the CSV is formula-safe.
4. **Schedule:** dates, campaign time zone, contact-local or campaign windows, days, up to 4 windows and blackout dates. The preview shows the 14-day calendar and each time zone's window in campaign time.
5. **Attempts & rules:**
   - Knobs for max attempts (1–5), attempts per day (1–3) and minimum gap (1 h–7 days).
   - Choose the retryable outcomes; some outcomes are never retried.
   - Contact order, campaign priority, optional daily cap, and qualification, handoff, escalation and follow-up rules.
6. **Review & approval:**
   - **Validate** runs the readiness checks. If nothing is blocked, it freezes a version.
   - **Submit for approval** (acknowledge any warnings), then **Approve** or **Reject**. Approval needs `campaigns.approve`, and you cannot approve your own submission unless the policy allows it.
   - Then **Schedule**, **Pause**, **Resume**, **Cancel** and **Archive**.
   - Editing an approved campaign asks first, then withdraws the approval.
7. **Monitor:** the execution status (not available until Phase 14), the activity timeline, Duplicate, and Save as template.

## Fixed safety rules (not configurable)

- Only consent **granted** is eligible; unknown consent is never consent.
- DNC and withdrawn or denied consent always exclude.
- Opt-out on a call ends it and flags DNC (Phase 8).
- The AI always discloses that it is an AI.
- `not_interested`, `wrong_number`, `connected` and `qualified` are never retried.
- Contact hours stay within 08:00–21:00 contact local time.

## Policy tab (owners and admins)

- Approval required (and from which audience size).
- Self-approval.
- Testing Lab evidence: off, warn or block, and its maximum age.
- Unknown time zone: review or exclude.
- Exclude people already in another live campaign.
- Earliest and latest contact time.
