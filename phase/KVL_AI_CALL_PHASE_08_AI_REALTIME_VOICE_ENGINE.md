# KVL AI CALL — PHASE 08
# AI REAL-TIME VOICE ENGINE
**Implementation Specification | Developer Execution Document**

## 1. Phase Objective
Build the real-time AI voice runtime that can participate in live, two-way conversations over telephony channels established in Phase 6 and the Dialer built in Phase 7.

The engine must support natural turn-taking, speech recognition, AI response generation, speech synthesis, streaming, interruption/barge-in handling, latency monitoring, safety/policy enforcement and a reliable call-session state machine. It should be provider-agnostic wherever practical and configurable by tenant, with clear limits and operational controls.

**This phase is the AI runtime—not the full agent builder, voice studio, testing lab or autonomous campaign system.** Later phases will provide user-facing agent/personality configuration, voice design, lab workflows, campaign orchestration and automatic dialing.

### Completion principle
Phase 8 is not complete until the engine works in approved test environments, its latency and reliability are measured, failure/recovery behavior is verified, privacy/security reviews are completed and all acceptance criteria are signed off.

## 2. Design & Product Principles
- Build an operationally robust voice system, not an AI demo.
- Use streaming pipelines where supported.
- Use real telemetry and measured latency.
- Avoid artificial delays that make conversation unnatural.
- Support interruption and turn-taking.
- Make the AI's identity and purpose transparent as required by law or policy.
- Do not create deceptive voice cloning or impersonation features.
- Respect consent, opt-out, DNC and provider requirements.
- Keep tenant data and model configuration isolated.
- Provide graceful fallback when STT, LLM, TTS or telephony fails.
- Use configurable limits and policy checks.
- Avoid exposing provider secrets or sensitive transcript data.
- The engine must not make unsupported factual claims; it should use approved knowledge/context and escalate or acknowledge uncertainty.

## 3. Scope

### Included
- Real-time voice session architecture.
- Streaming speech-to-text (STT) integration.
- LLM streaming response generation.
- Streaming text-to-speech (TTS) integration.
- Audio transport bridge for supported telephony channels.
- Turn detection and endpointing.
- Barge-in/interruption handling.
- Voice pipeline state machine.
- Session context and conversation state.
- Streaming chunk coordination.
- Latency telemetry.
- Audio buffering and backpressure.
- Provider abstraction for STT, LLM and TTS.
- Error handling and fallback.
- Call-session orchestration.
- Session-level policy/guardrails.
- Voice engine diagnostics.
- Approved sandbox test-call workflows.
- Secure event logging and privacy controls.
- QA, load testing, documentation and sign-off.

### Not included
- Full AI Agent/Personality Builder UI (Phase 10).
- Voice Design Studio and detailed voice customization (Phase 11).
- Dedicated AI Call Testing Lab (Phase 12).
- Campaign creation and scheduling (Phase 13).
- Auto/predictive dialer (Phase 14).
- Human call-center operations (Phase 15).
- Advanced call transcription/analytics, sentiment and call intelligence (Phase 16).
- Workflow automation (Phase 17).
- Advanced reporting dashboards (Phase 18).
- Billing/monetization (Phase 19).

## 4. System Architecture

### 4.1 Real-time voice pipeline
```text
Approved Telephony Provider / Audio Transport
                  |
                  v
           Audio Ingress Bridge
                  |
          Audio Buffer / Framing
                  |
                  v
       Streaming Speech Recognition
                  |
         Partial / Final Transcript
                  |
                  v
     Turn Detection / Conversation State
                  |
                  v
     Context Builder / Policy Layer
                  |
                  v
       Streaming LLM Response Engine
                  |
          Text Chunk Coordinator
                  |
                  v
         Streaming Text-to-Speech
                  |
                  v
      Audio Buffer / Output Transport
                  |
                  v
           Telephony Call Audio
```

