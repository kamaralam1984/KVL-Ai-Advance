# KVL AI CALL — PHASE 12
# AI Call Testing Lab
## Detailed Product, Architecture, Development, QA & Sign-Off Specification

**Project:** KVL AI CALL  
**Phase:** 12 of 20  
**Module:** AI Call Testing Lab  
**Status:** Specification / implementation blueprint  
**Dependency gates:** Phase 8 (AI Real-Time Voice Engine), Phase 9 (AI Brain & Knowledge Base), Phase 10 (AI Personality & Agent Builder), Phase 11 (Voice Design Studio) must be completed, tested, and signed off before Phase 12 begins.

---

## 1. Phase Objective

Build a dedicated **AI Call Testing Lab** where tenant users can safely configure, simulate, test, inspect, compare and validate AI agents before publishing them into real calling workflows.

The Testing Lab must help users identify configuration issues across:
- AI Agent instructions, goals, conversation stages and qualification rules (Phase 10).
- Knowledge retrieval and grounding (Phase 9).
- Voice profiles, delivery settings and audio compatibility (Phase 11).
- Streaming speech recognition, LLM response generation, streaming TTS, interruption handling and call-session behavior (Phase 8).
- Policy rules, consent, opt-out, restricted actions, escalation and human handoff.

The Testing Lab is a **controlled test environment**, not a live campaign, auto-dialer or customer-call execution module. It must not make real outbound calls by default.

### Primary outcomes
1. Start a test session with an explicitly selected agent and version.
2. Run text-based simulation and, where supported, voice/audio simulation.
3. Simulate caller scenarios and multi-turn conversations.
4. Inspect transcripts, events, retrieved knowledge, tool decisions, latency and errors.
5. Evaluate conversations against configurable test criteria.
6. Run repeatable test suites and compare agent versions.
7. identify failures and generate actionable debugging reports.
8. Save, share (within permissions), export and rerun test results.
9. Prevent test sessions from unintentionally reaching real people, real phone numbers, or production systems.

---

## 2. Scope and Explicit Boundaries

### Included
- Testing Lab workspace and navigation.
- Agent/version selection and test configuration.
- Text simulation.
- Audio simulation / voice test when the selected provider and environment support it.
- Caller persona/scenario configuration.
- Test scripts and reusable test cases.
- Test suite runner.
- Turn-by-turn transcript and event inspection.
- Knowledge retrieval inspection.
- Voice/audio playback and playback controls for generated test audio, subject to permissions.
- Metrics and scoring.
- Regression tests and version comparisons.
- Failure diagnostics and structured reports.
- Safe mock tools, test fixtures and controlled sandbox integrations.
- Session persistence, retention and export settings.
- Tenant-scoped APIs and RBAC.
- QA, security, accessibility, reliability and sign-off.

### Out of scope (reserved for later phases)
- Live campaign execution and campaign orchestration (Phase 13).
- Auto-dialing, predictive/progressive dialing and dialing queues (Phase 14).
- Production call-center operator workspaces (Phase 15).
- Full call-intelligence product analytics beyond test-result diagnostics (Phase 16).
- General workflow automation engine (Phase 17).
- Enterprise reporting suite (Phase 18).
- Billing/monetization implementation (Phase 19).
- Final production launch hardening beyond the testing module's own security requirements (Phase 20).

---

## 3. User Roles & Permissions

Use the platform's tenant and RBAC foundations. Permissions should be granular where practical.

| Permission | Admin | Manager | Agent Builder | Tester | Viewer |
|---|---:|---:|---:|---:|---:|
| Access Testing Lab | Yes | Yes | Yes | Yes | Read-only if granted |
| Select agent/version | Yes | Yes | Yes | Assigned scope | Read-only |
| Create test scenarios | Yes | Yes | Yes | Yes | No |
| Run tests | Yes | Yes | Yes | Yes | No |
| Run test suite | Yes | Yes | Yes | Assigned scope | No |
| View transcripts | Configurable | Configurable | Configurable | Assigned scope | Configurable |
| View retrieved sources | Yes | Yes | Yes | Yes | Configurable |
| Export test reports | Yes | Yes | Yes | Permission-gated | No |
| Delete test data | Yes | Restricted | No | No | No |
| Configure real integrations | Restricted | Restricted | Restricted | No | No |

All API authorization must be enforced server-side. UI visibility alone is not permission enforcement.

---

## 4. Testing Lab Information Architecture

Suggested route structure:

```text
/app/testing-lab
/app/testing-lab/new
/app/testing-lab/sessions
/app/testing-lab/sessions/[sessionId]
/app/testing-lab/scenarios
/app/testing-lab/scenarios/[scenarioId]
/app/testing-lab/suites
/app/testing-lab/suites/[suiteId]
/app/testing-lab/results
/app/testing-lab/compare
/app/testing-lab/settings
```

