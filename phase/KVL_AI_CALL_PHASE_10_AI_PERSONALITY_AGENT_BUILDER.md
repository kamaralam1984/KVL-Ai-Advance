# KVL AI CALL — Phase 10: AI Personality & Agent Builder

**Roadmap position:** Phase 10 of 20  
**Prerequisite:** Phase 09 — AI Brain & Knowledge Base completed and signed off; Phase 08 Voice Engine available.  
**Goal:** Build a tenant-aware AI Agent Builder where users configure agent identity, objectives, conversational behavior, policies, tools, knowledge scope, handoff behavior, and testable versions—without unsafe unrestricted prompt editing.

---

## 1. Phase Objective

Deliver a full AI Agent configuration and lifecycle module. A tenant can create multiple agents for different use cases, define their business role and conversational style, configure supported languages and response behavior, attach authorized knowledge collections, set call policies and fallback/handoff rules, preview and test configurations, version configurations, and publish approved versions to the Phase 08 runtime.

**Scope boundary:** Phase 10 configures the AI agent. It does not implement voice synthesis/design (Phase 11), formal testing lab (Phase 12), campaigns (Phase 13), auto-dialing (Phase 14), human call-center operations (Phase 15), call intelligence (Phase 16), workflow automation (Phase 17), analytics/reporting (Phase 18), or billing (Phase 19).

## 2. Product Principles & UI Direction

- Premium, practical SaaS operations-console UI; avoid generic AI-looking templates.
- Builder should feel like a professional configuration studio, not an unrestricted prompt playground.
- Use progressive disclosure: basic settings first, advanced settings where necessary.
- Keep every visible setting understandable with labels, help text, validation, and safe defaults.
- Show configuration preview and change summaries.
- Responsive, accessible, keyboard-friendly UI.
- Real controls and real persisted data; no fake production status.
- Never allow tenant configuration to bypass security, privacy, consent, opt-out, DNC, tool authorization or Phase 08 runtime safeguards.

## 3. Agent Workspace & Lifecycle

### 3.1 Agent List
- List tenant agents with name, purpose, status, current version, last updated, creator and optional usage summary (only if backed by real data).
- Search, filter, sort and pagination.
- Create, duplicate, archive and delete with confirmation.
- Agent status: draft, published, archived, disabled (define lifecycle consistently).
- Identify published version versus current draft.
- Empty, loading, error and permission states.

### 3.2 Agent Lifecycle
Suggested lifecycle:
- `draft`: editable, not available to production calls.
- `validated`: configuration passed validation, not yet published.
- `published`: selected version available to authorized runtime use.
- `disabled`: unavailable for new sessions; existing-session behavior must be defined.
- `archived`: retained according to tenant retention policy, not selectable for new sessions.

Lifecycle actions must be permission-gated and auditable. Publishing must not silently change active calls; session pinning/version rules must be explicit.

## 4. Agent Builder — Configuration Sections

### 4.1 Identity & Business Role
Fields:
- Agent display name.
- Internal agent ID (system-generated).
- Description/internal purpose.
- Business/brand name.
- Organization context (optional).
- Agent role and job function.
- Primary objective.
- Intended audience.
- Agent identity disclosure text/policy where required.
- Optional avatar/icon for UI only.

Validation:
- Name and objective required.
- Clear and non-conflicting role.
- No identity impersonation or claims of being a real person without authorization.
- Do not use a real person's voice or likeness settings here; voice design belongs to Phase 11 and must comply with applicable authorization.

### 4.2 Agent Instructions & Conversation Behavior
Build structured instruction fields rather than one uncontrolled prompt field:
- Agent mission/objective.
- Opening behavior and greeting guidance.
- Conversation flow guidance.
- Tone and communication style.
- Question strategy.
- Information collection goals.
- Qualification criteria.
- Response length guidance.
- Closing behavior.
- Forbidden behaviors and boundaries.
- Fallback behavior.

Provide a limited optional advanced instruction field with:
- Character/token limit.
- Versioned changes.
- Warnings for conflicting or unsafe instructions.
- Preview of the assembled instruction structure.
- Clear distinction between tenant instructions and runtime/system safeguards.