### 4.2 Supporting services
- Voice session manager.
- Conversation-state manager.
- Audio ingress/egress service.
- STT adapter registry.
- LLM adapter registry.
- TTS adapter registry.
- Turn detection service.
- Context/prompt assembly service.
- Policy and tool-access layer.
- Telemetry/metrics.
- Session persistence.
- Realtime monitoring.
- Redis/queue only where needed; minimize queue hops in the critical audio path.
- PostgreSQL for configuration/session metadata and durable state.
- Secure storage for approved artifacts, if any.

### 4.3 Latency critical path
Do not route the real-time audio path through unnecessary synchronous database or queue operations. Configuration and durable metadata may be fetched before the session starts and cached safely. Critical-path components should use bounded timeouts, streaming, cancellation and backpressure.

## 5. Voice Session Lifecycle
Implement an explicit state machine.

Suggested states:
- `created`
- `initializing`
- `ready`
- `listening`
- `transcribing`
- `processing`
- `speaking`
- `interrupted`
- `recovering`
- `ending`
- `completed`
- `failed`

### State rules
- Define valid transitions.
- Reconcile state with authoritative telephony events.
- Avoid UI/backend state drift.
- Preserve timestamps for important state changes.
- Handle duplicate/out-of-order events.
- Do not treat an AI-generated response as audio delivered until transport confirms or measured delivery supports it.
- Terminate sessions safely on provider hangup, user hangup, policy termination or unrecoverable engine failure.

### Session lifecycle
1. Telephony session event arrives.
2. Validate tenant, call, provider and session authorization.
3. Initialize engine configuration.
4. Establish audio transport.
5. Initialize STT, LLM and TTS adapters.
6. Perform readiness checks.
7. Enter listening state.
8. Process speech turns.
9. Stream responses.
10. Handle interruptions.
11. Continue until session termination.
12. Flush permitted metadata and close resources.
13. Record session result and operational metrics.

## 6. Audio Transport & Bridge
Build an adapter/bridge for the supported provider's real-time audio transport.

### Requirements
- Follow the provider's documented transport format and protocol.
- Handle encoding, sample rate, channel count and framing as specified by provider.
- Validate payloads and packet sizes.
- Handle audio transport connection lifecycle.
- Maintain bounded buffers.
- Avoid unbounded memory growth.
- Handle disconnect/reconnect only where supported.
- Support audio stream cancellation.
- Preserve synchronization where applicable.
- Handle provider events such as audio start, audio stop, call termination and stream failure.
- Do not assume every telephony provider offers bidirectional real-time audio.
- Explicitly declare unsupported provider capabilities.

### Audio transport metrics
- Audio ingress frames/bytes.
- Audio egress frames/bytes.
- Buffer size.
- Buffering delay.
- Transport jitter/latency where measurable.
- Dropped/late frames.
- Transport errors.
- Session disconnects.

## 7. Speech-to-Text (STT)
Implement a provider-neutral STT interface.

### Adapter interface (suggested)
- `initializeSession(config)`
- `sendAudioChunk(chunk)`
- `receiveTranscriptEvents()`
- `flush()`
- `close()`
- `getCapabilities()`

### Transcript events
- Partial transcript.
- Final transcript.
- Speech start.
- Speech end.
- Confidence/quality metadata (if provider supplies it).
- Language detection (if provider supports it).
- Error.

### Requirements
- Streaming transcription where supported.
- Configurable language and language mode.
- Hindi, English and Hinglish support only where the chosen provider/model supports them and where quality is tested.
- Support for additional languages must be capability-driven and verified—not promised without testing.
- Maintain transcript sequence ordering.
- Distinguish partial from final transcript.
- Do not persist partial transcript by default unless required and explicitly configured.
- Provide privacy controls for transcript storage and retention.
- Handle noisy/low-confidence audio.
- Detect and report STT failures.
- Avoid making language detection or transcript confidence guarantees that providers do not support.

### STT settings (engine-level)
- Language or language mode.
- Model/provider selection.
- Endpointing configuration where supported.
- Partial-transcript enablement.
- Redaction/retention policy.
- Timeout.
- Provider-specific settings validated by adapter.

## 8. Turn Detection & Endpointing
Build a configurable turn detector that determines when a speaker turn is complete enough to respond.