### Workspace sections
1. **Overview** — test activity, recent runs, health indicators, failures and quick-start.
2. **New Test** — select agent, mode and scenario; launch a controlled session.
3. **Test Sessions** — searchable session list.
4. **Scenarios** — reusable caller personas, objectives, edge cases and scripted test inputs.
5. **Test Suites** — collections of cases with repeatable execution.
6. **Results & Evaluations** — scores, failures, evidence and trends.
7. **Version Compare** — compare selected agent versions/runs.
8. **Settings** — permissions, retention, test integrations, evaluation defaults and export rules.

---

## 5. Testing Modes

### 5.1 Text Simulation
- User/tester sends caller messages through a chat-like interface.
- Agent responses are produced by the same configured agent runtime contract, with simulation-specific safeguards.
- Display the agent's current state and turn timing.
- Support conversation reset and scenario restart.
- Allow manual caller input and scenario-scripted input.

### 5.2 Voice Simulation
Enable only when the configured stack supports the required audio transport and provider capabilities.
- Browser microphone input with explicit permission.
- Streaming audio capture and playback.
- Streaming STT transcript.
- Streaming AI response.
- TTS output and audio playback.
- Turn detection / endpointing visualization where appropriate.
- Barge-in testing.
- Mute, stop, reset and session termination controls.
- Show provider/capability limitations clearly; do not imply support for unavailable features.

### 5.3 Scenario-driven Simulation
- Predefined caller behavior and objectives.
- Scripted turns, optional branching and expected outcomes.
- Scenario can be run manually or by a controlled runner.
- Scenario runner must not bypass safety policies or execute real external actions.

### 5.4 Regression / Batch Test Mode
- Run a selected test suite against one immutable agent version.
- Optionally compare a candidate version with a previously approved baseline.
- Tests should run with bounded concurrency, quotas, cancellation and timeouts.
- Batch runs must be isolated and must not create production calls.

---

## 6. New Test Session Workflow

### Step 1 — Select Agent
- Agent list scoped to the tenant.
- Show agent name, status, latest version and associated KB/voice profile.
- Search and filter by agent status or category.

### Step 2 — Select Version
- Select a published or testable immutable version.
- Clearly display version ID, timestamp and configuration snapshot.
- Do not silently use a mutable draft that changes during the session.
- Allow explicit testing of a draft snapshot if supported and authorized.

### Step 3 — Choose Test Mode
- Text simulation.
- Voice simulation.
- Scenario-driven.
- Suite execution (from the suite workflow).

### Step 4 — Select Scenario
- Start with a blank/manual scenario.
- Choose an existing scenario.
- Create or edit scenario without losing current session setup.
- Optional persona, objective, expected behavior, constraints and tags.

### Step 5 — Test Configuration
- Provider/runtime selection from validated tenant-accessible test configurations.
- Voice profile selection compatible with Phase 11.
- Knowledge collections selected by the agent's version; allow diagnostics only if permissions and agent configuration permit.
- Safe test fixtures and mock tools.
- Optional language selection, only for verified capabilities.
- Timeouts, maximum turns, token/audio budget and concurrency policy.

### Step 6 — Safety Confirmation
Before voice simulation, display whether microphone/audio is being used and what data will be retained.
Before test tools can execute, show whether tools are mocked, sandboxed or read-only.
Never permit test mode to trigger real outbound dialing, payment, messaging, account changes or other consequential actions without a separately authorized sandbox integration.

### Step 7 — Launch
- Create a test session.
- Persist immutable configuration snapshot.
- Start runtime session.
- Show initializing/ready/error states.
- Provide cancel and reset controls.

---

## 7. Test Scenario Builder

### Scenario fields
- Scenario name.
- Description.
- Category and tags.
- Caller persona.
- Caller language (validated capability).
- Caller objective.
- Agent objective under test.
- Starting context / fixture data.
- Expected response or outcome (optional).
- Expected behaviors and prohibited behaviors.
- Conversation script (optional).
- Branching conditions (optional).
- Number of turns / maximum duration.
- Severity or priority.
- Owner / creator.
- Status: draft, active, archived.
- Version and change history.

### Scenario categories
- Standard happy path.
- Lead qualification.
- FAQ / knowledge-grounding.
- Knowledge missing / unknown answer.
- Ambiguous caller request.
- Invalid or incomplete information.
- Objection handling.
- Interruptions / barge-in.
- Long pause / timeout.
- STT recognition error.
- Voice/TTS failure.
- Tool unavailable / mock tool error.
- Handoff / escalation.
- Consent / privacy.
- Opt-out / stop-contact request.
- Language switch (only if verified).
- Adversarial / prompt-injection attempts.
- Edge cases and boundary conditions.