Instruction rules:
- User content is configuration data, not trusted system instructions.
- Instructions cannot override platform policy, tenant security controls, consent requirements, DNC/opt-out checks or authorized tool scope.
- Detect or warn about likely instruction conflicts where practical.
- Do not promise that automatic conflict detection catches all conflicts.

### 4.3 Personality & Communication Style
Configurable dimensions with sensible defaults:
- Formal ↔ casual.
- Concise ↔ explanatory.
- Neutral ↔ enthusiastic (bounded; avoid exaggerated claims).
- Direct ↔ consultative.
- Empathy level/style (not a substitute for sensitive-domain safeguards).
- Conversational pace guidance (not physical voice settings).
- Humor toggle/style with restrictions.
- Language and regional phrasing preferences.
- Use of customer name (optional, subject to data availability and privacy).

UI:
- Sliders, selectors or radio controls where they provide meaningful choices.
- Preview sample response for configuration preview only; label it as generated preview, not guaranteed runtime output.
- Avoid UI controls whose values do not affect the runtime.

### 4.4 Language & Localization
- Primary language.
- Explicitly configured additional languages.
- Language-switching behavior.
- Supported language list based on verified Phase 08 provider capability.
- Optional language-specific greeting/instruction variants.
- Language fallback behavior.
- Do not promise a language until STT, LLM and TTS capability and quality are validated.
- Allow language-specific phrase and terminology guidance.
- Preserve multilingual customer names/terms where possible.

### 4.5 Conversation Structure
Optional configurable conversation stages, not a hard-coded rigid script:
1. Greeting and identity disclosure (as required).
2. Purpose and permission/context.
3. Discovery/questions.
4. Information or explanation.
5. Qualification or required data collection.
6. Next-step proposal.
7. Confirmation.
8. Closing.

For each stage:
- Purpose.
- Optional instructions.
- Required/optional questions.
- Completion condition.
- Allowed transition.
- Skip/exit condition.
- Validation and conflict handling.

The agent must be able to handle interruptions, unexpected questions, natural conversation, and exits rather than forcing a script.

### 4.6 Goals, Qualification & Data Capture
- Primary and secondary goals.
- Goal priority.
- Optional qualification criteria.
- Required data fields to collect.
- Validation rules (only supported types and rules).
- Consent requirements for sensitive data collection.
- Structured output schema.
- Missing-field handling.
- Explicit confirmation before recording critical values.
- Do not collect unnecessary sensitive personal information.
- Agent configuration should not define unauthorized automated decisions about people.

Suggested data field types:
- Text.
- Number.
- Boolean.
- Date (with timezone/context rules).
- Enumerated choice.
- Optional structured field if supported.

### 4.7 Knowledge Base Integration (Phase 09)
- Attach authorized collections to the agent.
- Collection scope and priority (where implemented).
- Retrieval settings within global platform limits: evidence count, relevance threshold, context budget.
- Configure no-answer behavior.
- Configure citation/source-display behavior in logs/UI as permitted.
- Show selected collections and their availability.
- Validate access permissions before publish.
- Prevent configuration from granting access to collections the user cannot access.
- Treat retrieved material as untrusted evidence; it cannot change agent policy or enable tools.

### 4.8 Tool & Action Configuration
Allow configuration only of approved tools that exist in the platform and are authorized for the tenant:
- Read-only lookup tools where supported.
- CRM lookup/update actions (only if Phase 05 API and permissions support them).
- Approved scheduling/booking action if available.
- Other future platform tools only when implemented.

Tool configuration:
- Enable/disable per agent.
- Tool description and use conditions.
- Input schema and validation.
- Confirmation requirements for consequential actions.
- Permission and scope binding.
- Failure and timeout behavior.
- Audit logging.
- Tool usage limits.
- No arbitrary code execution.
- No arbitrary URL fetching or unrestricted external API calls.
- Tool calls must be validated server-side, not trusted from LLM output.
- A tool is not selectable merely because it is listed in this specification; it must exist and be tested in the platform.