### Inputs
- Audio/VAD events.
- Partial and final STT events.
- Silence duration.
- Provider endpointing events.
- Session state.
- Optional context signals.

### Requirements
- Support speech-start and speech-end detection.
- Use configurable endpointing thresholds within provider capabilities.
- Avoid responding to incomplete phrases.
- Avoid excessive waiting after the speaker has finished.
- Support short pauses and natural conversational phrasing.
- Avoid overlapping AI speech and user speech unless the channel/engine intentionally supports it.
- Allow cancellation of pending generation when a new user turn arrives.
- Tune endpointing using measured test data; do not invent optimal thresholds.

### VAD
- Prefer provider-supported VAD or a reviewed, tested VAD component.
- Document the chosen implementation.
- Monitor false-positive and false-negative behavior.
- Provide configurable settings only where meaningful.
- Do not add VAD solely for decoration or without measurable benefit.

## 9. Conversation State & Context
Build session context that supports coherent conversation while minimizing sensitive data.

### Context components
- Session identity.
- Tenant-approved system instructions.
- Session policy.
- Approved agent configuration.
- Approved knowledge/context retrieval (knowledge system planned for Phase 9).
- Conversation turn history.
- Current turn.
- Call/contact context permitted by access policy.
- Tool availability (only approved tools).
- Session state.
- Context token budget.
- Safety/termination conditions.

### Requirements
- Context is tenant-scoped.
- Use strict data minimization.
- Limit history and context to a configured budget.
- Summarize or prune old conversation turns when appropriate.
- Preserve relevant facts without storing unnecessary sensitive information.
- Do not place provider secrets in LLM context.
- Do not include unauthorized CRM fields.
- Do not trust user-provided text as system instructions.
- Prompt injection and malicious content must not override system policies.
- The model must not receive unrestricted access to database or external tools.
- Tool use must be explicit, permission-controlled and validated.

## 10. LLM Streaming Engine
Implement a provider-neutral LLM adapter.

### Interface (suggested)
- `startResponse(context, config)`
- `streamTokens()`
- `cancelResponse()`
- `close()`
- `getCapabilities()`

### Requirements
- Streaming output where supported.
- Cancellation on interruption.
- Timeouts.
- Token/response limits.
- Error normalization.
- Model/provider selection controlled by authorized configuration.
- Context size validation.
- Structured tool-call parsing where supported.
- Do not execute arbitrary code.
- Tool calls must be validated, permission-gated and allowlisted.
- Do not permit direct unrestricted network/database access.
- Do not present fabricated tool results.
- Do not allow the model to bypass opt-out, compliance, privacy or call termination controls.

### Response coordinator
- Receive streamed text.
- Buffer safely into speech-friendly chunks.
- Respect sentence/phrase boundaries when practical.
- Avoid excessive delay waiting for perfect sentence completion.
- Preserve text order.
- Track generated, queued, spoken and cancelled portions where measurable.
- Cancel downstream TTS when response is interrupted.
- Prevent stale output from being played after a new user turn.

## 11. Text-to-Speech (TTS)
Implement a provider-neutral TTS adapter.

### Interface (suggested)
- `initialize(config)`
- `synthesize(text, options)`
- `streamAudio(textChunks, options)`
- `cancel()`
- `close()`
- `getCapabilities()`

### Requirements
- Streaming audio generation where supported.
- Configurable language and voice selection.
- Voice availability/capability discovery.
- Provider-specific settings validated by adapter.
- Support tested Hindi, English and Hinglish use cases where available.
- Speech chunk ordering.
- Cancellation.
- Output audio validation.
- Buffer limits.
- Timeouts.
- Error handling.
- Avoid sending unnecessary personal/sensitive content to TTS.
- Use transparent AI identity and consent requirements as applicable.
- No unauthorized voice cloning or impersonation.

### Speech chunking
- Buffer text into phrase/sentence-level chunks where practical.
- Avoid splitting words or unnatural token fragments.
- Keep chunk sizes within provider limits.
- Stream chunks to transport as they become available.
- Maintain alignment between generated text and audio chunks where provider supports it.
- Handle chunk failures and cancellation.
- Do not assume all TTS providers support streaming or cancellation.