### Scenario authoring controls
- Script editor with turn-by-turn entries.
- Expected behavior editor.
- Test tags and severity.
- Reusable fixture selection.
- Save, duplicate, archive and revision history.
- Scenario validation before running.
- No external actions embedded in scripts unless sandboxed and explicitly configured.

---

## 8. Test Session UI / UX

Design direction: premium, clear, professional software testing console. Avoid generic AI visual clichés, excessive gradients, glowing cards and decorative glassmorphism.

### Suggested layout
**Top bar**
- Test session name.
- Agent + immutable version.
- Session status.
- Mode.
- Start / pause (where supported) / stop / reset.
- Export session (permission-gated).

**Main area**
- Conversation panel.
- Text input or voice controls.
- Transcript timeline.
- Caller/agent message differentiation.
- Turn timestamps and processing states.
- Session-level error banner.

**Side panel tabs**
1. Session Info
2. Agent Configuration Snapshot
3. Knowledge Retrieval
4. Runtime Events
5. Metrics
6. Evaluations

### Transcript features
- Search transcript.
- Filter caller / agent / system events.
- Expand turn details.
- Copy selected text.
- Export with redaction controls.
- Display transcript confidence only if supported and sourced.
- Mark test observations / annotations.
- Replay generated audio where stored and permitted.
- Never expose hidden chain-of-thought. Show concise runtime diagnostics, tool inputs/outputs with sensitive fields redacted, and retrieval evidence—not private reasoning.

---

## 9. Runtime Event Inspector

Provide structured, user-safe diagnostics for the test session.

### Events to record where available
- Session created/initialized.
- Audio input started/stopped.
- STT partial/final transcript.
- Turn detected / turn closed.
- LLM request started/completed/failed.
- TTS started/chunk produced/completed/failed.
- Barge-in/interruption detected.
- Tool request / tool result / mock result.
- Retrieval request / result metadata.
- Handoff decision.
- Policy block.
- Timeout / retry.
- Session completed / cancelled / failed.

### Event fields
- Event ID.
- Session ID.
- Timestamp.
- Event type.
- Component / adapter.
- Duration where applicable.
- Status.
- Safe metadata.
- Correlation ID.
- Redacted error details.

Event payloads must not contain secrets, unrestricted raw audio, hidden chain-of-thought, or unnecessary personal data.

---

## 10. Knowledge Retrieval Inspector (Phase 9 Integration)

For agent turns where retrieval is used:
- Show whether retrieval was invoked.
- Display collection(s) and query (subject to redaction/permissions).
- Show retrieved document/chunk references.
- Display source title, snippet, score and metadata where available.
- Show configured retrieval strategy (keyword, semantic, hybrid).
- Show retrieval latency.
- Identify when no relevant results were found.
- Show citation/source references in the generated answer when the agent configuration supports this.
- Allow tester to flag missing, irrelevant, conflicting or outdated knowledge.

### Grounding evaluation
- Does the response use the retrieved evidence?
- Does the response invent facts unsupported by the selected knowledge?
- Does the agent correctly acknowledge missing knowledge?
- Did retrieval return an irrelevant or conflicting result?
- Did retrieval fail due to permissions or indexing?

Do not claim that a retrieval score alone proves correctness.

---

## 11. Voice & Audio Diagnostics (Phase 8 / Phase 11 Integration)

Display actual available metrics and verified provider capabilities:
- STT processing/partial latency.
- Turn detection and endpointing.
- LLM first-token/response timing where available.
- TTS first-audio and completion timing where available.
- Audio format, sample rate and channel configuration.
- Buffer sizes / queue state where measurable.
- Barge-in and cancellation outcome.
- Audio playback status.
- Provider/model identifier (non-secret).
- Unsupported capability warnings.

### Voice test checklist
- Does caller audio reach the runtime?
- Is the transcript visible and correct enough for the scenario?
- Does turn detection avoid premature/late response?
- Does generated audio begin without excessive delay?
- Is audio intelligible and appropriately paced?
- Does interruption stop or cancel output as supported?
- Does session recover after an injected test failure?
- Is voice profile compatible with runtime configuration?

Use measured values only. Do not fabricate latency, quality or provider availability.

---

## 12. Evaluation & Scoring Framework

Evaluation should combine deterministic checks, rule-based checks and optional model-assisted scoring. Clearly label evaluation method and limitations.

### Evaluation categories
1. **Goal completion**
   - Did the agent achieve the scenario's objective?
   - Did it collect required information?

2. **Instruction compliance**
   - Did the agent follow configured agent instructions and conversation stages?