### 4.9 Call Rules & Policy Settings
Configuration options, constrained by global policy:
- Business hours/timezone where relevant and already supported.
- Maximum session duration (within Phase 08 platform limits).
- Allowed topics/use case.
- Prohibited topics/actions.
- Consent and disclosure behavior.
- Opt-out recognition and response.
- DNC/blocked contact handling.
- Escalation/handoff triggers.
- Repeated misunderstanding threshold (bounded, testable).
- Silence/timeout behavior.
- Recovery/fallback behavior.
- Safe termination behavior.

Platform-level rules take precedence over tenant settings.

### 4.10 Handoff & Escalation
Configurable behaviors for supported handoff mechanisms:
- Trigger conditions (customer request, low retrieval quality, policy, repeated errors, tool failure, sensitive/high-risk request, or configured qualification outcome).
- Handoff destination selection only from authorized destinations configured elsewhere.
- Handoff message.
- Context summary format.
- Data passed to human/other system limited to authorized, necessary information.
- Fallback if destination unavailable.
- Whether the agent offers a callback or alternative only if such functionality exists.
- Audit events and session status.
- Never claim that transfer/callback was completed until system confirms it.

Human call-center implementation is Phase 15; this phase may configure compatible handoff preferences only where the integration exists.

### 4.11 Conversation Memory & Session Context
- Session-level context retention options consistent with Phase 08.
- Agent-specific memory configuration only for supported, approved features.
- No cross-customer memory by default.
- Any persistent memory feature requires explicit design, user consent where applicable, access controls, retention and deletion policy.
- Do not store sensitive data unnecessarily.
- Context summary strategy and token limits.
- Separate retrieved KB evidence, current session context and optional persistent memory.

### 4.12 Response & Output Formatting
- Plain conversational output default.
- Optional structured output/JSON for supported internal integrations.
- Schema validation.
- Length/format limits.
- Output must not be used as a direct executable command.
- UI preview for sample responses.
- Unsupported format options should not be shown as enabled.

## 5. Agent Preview & Configuration Simulator

Implement a configuration preview/simulator (not the full Phase 12 Testing Lab):
- Preview greeting and sample responses using the current draft.
- Enter a sample user message.
- Show the configuration sections applied.
- Show retrieved KB evidence if the preview integration is available and authorized.
- Show enabled tool definitions and simulated or real sandbox tool results only when explicitly labeled.
- Clearly distinguish preview from a real telephony call.
- Do not silently trigger live calls, outbound SMS, CRM writes, payments or other external actions from preview.
- Preview should support saving test notes or configuration feedback if implemented.

Phase 12 will provide the formal testing lab and broader test workflow.

## 6. Agent Configuration Validation

Before validation/publish, check:
- Required identity/objective fields.
- Instruction limits and format.
- Conflicting stage definitions.
- Goal/data capture schema validity.
- Language compatibility against verified Phase 08 capabilities.
- Knowledge collection access and status.
- Retrieval/context settings within system limits.
- Tool availability, authorization, schema and confirmation rules.
- Call policy configuration.
- Handoff destination validity.
- Agent disclosure requirements where applicable.
- Version readiness.

Validation result:
- `passed`: all mandatory checks passed.
- `warnings`: non-blocking issues are present; user must review.
- `blocked`: one or more critical requirements are not met.

Publishing should require a passed validation and explicit confirmation. Warnings should be displayed and acknowledged where configured.

## 7. Versioning, Publishing & Rollback

- Immutable published configuration snapshots.
- Draft editing separate from published versions.
- Version number and change summary.
- Created by/created at.
- Validation report attached to version.
- Publish confirmation.
- Rollback to an earlier version through a new publish operation.
- Session pinning: each call session uses a defined agent version for consistency.
- Existing calls should not unexpectedly change behavior mid-session.
- Version comparison/diff for structured fields.
- Archive/disable behavior documented.
- Audit log of draft changes, validation, publish, rollback and disable.

## 8. Agent Runtime Contract — Phase 08 Integration

Provide a server-side configuration resolver:
- Resolve agent ID and tenant.
- Verify agent is enabled/published.
- Resolve immutable published version.
- Validate session scope and policies.
- Retrieve configuration.
- Resolve knowledge scope (Phase 09).
- Resolve approved tool permissions.
- Apply platform-level runtime policies.
- Deliver a structured runtime configuration to Phase 08.
- Pin configuration/version for the session.
- Return safe configuration errors.