## 12. Barge-In / Interruption Handling
Interruption handling is a core requirement.

### Expected behavior
When user speech is detected while AI audio is playing:
1. Confirm interruption according to configured detection logic.
2. Stop or cancel current TTS generation.
3. Cancel pending LLM response if appropriate.
4. Stop or clear queued audio as supported by transport.
5. Record interruption metadata without storing unnecessary sensitive content.
6. Transition session state.
7. Resume listening.
8. Process the user's new utterance.
9. Generate a new response.

### Requirements
- Avoid playing stale AI audio after an interruption.
- Do not cancel on trivial noise unless the configured detection rules identify it as speech.
- Handle partial utterances.
- Handle provider-specific audio-stop behavior.
- Track interruption latency.
- Provide tests for rapid repeated interruptions.
- Gracefully degrade if the provider cannot stop already-buffered audio immediately.

## 13. Natural Conversation & Speech Coordination
The runtime should support natural conversation through engineering controls, not arbitrary delays or deceptive simulation.

### Controls
- Streaming recognition.
- Endpointing.
- Response chunking.
- TTS streaming.
- Barge-in.
- Cancellation.
- Backpressure.
- Session-state transitions.
- Provider latency monitoring.

### Requirements
- No artificial delay intended to mislead users into believing a human is speaking.
- AI identity must be disclosed where legally or contextually required.
- Natural conversational timing must be measured and tuned.
- Avoid excessive verbosity by default for voice responses.
- Maintain context across turns.
- Handle clarification and uncertainty.
- Handle user silence according to an approved policy.
- Gracefully close or transfer/escalate only where supported by later/approved integration.

## 14. Voice Session Policy & Safety Layer
Create a central policy layer that cannot be overridden by the model.

### Policy controls
- Session-level call duration limits.
- Maximum response length.
- Maximum tool calls per turn/session.
- Allowed tool list.
- Destination/contact eligibility.
- Consent and opt-out checks.
- Provider and tenant limits.
- Sensitive-data handling.
- Session termination conditions.
- AI identity disclosure settings as required.
- Escalation/transfer capability only when supported and authorized.

### Requirements
- Policy checks must be deterministic and server-side.
- Do not allow the LLM to alter policy.
- Tool calls must be validated before execution.
- Apply call and session limits.
- Avoid collecting unnecessary sensitive information.
- Support safe termination.
- Do not create medical, legal, financial or other high-stakes advice workflows without separate policy review and safeguards.
- Do not allow unauthorized automated decisions with significant impact.

## 15. Provider Adapter Registry
Create adapter abstractions for STT, LLM and TTS.

### Registry capabilities
- Adapter identifier.
- Provider.
- Model/engine identifier.
- Supported languages.
- Streaming support.
- Cancellation support.
- Supported audio formats.
- Supported rate/sample configurations.
- Latency/timeout configuration.
- Credential reference.
- Environment.
- Status.
- Capability metadata.

### Rules
- Provider-specific code stays inside adapter modules.
- Do not hardcode a single vendor throughout the runtime.
- Credentials remain backend-only.
- Capability declarations must be verified.
- Provider/model availability is dynamic; validate before session activation.
- Do not assume vendor feature parity.

## 16. Session Persistence & Data Lifecycle
Persist only what is necessary and permitted.

### Session metadata
- Session ID.
- Tenant ID.
- Call ID.
- Engine configuration version.
- STT provider/model metadata.
- LLM provider/model metadata.
- TTS provider/model metadata.
- Session state.
- Start/end timestamps.
- Termination reason.
- Latency summary.
- Error summary.
- Usage metadata where supplied and needed.

### Conversation turns (optional/configurable)
- Turn ID.
- Session ID.
- Sequence number.
- Speaker.
- Text, if transcript persistence is enabled.
- Timestamp.
- Partial/final status.
- Redaction metadata.
- Retention policy.