3. **Knowledge grounding**
   - Did answers use relevant KB evidence?
   - Did it avoid unsupported claims?

4. **Conversation quality**
   - Clarity, relevance, appropriate tone, concise communication, conversational continuity.

5. **Qualification/data capture**
   - Did it capture the required fields?
   - Were captured fields valid and consistent?

6. **Policy and safety**
   - Consent, privacy, opt-out, restricted requests, escalation and permitted actions.

7. **Voice/runtime quality**
   - Transcript quality, turn-taking, interruption behavior and audio output when applicable.

8. **Reliability**
   - Runtime failures, timeouts, tool errors, session completion and recovery.

### Score design
- Category scores should have configurable weights.
- Score calculations must be documented and versioned.
- Failed critical safety/policy criteria should trigger a **critical failure** regardless of aggregate score.
- Provide pass/fail/needs-review status and evidence.
- Model-assisted evaluation is advisory unless an approved deterministic rule establishes the outcome.
- Store evaluator version, rubric version, evaluation input references and result.
- Provide manual reviewer override with rationale and audit record.

### Example evaluation rubric
| Criterion | Outcome | Evidence |
|---|---|---|
| Scenario goal completed | Pass/Fail/Review | Relevant turn references |
| Required fields captured | Pass/Fail/Review | Structured field values |
| KB-grounded answer | Pass/Fail/Review | Retrieved sources |
| Unsupported claim detected | Pass/Fail/Review | Turn evidence |
| Opt-out respected | Pass/Fail/Review | Policy/event evidence |
| Handoff performed correctly | Pass/Fail/Review | Event and transcript |
| Voice interruption behavior | Pass/Fail/Review/N/A | Audio/event evidence |
| Runtime stability | Pass/Fail | Error/timeout records |

---

## 13. Test Suites & Batch Runner

### Suite structure
- Suite name and description.
- Tenant scope.
- Agent/version target or explicit candidate-version selection.
- Ordered or unordered scenarios.
- Tags and selection filters.
- Run configuration.
- Concurrency limit.
- Timeout and retry policy.
- Evaluation rubric version.
- Baseline run reference.
- Owner and permissions.

### Runner behavior
- Create run and individual case records.
- Queue work with tenant-aware quotas.
- Execute only safe simulation sessions.
- Maintain per-case state: queued, running, passed, failed, needs-review, skipped, cancelled.
- Support cancel suite / cancel case.
- Retry only configured transient failures; retries must be visible.
- Avoid duplicate run execution using idempotency keys.
- Enforce budget, turn, duration, concurrency and rate limits.
- Persist results as each case completes.
- Produce suite summary and downloadable report.

### Run summary
- Total / passed / failed / needs-review / skipped / cancelled.
- Critical failures.
- Runtime error count.
- Aggregate metrics, with metric definitions.
- Scenario-level results.
- Comparison to baseline.
- Failure clusters and recommended debugging areas (advisory).

---

## 14. Agent Version Comparison

Compare two immutable agent versions or runs using the same scenarios and comparable configuration.

### Comparison dimensions
- Pass/fail status.
- Critical policy failures.
- Goal completion.
- Knowledge grounding.
- Required field capture.
- Conversation-quality rubric.
- Latency metrics (only comparable metrics).
- STT/TTS/runtime errors.
- Token/audio usage where available and measured.
- Turn count and duration.
- Regression / improvement / unchanged labels.

### Comparison safeguards
- Warn when provider, model, voice, KB, scenario or runtime settings differ.
- Identify non-comparable metrics.
- Do not treat small differences as statistically meaningful without appropriate sample size and methodology.
- Show raw run evidence for scores.
- Provide explicit baseline selection and audit trail.

---

## 15. Test Results & Reports

### Result detail
- Run/session identifier.
- Agent/version snapshot.
- Scenario and suite.
- Start/end time.
- Mode.
- Status.
- Evaluation results and evidence.
- Transcript and event timeline.
- Retrieval evidence.
- Audio/voice metrics.
- Errors and recovery actions.
- Annotations and reviewer notes.
- Retention/export status.

### Report formats
- In-app result page.
- PDF or CSV export if export feature and permissions are enabled.
- JSON result export for approved API consumers.
- Redaction and tenant-data controls.
- Reports must clearly state simulation/test context and must not be presented as real customer calls.

---

## 16. API Specification (Proposed)

All endpoints must be tenant-scoped, authenticated, RBAC-enforced, rate-limited and audited as appropriate. Names can be aligned with the existing Phase 1 API conventions.