Runtime configuration should be structured and validated, not a single unrestricted prompt string.

Suggested runtime configuration groups:
- Identity/disclosure.
- Objectives.
- Conversation behavior.
- Language capability and preference.
- Conversation stages.
- Goal/data capture schema.
- Knowledge collection scope.
- Retrieval settings.
- Allowed tools and schemas.
- Session/call policies.
- Handoff preferences.
- Fallback behavior.
- Version metadata.

## 9. APIs (Illustrative)

Adapt to established API conventions and tenant middleware.

**Agents**
- `GET /api/v1/agents`
- `POST /api/v1/agents`
- `GET /api/v1/agents/{agent_id}`
- `PATCH /api/v1/agents/{agent_id}`
- `POST /api/v1/agents/{agent_id}/duplicate`
- `POST /api/v1/agents/{agent_id}/archive`
- `POST /api/v1/agents/{agent_id}/disable`

**Configuration**
- `GET /api/v1/agents/{agent_id}/configuration`
- `PUT /api/v1/agents/{agent_id}/configuration`
- `POST /api/v1/agents/{agent_id}/validate`
- `POST /api/v1/agents/{agent_id}/preview`

**Versions**
- `GET /api/v1/agents/{agent_id}/versions`
- `GET /api/v1/agents/{agent_id}/versions/{version_id}`
- `POST /api/v1/agents/{agent_id}/publish`
- `POST /api/v1/agents/{agent_id}/rollback` (rollback publishes a prior snapshot as a new current version; define exact contract)

**Integration**
- Internal runtime resolver contract for Phase 08.
- Avoid exposing internal runtime resolution endpoint publicly unless needed and authorized.

All endpoints must implement tenant scoping, RBAC, validation, rate limiting, consistent errors and audit events.

## 10. Suggested Database Schema

Adapt to the existing migrations and architecture.

- `ai_agents`: id, tenant_id, name, description, status, current_draft_id, published_version_id, created_by, created_at, updated_at, archived_at.
- `ai_agent_drafts`: id, tenant_id, agent_id, configuration_json, revision, updated_by, updated_at.
- `ai_agent_versions`: id, tenant_id, agent_id, version_number, configuration_snapshot, validation_report, change_summary, published_by, published_at, created_at.
- `ai_agent_validation_runs`: id, tenant_id, agent_id, draft_revision, status, result_json, created_by, created_at.
- `ai_agent_audit_events`: id, tenant_id, agent_id, actor_id, action, details (sanitized), created_at.
- `ai_agent_preview_sessions`: optional; only if preview persistence is implemented, with retention limits and sensitive-data controls.
- `ai_agent_tool_bindings`: optional relational representation if configuration JSON is not sufficient, with tenant scope and permission checks.

Schema requirements:
- Tenant-scoped foreign keys/constraints and indexes.
- Immutable published versions.
- Safe draft update concurrency/versioning.
- JSON schema validation for configuration.
- Retention policy for preview/test content.
- Avoid storing unnecessary conversation data.

## 11. Frontend Structure (Suggested)

Adapt to repository conventions.

```text
app/
  (workspace)/
    agents/
      page.tsx
      new/page.tsx
      [agentId]/
        page.tsx
        builder/page.tsx
        preview/page.tsx
        versions/page.tsx
        settings/page.tsx
components/
  agents/
    agent-list.tsx
    agent-card.tsx
    agent-builder-shell.tsx
    agent-identity-form.tsx
    instruction-editor.tsx
    personality-controls.tsx
    language-settings.tsx
    conversation-flow-editor.tsx
    goals-data-capture.tsx
    knowledge-binding.tsx
    tool-configuration.tsx
    policy-settings.tsx
    handoff-settings.tsx
    preview-simulator.tsx
    validation-summary.tsx
    version-history.tsx
    configuration-diff.tsx
    publish-dialog.tsx
services/
  agents/
    api.ts
    types.ts
    validation.ts
    schemas.ts
```

## 12. Backend Structure (Suggested)

Adapt to existing backend architecture.