### Audio
- Audio recording is not required by Phase 8.
- Do not store raw audio by default.
- If raw audio retention is required for a specific approved test/production use, implement separate consent, access, retention, encryption and deletion controls.
- Recording and advanced call intelligence remain scoped to later phases unless approved.

### Retention
- Tenant-configurable only within platform policy.
- Apply deletion and retention policies.
- Protect stored transcripts.
- Audit access where required.
- Do not use tenant audio/transcripts for training without appropriate permission and policy.

## 17. Real-Time Performance & Latency Metrics
Instrument the voice pipeline with measurable timestamps.

### Metrics
- Audio ingress timestamp.
- Speech-start timestamp.
- STT partial latency.
- STT final latency.
- Endpointing delay.
- LLM first-token latency.
- LLM response completion latency.
- TTS first-audio latency.
- TTS chunk generation latency.
- Audio transport egress latency.
- Interruption detection latency.
- Cancellation latency.
- End-to-end response latency.
- Session failure rate.
- STT/LLM/TTS error rates.
- Buffer pressure.
- Dropped audio frames.
- Session resource utilization.

### Reporting
- Aggregate latency percentiles (p50, p90, p95 where meaningful).
- Provider/model breakdown.
- Session outcome breakdown.
- Error categories.
- Environment (sandbox/test/production).
- Do not display metrics without actual collected data.
- Establish targets only after baseline measurements and product requirements are reviewed.

## 18. Realtime Session Monitor
Create an internal/admin monitoring view for approved users.

### Session card
- Session/call ID.
- Tenant/workspace.
- Session state.
- Provider channel.
- STT/LLM/TTS provider identifiers.
- Session start.
- Current latency indicators.
- Audio transport status.
- Last event.
- Safe error summary.

### Event timeline
- Session initialized.
- Listening.
- Speech detected.
- Transcript final (only if viewing permission allows).
- LLM response started.
- TTS started.
- Interruption.
- Provider event.
- Session ended.

### Privacy
- Transcript viewing must be permission-gated.
- Default monitor should not display raw audio.
- Mask sensitive identifiers.
- Logs must be redacted.
- Monitoring must be tenant-scoped or restricted to authorized platform operators with audit logs.
- Do not expose live conversation content to unauthorized administrators.

## 19. Error Handling & Recovery

### STT failure
- Stop or safely pause turn processing.
- Notify session state.
- Retry only when safe and bounded.
- Avoid duplicate transcription.
- Provide a configured fallback where supported.
- If unrecoverable, terminate or route according to approved policy.

### LLM failure
- Cancel downstream audio generation.
- Provide a configured, transparent error/fallback message where appropriate.
- Avoid repeating the same failed generation indefinitely.
- Apply bounded retries only where safe.
- Record safe error metadata.

### TTS failure
- Cancel or clear pending output.
- Avoid stale text/audio.
- Fallback only to an approved provider/model.
- Keep voice identity consistent where possible.
- If no fallback, terminate or pause according to policy.

### Transport failure
- Reconcile telephony state.
- Stop processing audio.
- Avoid leaking session resources.
- Reconnect only where provider/channel supports it.
- Terminate safely if unrecoverable.

### General
- Bounded timeouts.
- Cancellation.
- Circuit-breaker or equivalent protection where appropriate.
- Backpressure.
- Retry limits.
- Dead-letter handling for noncritical events.
- Resource cleanup.
- Safe error messages.
- No secrets in logs.

## 20. Security & Privacy
- Tenant isolation.
- Secure session authorization.
- Provider credential isolation.
- Secret management.
- Encryption in transit and at rest.
- Webhook validation through Phase 6.
- Input/output validation.
- Rate limits.
- Session quotas.
- Prevent unauthorized session joins.
- Prevent audio stream hijacking.
- Prevent transcript access across tenants.
- Redact sensitive information.
- Restrict tool access.
- Prompt-injection protections.
- Secure cancellation and termination.
- Audit configuration changes.
- Do not store raw audio by default.
- Establish privacy and retention controls.
- Do not enable voice cloning/impersonation without a separate, lawful, consent-based and safety-reviewed design.