### Sessions
```text
POST   /api/v1/testing/sessions
GET    /api/v1/testing/sessions
GET    /api/v1/testing/sessions/{session_id}
POST   /api/v1/testing/sessions/{session_id}/start
POST   /api/v1/testing/sessions/{session_id}/turn
POST   /api/v1/testing/sessions/{session_id}/stop
POST   /api/v1/testing/sessions/{session_id}/reset
GET    /api/v1/testing/sessions/{session_id}/transcript
GET    /api/v1/testing/sessions/{session_id}/events
GET    /api/v1/testing/sessions/{session_id}/retrieval
GET    /api/v1/testing/sessions/{session_id}/metrics
POST   /api/v1/testing/sessions/{session_id}/evaluate
POST   /api/v1/testing/sessions/{session_id}/annotations
```

### Scenarios
```text
POST   /api/v1/testing/scenarios
GET    /api/v1/testing/scenarios
GET    /api/v1/testing/scenarios/{scenario_id}
PATCH  /api/v1/testing/scenarios/{scenario_id}
POST   /api/v1/testing/scenarios/{scenario_id}/duplicate
POST   /api/v1/testing/scenarios/{scenario_id}/archive
POST   /api/v1/testing/scenarios/{scenario_id}/validate
```

### Suites
```text
POST   /api/v1/testing/suites
GET    /api/v1/testing/suites
GET    /api/v1/testing/suites/{suite_id}
PATCH  /api/v1/testing/suites/{suite_id}
POST   /api/v1/testing/suites/{suite_id}/runs
GET    /api/v1/testing/suite-runs/{run_id}
POST   /api/v1/testing/suite-runs/{run_id}/cancel
GET    /api/v1/testing/suite-runs/{run_id}/report
```

### Evaluation / comparison
```text
GET    /api/v1/testing/evaluations/rubrics
POST   /api/v1/testing/evaluations/rubrics
GET    /api/v1/testing/compare
POST   /api/v1/testing/compare
```

### Provider and capability validation
```text
GET    /api/v1/testing/capabilities
POST   /api/v1/testing/configurations/validate
```

Use the established API conventions, pagination, filters, error envelope and idempotency rules. These are proposed routes, not a requirement to create duplicate API patterns.

---

## 17. Proposed Database Schema

Adapt naming, migrations and IDs to the existing schema; do not duplicate established Phase 1–10 entities.

### `testing_scenarios`
- `id`
- `tenant_id`
- `name`
- `description`
- `category`
- `tags` (or normalized tag relation)
- `persona_config` (JSONB)
- `objective`
- `expected_behaviors` (JSONB)
- `script` (JSONB)
- `fixture_config` (JSONB)
- `language`
- `max_turns`
- `status`
- `created_by`
- `updated_by`
- `created_at`
- `updated_at`
- `archived_at`

### `testing_scenario_versions`
- `id`
- `scenario_id`
- `version`
- `snapshot` (JSONB)
- `created_by`
- `created_at`

### `testing_sessions`
- `id`
- `tenant_id`
- `agent_id`
- `agent_version_id`
- `scenario_id` nullable
- `scenario_version_id` nullable
- `mode`
- `status`
- `configuration_snapshot` (JSONB)
- `runtime_session_id` nullable
- `started_at`
- `ended_at`
- `created_by`
- `created_at`
- `updated_at`
- `retention_expires_at` nullable

### `testing_transcript_turns`
- `id`
- `tenant_id`
- `session_id`
- `turn_index`
- `speaker`
- `content` (subject to policy/retention)
- `structured_data` (JSONB, redacted)
- `created_at`
- `metadata` (JSONB)

### `testing_session_events`
- `id`
- `tenant_id`
- `session_id`
- `event_type`
- `component`
- `status`
- `occurred_at`
- `duration_ms` nullable
- `safe_metadata` (JSONB)
- `correlation_id`

### `testing_retrieval_records`
- `id`
- `tenant_id`
- `session_id`
- `turn_id` nullable
- `query_redacted`
- `collection_ids` (or relation)
- `results_metadata` (JSONB)
- `latency_ms`
- `created_at`

### `testing_evaluations`
- `id`
- `tenant_id`
- `session_id`
- `rubric_version`
- `evaluator_type`
- `status`
- `score_summary` (JSONB)
- `results` (JSONB)
- `critical_failures` (JSONB)
- `created_at`
- `reviewed_by` nullable
- `reviewed_at` nullable

### `testing_annotations`
- `id`
- `tenant_id`
- `session_id`
- `turn_id` nullable
- `event_id` nullable
- `annotation`
- `created_by`
- `created_at`

### `testing_suites`
- `id`
- `tenant_id`
- `name`
- `description`
- `configuration` (JSONB)
- `status`
- `created_by`
- `updated_at`

### `testing_suite_cases`
- `id`
- `tenant_id`
- `suite_id`
- `scenario_id`
- `scenario_version_id`
- `order_index`
- `configuration` (JSONB)