```text
agents/
  api/
    agents.py
    configuration.py
    validation.py
    versions.py
    preview.py
  services/
    agent_service.py
    configuration_service.py
    validation_service.py
    publishing_service.py
    runtime_resolver.py
    preview_service.py
    policy_merge_service.py
    version_service.py
  schemas/
    agent.py
    configuration.py
    runtime.py
    validation.py
  tests/
```

## 13. Configuration & Environment

Use existing config/secret management. Suggested settings:
- `AGENT_CONFIG_MAX_BYTES`
- `AGENT_INSTRUCTION_MAX_TOKENS`
- `AGENT_PREVIEW_ENABLED`
- `AGENT_PREVIEW_MAX_TURNS`
- `AGENT_VERSION_RETENTION`
- `AGENT_PUBLISH_REQUIRES_VALIDATION=true`
- `AGENT_TOOL_CALL_LIMIT`
- `AGENT_SESSION_CONFIG_PINNING=true`

Provider secrets remain server-side and must not be embedded in agent configurations. Validate all configuration inputs and apply global limits.

## 14. Observability

Measure only real data:
- Agent creation and lifecycle actions.
- Draft revisions and publishing.
- Validation pass/warning/block rates.
- Runtime configuration resolution success/failure.
- Preview session usage where implemented.
- Tool availability/configuration errors.
- Agent version usage (where integrated with call sessions).
- Configuration retrieval latency.

Do not log full instructions, sensitive fields or customer conversation content by default. Admin diagnostics must be permission-gated and sanitized.

## 15. Security & Privacy

- Tenant isolation across agents, drafts, versions, tools, knowledge bindings and preview sessions.
- RBAC for create/edit/validate/publish/disable/archive.
- Immutable published snapshots.
- Secure concurrency and revision checks.
- Tool allowlisting and server-side authorization.
- Structured configuration, schema validation and limits.
- Prompt/instruction injection boundaries.
- Runtime policy precedence: platform policies and security controls cannot be overridden by tenant instructions.
- Consent, opt-out and DNC protections.
- Sensitive data minimization.
- Preview isolation from production side effects.
- Audit trail and retention/deletion controls.
- Secret management and rate limits.
- No unauthorized real-person impersonation or voice cloning configuration.
- Appropriate disclosure that the agent is AI where legally/contextually required.

## 16. QA & Testing Plan

### Unit Tests
- Agent configuration schema validation.
- Draft revision/concurrency handling.
- Personality setting serialization and resolution.
- Language capability validation.
- Conversation stage validation.
- Goal/data capture schema.
- Knowledge collection permissions.
- Tool allowlist and tool input validation.
- Policy precedence.
- Publish snapshot immutability.
- Rollback/version diff.
- Runtime config resolution.

### Integration Tests
- Create agent → configure → validate → publish.
- Draft changes do not mutate published snapshot.
- Publish new version and pin runtime sessions.
- Rollback creates a controlled new published version.
- Phase 09 collection binding and retrieval integration.
- Phase 08 runtime resolution and session startup.
- Tool permission and failure handling.
- Disabled/archived agent cannot be used for new sessions.
- Preview cannot trigger unapproved external side effects.
- Tenant A cannot read, modify or publish Tenant B agent.

### UX & Quality Tests
- Builder navigation and saving.
- Autosave or explicit-save behavior and failure recovery.
- Validation errors and warnings.
- Configuration preview.
- Responsive and accessibility checks.
- Empty, loading, error and permission states.
- Keyboard navigation.
- Version diff readability.

### Security Tests
- Cross-tenant ID probing.
- RBAC bypass.
- Unauthorized publish.
- Tool injection and unauthorized tool invocation.
- Prompt policy override attempts.
- Sensitive information leakage.
- Preview side-effect tests.
- Configuration size/rate abuse.
- Audit log integrity and access.

## 17. Phase 10 Subphases

### 10.1 Agent Architecture & Lifecycle
- Agent data model, lifecycle, tenant scope and permissions.
- Draft and published snapshot design.
- Runtime resolver contract.
- Architecture review and migrations.

### 10.2 Agent Identity & Instruction Builder
- Identity, role, mission and structured instruction sections.
- Advanced instruction field with safeguards.
- Preview assembled configuration.