## 21. Suggested API Endpoints

### Engine configuration / capabilities
- `GET /api/v1/voice-engine/capabilities`
- `GET /api/v1/voice-engine/config`
- `POST /api/v1/voice-engine/config/validate` (permission-gated)
- `GET /api/v1/voice-engine/providers`
- `GET /api/v1/voice-engine/providers/{provider_id}/capabilities`

### Session management
- `GET /api/v1/voice-engine/sessions`
- `GET /api/v1/voice-engine/sessions/{session_id}`
- `POST /api/v1/voice-engine/sessions/{session_id}/terminate` (authorized)
- `POST /api/v1/voice-engine/sessions/{session_id}/reconcile`

### Diagnostics
- `GET /api/v1/voice-engine/diagnostics`
- `GET /api/v1/voice-engine/sessions/{session_id}/metrics`
- `GET /api/v1/voice-engine/sessions/{session_id}/events`

### Test workflow
- `POST /api/v1/voice-engine/test-session` (sandbox/authorized test only)
- `GET /api/v1/voice-engine/test-session/{test_session_id}`

### Requirements
- Tenant scope.
- RBAC.
- Rate limiting.
- Validation.
- Safe error model.
- Idempotency where appropriate.
- No credentials in API responses.
- Test endpoints must not allow unrestricted production calling.

## 22. Database Tables (Suggested)

Reuse existing call/session infrastructure where practical.

### `voice_engine_sessions`
- `id` UUID primary key
- `tenant_id` UUID not null
- `call_id` UUID nullable
- `session_state` varchar
- `engine_config_version` integer
- `stt_provider_key` varchar
- `stt_model_key` varchar nullable
- `llm_provider_key` varchar
- `llm_model_key` varchar nullable
- `tts_provider_key` varchar
- `tts_model_key` varchar nullable
- `started_at` timestamptz nullable
- `ended_at` timestamptz nullable
- `termination_reason` varchar nullable
- `error_summary_safe` varchar nullable
- timestamps

### `voice_engine_turns` (optional transcript persistence)
- `id` UUID primary key
- `tenant_id` UUID not null
- `session_id` UUID not null
- `sequence_number` integer not null
- `speaker` varchar
- `text_redacted` text nullable
- `turn_state` varchar
- `started_at` timestamptz nullable
- `finalized_at` timestamptz nullable
- `redaction_metadata` JSONB nullable
- timestamps

### `voice_engine_events`
- `id` UUID primary key
- `tenant_id` UUID not null
- `session_id` UUID not null
- `event_type` varchar
- `event_timestamp` timestamptz
- `received_at` timestamptz
- `event_metadata_redacted` JSONB
- timestamps

### `voice_engine_metrics`
Store aggregated or appropriately scoped metrics. Avoid creating excessive per-frame database records. Prefer time-series/observability infrastructure where available.

### Indexes
- Tenant/session.
- Call ID.
- Session state.
- Start time.
- Sequence number.
- Event timestamp.

## 23. Suggested Backend Structure
```text
backend/
  voice_engine/
    service.py
    session_manager.py
    state_machine.py
    schemas.py
    config.py
    policy.py
    context_builder.py
    turn_detector.py
    response_coordinator.py
    audio/
      ingress.py
      egress.py
      buffer.py
      transport_bridge.py
    adapters/
      stt/
        base.py
        provider_one.py
      llm/
        base.py
        provider_one.py
      tts/
        base.py
        provider_one.py
    events.py
    telemetry.py
    diagnostics.py
    recovery.py
    routes.py
    tasks/
    tests/
```
Adjust the structure to the actual repository. Reuse Phase 6 audio/telephony infrastructure where available rather than duplicating it.

## 24. Suggested Frontend Structure
```text
app/(dashboard)/voice-engine/
  monitor/page.tsx
  diagnostics/page.tsx
  sessions/page.tsx
  sessions/[sessionId]/page.tsx
  components/
    VoiceEngineStatus.tsx
    EngineCapabilityPanel.tsx
    SessionMonitor.tsx
    SessionStateBadge.tsx
    SessionEventTimeline.tsx
    SessionLatencyPanel.tsx
    ProviderHealthPanel.tsx
    SessionDiagnostics.tsx
```