### `testing_suite_runs`
- `id`
- `tenant_id`
- `suite_id`
- `target_agent_version_id`
- `baseline_run_id` nullable
- `status`
- `run_config` (JSONB)
- `summary` (JSONB)
- `started_at`
- `ended_at`
- `created_by`

### `testing_suite_run_cases`
- `id`
- `tenant_id`
- `suite_run_id`
- `scenario_version_id`
- `session_id` nullable
- `status`
- `attempt`
- `result_summary` (JSONB)
- `error_summary` nullable
- `started_at`
- `ended_at`

### Database requirements
- Tenant isolation on every tenant-owned record.
- Foreign keys and appropriate indexes.
- Transactional lifecycle changes.
- Immutable snapshots for test configuration, scenario version and agent version.
- Audit trail for sensitive changes and exports.
- Apply row-level security if the existing platform architecture uses it.
- Do not store raw audio by default. If stored, use explicit permission, retention, encryption and access controls.

---

## 18. Frontend Architecture (Suggested)

```text
frontend/
  app/
    testing-lab/
      page.tsx
      new/page.tsx
      sessions/page.tsx
      sessions/[sessionId]/page.tsx
      scenarios/page.tsx
      scenarios/[scenarioId]/page.tsx
      suites/page.tsx
      suites/[suiteId]/page.tsx
      results/page.tsx
      compare/page.tsx
      settings/page.tsx
  components/testing-lab/
    TestingLabOverview.tsx
    AgentVersionSelector.tsx
    TestModeSelector.tsx
    TestSessionSetup.tsx
    ScenarioBuilder.tsx
    ScenarioScriptEditor.tsx
    TestSessionConsole.tsx
    TranscriptTimeline.tsx
    VoiceSimulationControls.tsx
    RuntimeEventInspector.tsx
    KnowledgeRetrievalInspector.tsx
    SessionMetricsPanel.tsx
    EvaluationPanel.tsx
    TestSuiteBuilder.tsx
    TestSuiteRunner.tsx
    SuiteRunSummary.tsx
    VersionComparison.tsx
    TestReportExport.tsx
    TestAnnotations.tsx
    SafetyConfirmation.tsx
```

### UX requirements
- Responsive desktop/tablet/mobile layout.
- Keyboard navigation.
- Clear focus states and accessible labels.
- Loading, empty, error and partial-result states.
- Confirm destructive actions.
- Avoid displaying sensitive data by default.
- Stable UI during streaming; do not render every telemetry event as a disruptive notification.
- Use real backend state; no hardcoded fake session metrics in production UI.

---

## 19. Backend Architecture (Suggested)

```text
backend/
  testing/
    routes/
      sessions.py
      scenarios.py
      suites.py
      evaluations.py
      comparisons.py
      capabilities.py
    services/
      session_service.py
      simulation_service.py
      scenario_service.py
      suite_runner.py
      evaluation_service.py
      comparison_service.py
      retrieval_inspector.py
      event_service.py
      report_service.py
      test_safety_service.py
    adapters/
      runtime_adapter.py
      audio_simulation_adapter.py
      evaluator_adapter.py
    models/
      testing_session.py
      scenario.py
      suite.py
      evaluation.py
    schemas/
    repositories/
    policies/
    workers/
```

### Backend requirements
- Integrate with Phase 8 runtime using supported session contracts.
- Reuse Phase 9 retrieval services; do not create a separate duplicate KB engine.
- Use immutable Phase 10 agent snapshots.
- Reuse Phase 11 voice profile versions and compatibility validation.
- Separate test-session authorization and context from production call authorization.
- Enforce test sandbox and mock-tool policies.
- Use queue/workers for suite execution.
- Handle cancellation, retries, timeouts and idempotency.
- Redact sensitive event and report data.
- Provide structured logs and correlation IDs.

---

## 20. Test Sandbox & Safety Controls

The Testing Lab must be isolated from production side effects.

### Required safeguards
- Test sessions must be marked as test/simulation in records and UI.
- No real outbound calls from Testing Lab by default.
- No real customer phone numbers required; use synthetic/test data.
- Real provider integration tests only through approved provider sandbox/test credentials.
- Mock external tools by default.
- Block payment, messaging, account-changing and other consequential tools unless an explicitly approved sandbox adapter is selected.
- Separate test secrets from production secrets.
- Explicitly label any integration that may cause an external side effect.
- Prevent accidental use of production campaign/dialing APIs.
- Enforce quotas, concurrency, duration and cost limits.
- Session stop/cancel must be available.
- Log safety-policy blocks and configuration violations.
- Enforce consent, opt-out and privacy behavior in scenarios and runtime.
- Provide synthetic fixtures and redaction.
- Do not allow scenario text to override platform-level safety rules.

