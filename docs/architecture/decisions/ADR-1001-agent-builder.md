# ADR-1001: AI agent builder: configuration, versions and runtime resolution

- **Status:** Proposed (Phase 10.1), pending owner approval
- **Phase:** 10 (AI Personality & Agent Builder)
- **Related:** [ADR-801](ADR-801-voice-engine-architecture.md) (runtime), [ADR-901](ADR-901-knowledge-base-architecture.md) (knowledge)

## Context

Phase 8 AI test calls take ad-hoc fields (instructions, disclosure, voice, model, collections). Phase 10 turns these into named, versioned **agents**. A tenant configures each agent through structured sections, validates it, publishes an immutable version, and the voice runtime uses exactly that version for a call. Tenant text must never override platform policy (spec §4.2, §15).

## Decision

### Data model (tenant-owned, RLS)

| Table               | Purpose                                                                                                                                                                                                                             |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ai_agents`         | Name, description, status (`draft`, `published`, `disabled`, `archived`), **draft configuration** (JSONB), `draft_revision` (optimistic concurrency), last validation report and the revision it was run on, `published_version_id` |
| `ai_agent_versions` | Immutable snapshots: version number, configuration, validation report, change summary, published by/at, `source_version_id` for rollbacks. A database trigger rejects any `UPDATE`, so "immutable" is enforced, not promised        |

- The draft is a single validated document, not one row per field. It is updated only with the matching `draft_revision`; a mismatch returns 409 `agent_revision_conflict`.
- Lifecycle events go to the existing tenant audit log (`agent.*`). There is no separate audit table.
- `voice_sessions` gains `agent_id` and `agent_version_id`. **The session pins the version** resolved when the call is placed; later publishes never change a running or pending call.

### Configuration schema (`app/services/agents/schema.py`, pydantic, size-capped)

Sections follow spec §4:

- `identity`: name, business, role, objective, audience, disclosure. The disclosure is required and must mention AI.
- `instructions`: structured fields such as opening, flow, question strategy, closing, boundaries and fallback, plus one optional `advanced` field (≤ 2,000 chars).
- `personality`: bounded enums (formality, verbosity, energy, directness, empathy) and humour on/off. Each value maps to a fixed, reviewed sentence; free text cannot add styles.
- `language`: primary and allowed languages, limited to the platform list `en`, `hi`, `multi`, plus switching behaviour and per-language greeting/terminology.
- `stages`: ordered, optional, with purpose, questions, completion condition and skippable flag; ≤ 12 stages.
- `goals`: primary/secondary goals, qualification criteria, and data fields (text, number, boolean, date, choice) with required/confirm flags; ≤ 20 fields. Sensitive identifiers (card numbers, passwords, OTPs, government IDs) are blocked by name.
- `knowledge`: collection IDs, ≤ 4 evidence passages, a context budget ≤ the platform cap, and no-answer behaviour.
- `tools`: list of tool keys. **The platform tool registry is empty in Phase 10**, so any entry is a blocking validation error. The UI shows "No tools are available yet".
- `policy`: max duration, silence re-prompts, misunderstanding threshold, allowed/prohibited topics. These are clamped to the Phase 8 `SessionPolicy` platform caps; opt-out always ends the call.
- `handoff`: triggers (caller asks for a person, repeated misunderstanding, prohibited topic) and the message. **Supported action: `end_and_flag`**: the AI says the message, ends the call politely, and records `handoff_requested` on the session and the lead's CRM timeline for a human follow-up. No live transfer exists until Phase 15, and the AI is told never to claim a transfer happened.
- `output`: plain conversational speech only; structured output is not offered.

### Validation (`passed` / `warnings` / `blocked`)

Deterministic server checks, each with a section, a severity and a message:

- **Blocked:** required fields, disclosure, size and limits, languages outside the platform list, unknown tools, collections missing or not visible to the user or archived, stage and field schema errors, sensitive data fields, policy values outside the caps.
- **Warnings:** a few phrase-level conflict heuristics (e.g. the advanced text claims to be human or asks to ignore rules; a goal field duplicated). The UI states that conflict detection is partial.
- Languages are marked _provider-documented; live quality check pending_ until Phase 8 live QA records them as tested.

### Publishing and rollback

- **Publish** requires a validation run on the **current** draft revision with status `passed`, or `warnings` that the user acknowledged. It creates version N+1 with the draft snapshot, the validation report and an automatic change summary (diff of fields against the previous version). The agent becomes `published`.
- **Rollback** publishes an earlier snapshot as a new version N+1 (`source_version_id` = the old one) and resets the draft to it. History is never rewritten.
- **Disable** stops new sessions immediately; calls already pinned to a version finish. **Archive** additionally hides the agent from selection. Delete is allowed only for agents that were never published.

### Runtime resolution (Phase 8 contract)

`resolve(db, tenant_id, agent_id, user_ctx) → ResolvedAgent(version, RuntimeConfig, SessionPolicy, tenant_instructions)`:

1. Agent in tenant, status `published`, and published version present; otherwise `agent_unavailable`.
2. Knowledge scope re-checked: collections that are no longer active or visible are dropped and reported, never silently widened.
3. The structured configuration compiles to the existing runtime pieces:
   - identity, instructions, personality, language, stages, goals, no-answer and handoff rules become **business instructions** text, organised under headings;
   - limits become a `SessionPolicy` (platform caps win);
   - collections become `RuntimeConfig.kb_collection_ids`.

   The platform rules stay first in the system prompt and cannot be overridden.

4. The session stores `agent_id` and `agent_version_id` (pinning).

### Preview (not a call)

`POST /agents/{id}/preview` with a sample caller message (and an optional short history, ≤ 6 turns):

- It returns the assembled instruction structure, the knowledge evidence that would be retrieved (real search, read-only), and a sample reply from the configured Claude model when `ANTHROPIC_API_KEY` is set.
- The reply is labelled as a generated preview, not guaranteed runtime output.
- No tools run, no calls are placed, nothing is written to CRM, and preview text is not stored.

### Permissions

`agents.view` (owner, admin, manager, agent), `agents.manage` (owner, admin, manager: create, edit, validate, preview, disable, archive), `agents.publish` (owner, admin: publish, rollback).

## Consequences

- An agent becomes the normal way to configure an AI call. The ad-hoc test-call fields stay for engineering checks, but an agent ID takes precedence.
- Tools and live handoff are explicit "not yet available" states until the phases that build them.