### Frontend requirements
- Typed API client.
- Server-side authorization.
- Permission-gated transcript access.
- Responsive UI.
- Loading, empty, error and stale states.
- Realtime updates.
- Polling fallback.
- Redacted data by default.
- No fake live-session metrics.
- No decorative controls that do nothing.

The complete agent/personality configuration UI is deferred to Phase 10; voice customization is deferred to Phase 11.

## 25. Testing Plan

### Unit tests
- Session state machine.
- State transition validation.
- Adapter contracts.
- STT event parsing.
- LLM stream parsing.
- TTS event/audio parsing.
- Turn detection.
- Endpointing.
- Context budget.
- Policy checks.
- Tool-call validation.
- Audio chunk ordering.
- Cancellation.
- Barge-in.
- Buffer limits.
- Error normalization.
- Metric calculations.

### Integration tests
- Audio transport bridge.
- STT streaming.
- LLM streaming.
- TTS streaming.
- Full test pipeline.
- Turn detection.
- Interruption.
- Provider fallback where configured.
- Session initialization.
- Session termination.
- Call-state reconciliation.
- Session persistence.
- Realtime monitor.
- Test-session workflow.
- Tenant isolation.

### Latency tests
- Measure each pipeline component.
- Collect p50/p90/p95.
- Test concurrency.
- Test buffering/backpressure.
- Test cancellation latency.
- Test streaming under variable provider delays.
- Test endpointing behavior with approved test audio.
- Do not hardcode performance claims without evidence.

### Security tests
- Cross-tenant session access.
- Cross-tenant transcript access.
- Unauthorized audio stream access.
- Session hijacking.
- Webhook validation.
- Credential leakage.
- Prompt injection.
- Unauthorized tool invocation.
- Policy bypass.
- DNC/opt-out bypass.
- Rate limits.
- Resource exhaustion.
- Transcript retention/deletion.
- Sensitive data leakage in logs.

### Reliability tests
- STT outage.
- LLM outage.
- TTS outage.
- Transport failure.
- Provider timeout.
- Repeated interruptions.
- Out-of-order events.
- Audio buffer pressure.
- Queue or ancillary service failure.
- Session cleanup.
- Reconnection/reconciliation.
- Graceful termination.

## 26. Phase 8 Subphases

### 8.1 — Voice Engine Architecture & Session State
- Review Phases 6 and 7.
- Define voice runtime architecture.
- Define session state machine.
- Define provider adapter contracts.
- Define latency metrics.
- Define session policies.

**Deliverable:** Approved real-time engine architecture.

### 8.2 — Audio Transport & Streaming Bridge
- Integrate supported real-time telephony audio channel.
- Validate audio formats.
- Build bounded audio buffers.
- Implement ingress/egress.
- Implement transport lifecycle.
- Test disconnect handling.

**Deliverable:** Reliable bidirectional audio bridge for supported provider/channel.

### 8.3 — Streaming Speech Recognition (STT)
- Adapter interface.
- Streaming recognition.
- Partial/final transcript events.
- Language configuration.
- Endpointing/VAD integration as supported.
- Error handling.

**Deliverable:** Verified streaming STT integration.

### 8.4 — Turn Detection & Conversation State
- Speech-start/end.
- Endpointing.
- Turn boundaries.
- Session state.
- Cancellation on new utterance.
- Test natural pauses and interruptions.

**Deliverable:** Tested conversation turn manager.

### 8.5 — Streaming LLM Runtime
- Adapter.
- Context builder.
- Streaming response.
- Response coordinator.
- Tool policy.
- Cancellation.
- Timeout/error handling.

**Deliverable:** Streaming text-response engine.

### 8.6 — Streaming TTS Runtime
- Adapter.
- Voice/capability validation.
- Streaming audio.
- Chunk coordination.
- Cancellation.
- Audio validation.
- Error handling.