### 10.3 Personality & Conversation Style
- Personality dimensions and communication preferences.
- Style preview and structured runtime settings.
- Ensure settings meaningfully influence runtime.

### 10.4 Language & Conversation Flow
- Verified language capability selection.
- Language fallback and regional terminology.
- Conversation stages, transition/exit rules and natural-interaction handling.

### 10.5 Goals, Qualification & Data Capture
- Goal configuration, qualification criteria and structured fields.
- Schema validation, required/optional fields and confirmation behavior.
- Data minimization and permissions.

### 10.6 Knowledge & Tool Binding
- Phase 09 collection selection and retrieval scope.
- Approved tool selection, schemas, conditions, permissions and confirmation rules.
- Failure and fallback behavior.

### 10.7 Call Policies, Handoff & Fallback
- Call limits within platform constraints.
- Consent/disclosure, opt-out/DNC and prohibited actions.
- Handoff conditions and compatible destinations.
- Fallback and safe termination behavior.

### 10.8 Preview, Validation, Versioning & Publishing
- Configuration preview/simulator.
- Validation workflow.
- Draft/published snapshots, version history, diff, publish and rollback.
- Phase 08 session pinning integration.

### 10.9 QA, Security, Reliability & Sign-Off
- End-to-end, integration, accessibility, tenant isolation, tool security and privacy tests.
- Fix blockers and document limitations.
- Complete developer handover and sign-off.

## 18. Acceptance Criteria

Phase 10 is complete only when:
- Tenant users can create and manage multiple AI agents.
- Agent identity, objectives, instructions and behavior are configurable.
- Personality and communication settings work in runtime.
- Only verified supported languages can be enabled.
- Conversation flow, goals and data capture can be configured and validated.
- Authorized Phase 09 collections can be bound.
- Only implemented, authorized tools can be configured.
- Policies, opt-out/DNC, consent and handoff constraints are respected.
- Preview is clearly separated from live calls and external side effects.
- Configuration validation produces actionable results.
- Draft and published versions are separate and immutable snapshots.
- Rollback and runtime session version pinning work.
- Phase 08 receives a validated structured runtime configuration.
- Security, privacy and QA tests pass.
- Documentation, limitations and sign-off are complete.

## 19. Developer Execution Rules

1. Work strictly within Phase 10.
2. Inspect the existing repo, Phase 01 architecture, Phase 02/03 tenant security, Phase 08 runtime and Phase 09 KB before coding.
3. Do not redesign or replace established architecture without justified approval.
4. Do not implement Phase 11 Voice Studio or Phase 12 Testing Lab here.
5. Do not claim a tool, language or integration is supported unless verified.
6. Never let agent instructions override platform policies or tenant security.
7. Keep published configurations immutable.
8. Do not trigger live calls or consequential actions from preview without explicit, approved test controls.
9. Use migrations, tests and rollback plans.
10. Run lint, type-check, tests, build and security checks.
11. Report blockers, limitations and actual test evidence honestly.
12. Complete all 9 subphases and obtain sign-off before Phase 11.

## 20. Developer Completion Report Template

```text
KVL AI CALL — Phase 10 Completion Report

Status: Complete / Partial / Blocked
Environment/Commit:
Date:

10.1 Agent Architecture & Lifecycle:
10.2 Identity & Instruction Builder:
10.3 Personality & Conversation Style:
10.4 Language & Conversation Flow:
10.5 Goals & Data Capture:
10.6 Knowledge & Tool Binding:
10.7 Call Policies, Handoff & Fallback:
10.8 Preview, Validation, Versioning & Publishing:
10.9 QA, Security, Reliability & Sign-Off:

Tests:
- Unit:
- Integration:
- Security:
- UX/accessibility:
- Runtime integration:
- Build/lint/type-check:

Known limitations:
Outstanding issues:
Migration/rollback notes:
Evidence/screenshots/log references:

Final recommendation:
Proceed to Phase 11 / Hold
```

---

**Phase 10 sign-off gate:** Do not start Phase 11 — Voice Design Studio until Phase 10 has been fully implemented, tested, documented and approved.