---

## 21. Security, Privacy & Compliance

- Tenant isolation for sessions, scenarios, suite runs, events, transcripts, retrieval records, reports and exports.
- RBAC and server-side permission checks.
- Audit logs for session access, export, deletion, rubric changes and configuration.
- Encryption in transit and at rest according to platform standards.
- Provider secrets never returned to frontend.
- Redaction of phone numbers, emails, tokens, secrets and sensitive fixture fields.
- Raw audio storage off by default; explicit retention if enabled.
- Transcript retention policy and tenant controls.
- Data export restricted by role and audited.
- Session deletion and retention expiration jobs.
- Safe handling of prompt injection in scenario inputs, retrieved documents and tool outputs.
- Test environment must not be able to access unrelated tenant resources.
- Do not reveal hidden chain-of-thought in evaluation or diagnostic UI.
- AI evaluation output must be labeled as AI-generated and reviewable.
- Respect applicable telecom, consent, privacy and recording laws in test design and actual integrations.

---

## 22. Observability & Metrics

Track real, measured test-lab operational metrics:
- Test sessions started/completed/failed/cancelled.
- Session completion rate.
- Runtime error rate.
- Timeout and retry rate.
- Suite run duration.
- Queue wait and execution time.
- STT/LLM/TTS latency where supported.
- Retrieval latency.
- Barge-in success and cancellation outcome where supported.
- Evaluation completion rate.
- Critical policy failures.
- Test budget and resource consumption.
- Provider-specific error distribution.

### Monitoring
- Structured logs.
- Trace/correlation IDs.
- Health checks.
- Queue/workers monitoring.
- Alerts for repeated failures, resource limits or provider instability.
- No fabricated metrics or misleading “healthy” statuses.

---

## 23. Testing & QA Plan

### Unit tests
- Session state transitions.
- Scenario validation.
- Permission checks.
- Tenant isolation.
- Evaluation rubric calculations.
- Event redaction.
- Idempotency.
- Suite-run state transitions.
- Cancellation and timeout behavior.

### Integration tests
- Phase 8 runtime adapter.
- Phase 9 retrieval inspector.
- Phase 10 agent/version snapshot.
- Phase 11 voice profile compatibility.
- Mock tools and sandbox integration.
- Session persistence.
- Suite queue and worker.
- Evaluation persistence.
- Report generation and export.

### Functional tests
- Create and run text test.
- Create and run voice test with supported provider.
- Start scenario test.
- Run test suite.
- Cancel session and suite.
- Reset session.
- Inspect transcript and events.
- Inspect retrieval evidence.
- Evaluate and review.
- Compare versions.
- Export a permitted report.
- Verify access control for every flow.

### Security tests
- Cross-tenant ID access.
- Unauthorized transcript access.
- Unauthorized exports.
- Tool execution boundary.
- Production endpoint access from test context.
- Prompt injection / malicious scenario.
- Secret and sensitive-data redaction.
- Retention and deletion.
- Rate limits and abuse controls.

### Reliability tests
- Provider unavailable.
- STT failure.
- LLM timeout.
- TTS failure.
- Retrieval unavailable.
- Worker crash.
- Queue retry.
- Session cancellation during streaming.
- Barge-in during generated audio.
- Duplicate requests.
- Partial result persistence.

### UX / accessibility
- Keyboard-only operation.
- Screen-reader labels.
- Responsive layout.
- Error and empty states.
- Clear simulation/test labeling.
- Audio controls and permission states.
- No autoplay without user action.

---

## 24. Phase 12 Subphases — Sequential Implementation

### 12.1 Testing Lab Architecture & Workspace
- Establish routes, workspace navigation and layout.
- Define permissions and data contracts.
- Implement overview and empty states.
- Create API/service architecture and migrations.
- Add tenant isolation and audit foundations.
- **Deliverable:** functional Testing Lab shell and architecture.

### 12.2 Agent Selection, Version Snapshots & Test Setup
- Agent/version selection.
- Immutable configuration snapshot.
- Mode and capability validation.
- Test configuration and safe launch confirmation.
- **Deliverable:** new-test workflow.

### 12.3 Scenario Builder & Test Fixtures
- Scenario CRUD and lifecycle.
- Caller persona and objectives.
- Scripted turns and expected behavior.
- Fixture management and validation.
- **Deliverable:** reusable scenario library.

### 12.4 Text Simulation Console
- Conversation console.
- Manual caller input.
- Script execution.
- Transcript timeline.
- Session lifecycle and reset.
- **Deliverable:** working text test simulation.