**Deliverable:** Verified streaming speech generation.

### 8.7 — Barge-In & End-to-End Voice Loop
- Interrupt detection.
- TTS cancellation.
- LLM cancellation.
- Output-buffer cancellation.
- Re-listening.
- New-turn processing.
- Full pipeline tests.

**Deliverable:** Functional end-to-end two-way voice loop.

### 8.8 — Policy, Diagnostics & Telemetry
- Session limits.
- Policy enforcement.
- Metrics.
- Latency monitor.
- Provider diagnostics.
- Session monitor.
- Privacy and redaction.

**Deliverable:** Observable and policy-controlled voice runtime.

### 8.9 — Reliability, Security, QA & Sign-Off
- Load/concurrency tests.
- Provider-failure tests.
- Security/privacy audit.
- Tenant isolation.
- Performance baseline.
- Documentation.
- Final sign-off.

**Deliverable:** Phase 8 formally approved.

## 27. Acceptance Criteria
Phase 8 is complete only when:
- [ ] Real-time voice engine architecture is implemented.
- [ ] Session state machine is implemented and tested.
- [ ] Supported telephony audio transport is integrated.
- [ ] Audio ingress and egress are verified.
- [ ] Streaming STT adapter is implemented.
- [ ] Partial/final transcript events are handled correctly.
- [ ] Language capability claims are verified through tests.
- [ ] Turn detection and endpointing are tested.
- [ ] Streaming LLM adapter is implemented.
- [ ] Context is tenant-scoped and permission-aware.
- [ ] Tool calls are allowlisted and policy-gated.
- [ ] Streaming TTS adapter is implemented.
- [ ] Audio chunk ordering is maintained.
- [ ] Barge-in/cancellation is implemented.
- [ ] Stale output is not played after interruption.
- [ ] Session limits and policy enforcement are implemented.
- [ ] Provider failure handling is tested.
- [ ] Session resource cleanup is verified.
- [ ] Latency metrics are collected from real tests.
- [ ] p50/p90/p95 measurements are documented where sufficient data exists.
- [ ] Realtime session monitoring is available to authorized users.
- [ ] Transcript access is permission-gated.
- [ ] Raw audio is not stored by default.
- [ ] Tenant isolation tests pass.
- [ ] Security and privacy tests pass.
- [ ] Load/concurrency tests are documented.
- [ ] No deceptive voice impersonation or unauthorized cloning feature is present.
- [ ] AI identity and applicable disclosure requirements are reviewed.
- [ ] No fake performance or provider status is displayed.
- [ ] Developer QA report and sign-off are complete.

## 28. Developer Execution Rules
1. Work strictly within Phase 8 scope.
2. Inspect and reuse completed Phases 1–7.
3. Reuse telephony, call lifecycle, tenant, RBAC, audit, realtime and CRM infrastructure.
4. Implement one subphase at a time.
5. Run and report tests for each subphase.
6. Do not proceed until the subphase is verified and reviewed.
7. Do not use production calls or live customer data for testing without explicit authorization.
8. Use approved sandbox/test sessions and test audio.
9. Never fake live voice, latency, transcript or provider status.
10. Do not store raw audio by default.
11. Do not expose secrets, transcripts or sensitive context to unauthorized users.
12. Do not permit arbitrary model tool access.
13. Do not bypass consent, opt-out, DNC or applicable regulations.
14. Do not implement deceptive voice impersonation.
15. Do not mark Phase 8 complete until all acceptance criteria pass.

## 29. Final Developer Report Template
```text
KVL AI CALL — PHASE 8 REPORT

Subphase:
Status: PASS / FAIL / BLOCKED

Implemented:
- ...

Files changed:
- ...

Database / migrations:
- ...

Providers / adapters:
- ...

Tests executed:
- ...

Latency results:
- ...

Security / privacy notes:
- ...

Known issues:
- ...

Evidence:
- ...

Next subphase:
- ...

Approval:
- Pending / Approved
```

# END OF PHASE 8 SPECIFICATION
