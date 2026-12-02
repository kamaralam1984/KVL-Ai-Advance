# ADR-503 — CRM Permissions, Consent & Do-Not-Contact

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 05

## Permissions (tenant scope)

| Permission                                         | owner | admin | manager | agent | viewer |
| -------------------------------------------------- | :---: | :---: | :-----: | :---: | :----: |
| `crm.leads.read`                                   |   ✓   |   ✓   |    ✓    |   ✓   |   ✓    |
| `crm.leads.contact_details` (unmasked phone/email) |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `crm.leads.create`                                 |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `crm.leads.edit_all`                               |   ✓   |   ✓   |    ✓    |       |        |
| `crm.leads.edit_assigned`                          |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `crm.leads.assign`                                 |   ✓   |   ✓   |    ✓    |       |        |
| `crm.leads.archive`                                |   ✓   |   ✓   |    ✓    |       |        |
| `crm.leads.delete` (archived only)                 |   ✓   |   ✓   |         |       |        |
| `crm.leads.import` / `crm.leads.export`            |   ✓   |   ✓   |    ✓    |       |        |
| `crm.notes.write`                                  |   ✓   |   ✓   |    ✓    |   ✓   |        |
| `crm.dnc.manage` (clear DNC, record consent)       |   ✓   |   ✓   |         |       |        |
| `crm.settings.manage` (tags, custom fields)        |   ✓   |   ✓   |         |       |        |

Agents automatically own the leads they create. Viewers see masked contact details (`+91•••••••10`, `a***@domain`). In export files, values are masked unless the user holds `crm.leads.contact_details`.

## Consent and contact eligibility

Consent and DNC are modelled **separately from the pipeline**:

- `consent_status` (`unknown` / `granted` / `denied` / `withdrawn`), with `consent_source` (evidence, required for `granted`), `consent_scope` and `consent_at`. Only `crm.dnc.manage` can change it. Creation and import **never** imply consent.
- `do_not_contact` with `dnc_reason` and `dnc_at`. Anyone who can edit a lead can **set** it. **Clearing** it requires `crm.dnc.manage` plus a reason, and is recorded in the lead history and the tenant audit log.
- `contact_eligibility` is a **database-generated column**:

  | Value        | When                                       |
  | ------------ | ------------------------------------------ |
  | `restricted` | DNC is set, or consent is denied/withdrawn |
  | `eligible`   | Consent is granted                         |
  | `unknown`    | Anything else                              |

  Because the database computes it, the application can never store an inconsistent value.

**Campaign gate (Phase 13/14):** campaign audience selection **must** require `contact_eligibility = 'eligible'` (or a documented lawful basis for `unknown`) and re-check at dial time. Phase 5 provides the data and the filter; enforcement belongs to the dialing phases. Full legal compliance (local telecom/marketing rules, national DNC registries) remains Phase 20 and provider-phase work.