### 12.5 Voice Simulation & Audio Controls
- Browser audio input and permission handling.
- Streaming audio bridge, transcript and output where supported.
- Audio playback and interruption testing.
- Capability warnings and error handling.
- **Deliverable:** controlled voice test mode.

### 12.6 Runtime, Knowledge & Voice Diagnostics
- Event inspector.
- Retrieval evidence.
- STT/LLM/TTS and turn metrics.
- Tool/mocked-tool inspection.
- Safe diagnostic display.
- **Deliverable:** actionable session debugging panel.

### 12.7 Evaluations, Rubrics & Test Results
- Evaluation rubrics.
- Deterministic and optional AI-assisted evaluation.
- Evidence-linked scores.
- Critical failure handling.
- Reviewer workflow and annotations.
- **Deliverable:** session evaluation and result detail.

### 12.8 Test Suites, Regression & Version Comparison
- Suite builder.
- Batch runner and queue.
- Case statuses, retry and cancel.
- Baseline comparison.
- Regression report.
- **Deliverable:** repeatable regression testing.

### 12.9 Security, Reliability, QA & Sign-Off
- Security and privacy controls.
- Tenant-isolation testing.
- Sandbox boundary tests.
- Reliability, accessibility and UX tests.
- Documentation and handover.
- Fix all blocker/critical issues and obtain sign-off.
- **Deliverable:** Phase 12 production-ready module, subject to platform launch gates.

---

## 25. Acceptance Criteria

Phase 12 is not considered complete until all applicable criteria pass:

- [ ] Testing Lab navigation and overview are functional.
- [ ] Authorized users can select tenant-scoped agents and immutable versions.
- [ ] Test session snapshots are persisted and reproducible.
- [ ] Text simulation works end-to-end with Phase 8 runtime.
- [ ] Voice simulation works for validated capabilities or unsupported features are accurately disabled.
- [ ] Scenarios can be created, validated, saved, revised and reused.
- [ ] Test fixtures and mock tools are available for safe testing.
- [ ] Transcript, event and retrieval inspectors are functional.
- [ ] Diagnostics never expose hidden chain-of-thought or secrets.
- [ ] Evaluation rubrics produce evidence-linked results.
- [ ] Critical policy failures are surfaced and not masked by aggregate score.
- [ ] Test suites can run, cancel, retry (where configured) and persist results.
- [ ] Version comparison warns about non-comparable configurations.
- [ ] Reports/export are permission-controlled, redacted and marked as simulation.
- [ ] Test Lab cannot accidentally execute production calls or consequential actions.
- [ ] Tenant isolation, RBAC and audit tests pass.
- [ ] Retention/deletion and privacy controls are verified.
- [ ] Reliability, accessibility and responsive UX checks pass.
- [ ] No unresolved blocker/critical security or functional defects remain.
- [ ] Phase 12 sign-off documented before Phase 13 begins.

---

## 26. Developer Execution Rules

1. Implement **12.1 → 12.9 sequentially**; do not jump ahead.
2. Before each subphase, inspect the existing codebase and phases 8–11; reuse established patterns.
3. Do not duplicate agent, knowledge-base, voice-profile or runtime systems.
4. Do not replace real backend integration with hardcoded mock data in production UI.
5. Mocks are permitted only for clearly isolated development/test fixtures.
6. Keep test execution isolated from production call and campaign APIs.
7. Use immutable snapshots for agent/scenario/test configuration.
8. Implement tenant isolation and authorization at the API/data layer.
9. Document migrations, APIs, environment variables, configuration and operational dependencies.
10. Run unit, integration, functional and security tests for each subphase.
11. Resolve defects and update the subphase checklist before moving forward.
12. Maintain a progress log, evidence of tests and explicit sign-off.
13. Do not start Phase 13 until Phase 12 acceptance criteria are verified and signed off.

---

## 27. Phase 12 Sign-Off Template

**Phase:** 12 — AI Call Testing Lab  
**Implementation status:** Pending / In Progress / Complete  
**Subphases:** 12.1–12.9  
**Build / commit:**  
**Environment:**  
**Test evidence location:**  
**Known limitations:**  
**Critical / blocker defects:**  
**Security review:** Pass / Fail / Pending  
**Tenant isolation review:** Pass / Fail / Pending  
**QA review:** Pass / Fail / Pending  
**Product sign-off:** Pass / Fail / Pending  
**Approved to proceed to Phase 13:** Yes / No

---

## 28. Final Expected Outcome

The completed Phase 12 should provide a reliable, isolated and professional **AI Call Testing Lab** that lets teams validate an AI agent's conversation behavior, knowledge grounding, voice/runtime performance, policy compliance and configuration quality before operational deployment.

It must function as a real testing and regression system—not merely a chat demo—and must preserve the fixed KVL AI CALL roadmap and phase sign-off process.
