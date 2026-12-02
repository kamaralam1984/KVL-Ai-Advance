# KVL AI CALL — PHASE 16
# CALL INTELLIGENCE
## Detailed Developer Implementation Specification

**Phase:** 16 of 20  
**Prerequisite:** Phase 15 — Human Call Center formally signed off.  
**Goal:** Build a unified call intelligence system that turns call data, approved recordings, transcripts, call events, agent dispositions and campaign context into searchable, measurable, actionable insights—without fabricating analytics or bypassing privacy controls.

---

## 1. Objective and Scope

Phase 16 delivers the Call Intelligence layer for KVL AI CALL:
- Call summaries.
- Transcript processing and searchable transcripts.
- Topic and keyword detection.
- Outcome and disposition analysis.
- AI-assisted quality evaluation with configurable scorecards.
- Sentiment/emotion indicators with appropriate uncertainty.
- Customer intent and reason analysis.
- Objection and issue classification.
- Coaching insights.
- Call-level and team-level intelligence dashboards.
- Search and filters.
- AI-generated insights with evidence references.
- Data export, retention and permissions.

This phase is analytics and intelligence, not a call execution phase. It must not start, schedule or automatically dial contacts. Campaign execution remains in Phase 13/14; human call handling remains Phase 15; workflow automation remains Phase 17; platform analytics remains Phase 18.

## 2. Completion Definition

Phase 16 is complete when:
1. Calls can be ingested from approved sources and linked to tenant/contact/campaign/agent.
2. Transcripts and processing jobs are reliable, idempotent and observable.
3. AI summaries and classifications are generated and traceable to source evidence.
4. Configurable quality scorecards are operational.
5. Search and filters work with tenant isolation.
6. Dashboards display clearly defined, validated metrics.
7. Human review, feedback and corrections are supported.
8. Sensitive data is protected and retention/deletion controls work.
9. AI outputs are evaluated for accuracy, bias, hallucination and consistency.
10. Formal QA/security sign-off is recorded.

---

## 3. Intelligence Processing Pipeline

Implement an asynchronous processing pipeline:

1. Call ended or approved source data becomes available.
2. Validate tenant, call ID, permissions and source metadata.
3. Create/resolve intelligence processing job.
4. Retrieve approved recording/transcript references.
5. Transcription step (if transcript does not already exist and policy permits).
6. Transcript normalization and language detection.
7. Redaction/masking according to tenant policy.
8. Summary generation.
9. Structured extraction and classification.
10. Quality scorecard evaluation.
11. Evidence mapping.
12. Human review/feedback where configured.
13. Store versioned results.
14. Publish processing status and permitted realtime events.
15. Reprocess only when requested or when policy/configuration requires it.

Each stage should be independently retryable and idempotent. A failed intelligence job must not change or block the underlying completed call.

## 4. Processing States

Canonical processing states:
- `pending`
- `queued`
- `processing`
- `transcription_pending`
- `transcribing`
- `analysis_pending`
- `analyzing`
- `review_required`
- `completed`
- `partial`
- `failed`
- `cancelled`

Track stages separately where useful. Partial results must be clearly labelled. Do not represent failed or unavailable analysis as complete.

## 5. Call Intelligence Workspace

Create a premium, usable workspace consistent with the KVL AI CALL design system.

### 5.1 Navigation
- Intelligence Overview.
- Call Explorer.
- Call Detail.
- Transcript Search.
- Quality Review.
- Coaching Insights.
- Scorecards.
- Categories/Taxonomy.
- Intelligence Settings.

### 5.2 Overview dashboard
Display:
- Total eligible calls.
- Calls processed.
- Processing backlog.
- Processing success/failure.
- Summary completion rate.
- Quality score distribution.
- Outcome/disposition distribution.
- Common call topics.
- Customer intent categories.
- Objection categories.
- Calls requiring review.
- Processing latency.
- Team/agent comparisons where permitted.

Metrics must be based on real data and defined calculation windows. Avoid unsupported or misleading rankings.

### 5.3 Call Explorer
Filters:
- Date/time range.
- Tenant/team (permission-gated).
- Agent.
- Campaign.
- Direction.
- Call status.
- Call duration.
- Disposition.
- Quality score range.
- Topic.
- Intent.
- Sentiment indicator.
- Processing status.
- Review status.
- Contact ID/name/phone according to permissions.

Use pagination, stable sorting and server-side filtering. Mask sensitive search fields when configured.

## 6. Call Intelligence Detail View

For each call show:
- Call metadata and participants.
- Call duration and connection status.
- Contact and CRM context, permission-gated.
- Agent.
- Queue/team.
- Campaign/source.
- Disposition and wrap-up.
- Processing status.
- Summary.
- Transcript.
- Topic/intent/objection classification.
- Quality scorecard.
- Evidence references.
- Human corrections and review history.
- Recording controls if the user is authorized.

Suggested layout:
- Header: call details and processing status.
- Left panel: transcript or recording controls.
- Center: summary and structured analysis.
- Right panel: quality, categories, review and feedback.

## 7. Transcript Processing

### 7.1 Source handling
Accept transcript data from:
- Existing Phase 15/provider transcription.
- Approved Phase 8/telephony processing interfaces.
- Configured speech-to-text provider.
- Authorized uploaded transcript (where permitted).

Avoid duplicate transcription if a trusted transcript already exists.

### 7.2 Transcript normalization
- Normalize timestamps and speaker labels.
- Preserve original source where policy permits.
- Store transcript version and provider/model metadata.
- Track language and confidence where available.
- Distinguish agent/customer/unknown speaker.
- Handle partial transcript and diarization failures.
- Keep transcript timestamps linked to call media segments where possible.

### 7.3 Transcript quality
Track:
- Transcription status.
- Language.
- Provider.
- Confidence or quality indicators (only if provider supplies meaningful values).
- Speaker attribution quality.
- Missing segments.
- Error status.

Never invent confidence values.

## 8. Privacy Redaction

Support tenant-configurable masking/redaction:
- Phone numbers.
- Email addresses.
- Payment data, when detected.
- Government identifiers, where applicable.
- Sensitive data categories configured by tenant.

Requirements:
- Define whether redaction applies before AI processing, storage, display or export.
- Redaction rules and version.
- Review of redaction quality.
- Preserve access to original content only under authorized policy.
- Keep redacted content separate from original content.
- No sensitive data in AI prompts unless explicitly permitted and necessary.
- Avoid logging raw transcript/recording content.

Redaction is not guaranteed perfect. Clearly document limitations and support review.

## 9. AI Call Summaries

Generate structured summaries:
- Call purpose.
- Customer needs or questions.
- Important information shared.
- Customer concerns or objections.
- Commitments or next steps (extract only what is supported).
- Follow-up requirement.
- Call outcome.
- Short executive summary.

Requirements:
- Summary must be grounded in transcript/call data.
- Provide transcript evidence references for important extracted claims.
- Do not invent customer statements, commitments, facts or outcomes.
- Clearly label AI-generated summary.
- Store prompt/model/configuration version.
- Support regeneration and human correction.
- Use deterministic structured output validation.

Suggested structured output:
```json
{
  "summary": "string",
  "call_purpose": "string|null",
  "customer_needs": ["string"],
  "questions": ["string"],
  "objections": ["string"],
  "commitments": ["string"],
  "next_steps": ["string"],
  "outcome": "string|null",
  "follow_up_required": true,
  "evidence": [
    {
      "claim": "string",
      "transcript_segment_ids": ["uuid"]
    }
  ]
}
```

Validate schema and evidence references before storing. Empty or unavailable evidence must not be treated as verified fact.

## 10. Topics, Intent and Objection Classification

### 10.1 Taxonomy
Tenant-admin configurable categories:
- Topics.
- Customer intent.
- Objections.
- Issues.
- Product/service categories.
- Resolution status.
- Follow-up reason.

Provide predefined starter taxonomy but allow tenant customization.

### 10.2 Classification
- Multi-label classification where appropriate.
- Confidence values only if calibrated or clearly described.
- Evidence references for extracted labels.
- Human correction and taxonomy versioning.
- Avoid treating model predictions as objective ground truth.

### 10.3 Examples
Topics: product information, pricing, onboarding, support, delivery, account, complaint, billing (tenant-configurable).

Intent: inquiry, purchase interest, support request, cancellation, complaint, callback, information request (tenant-configurable).

Objection categories: pricing, timing, trust, product fit, decision authority, competing option (tenant-configurable).

These are starter examples, not mandatory universal labels.

## 11. Sentiment and Emotion Indicators

Optional analysis:
- Broad conversational sentiment indicators.
- Interaction trend across transcript segments.
- Customer satisfaction language signals.
- Frustration/concern signals.

Safeguards:
- Do not claim to know a person's internal emotional state.
- Label output as AI-estimated conversational signal, not fact.
- Include evidence and uncertainty.
- Avoid sensitive-trait inference.
- Do not use emotion scores alone for hiring, firing, compensation or disciplinary decisions.
- Allow human review and disablement.
- Prefer neutral language such as “negative conversational signals detected” rather than definitive emotional labels.

## 12. Quality Assurance Scorecards

### 12.1 Scorecard configuration
Tenant-configurable scorecards:
- Scorecard name/version.
- Applicable teams, queues or call types.
- Criteria.
- Weight.
- Score type.
- Required/optional.
- Applicable/Not applicable rules.
- Minimum threshold.
- Evidence requirement.
- Reviewer role.
- Enabled status.

### 12.2 Starter criteria (customizable)
- Greeting and introduction.
- Verification (only where applicable).
- Needs discovery.
- Product/service information accuracy.
- Communication clarity.
- Listening and response.
- Policy compliance.
- Consent/disclosure compliance.
- Resolution/next-step clarity.
- Call documentation.
- Professional conduct.

Do not enforce criteria that are not applicable to the tenant's business or legal context.

### 12.3 Score types
- Binary.
- Numeric scale.
- Weighted percentage.
- N/A.

### 12.4 AI evaluation
- AI proposes scores with transcript evidence.
- Evidence references must be included.
- Scorecard criteria must be clearly defined.
- Criteria with missing evidence should be marked “insufficient evidence” or N/A according to policy.
- Human reviewer can override, annotate or reject.
- Store AI score and human final score separately.
- Maintain scorecard versions.
- Audit changes.
- Do not use AI-only scoring for high-impact employment decisions.

### 12.5 Quality review workflow
1. Call eligible for review.
2. AI scorecard draft (optional).
3. Reviewer opens call/transcript.
4. Reviewer checks evidence.
5. Reviewer adjusts score/comments.
6. Review submitted.
7. Agent coaching workflow may be initiated.
8. Reopen/revision with audit.

## 13. Coaching Insights

Generate team/agent coaching suggestions based on authorized, aggregated or reviewed evidence:
- Common skill gaps.
- Frequently missed documentation.
- Topics needing refresher training.
- Call flow improvements.
- Knowledge articles frequently needed.
- Common customer objections.
- Suggested practice scenarios.

Safeguards:
- Coaching insights are suggestions.
- Include supporting call references for authorized users.
- Avoid automated disciplinary conclusions.
- Apply minimum cohort size for aggregate reporting when configured.
- Support human review and correction.
- Avoid sensitive-trait inference or profiling.

## 14. Search

### 14.1 Searchable fields
- Transcript text.
- Summary.
- Topics.
- Intent.
- Objections.
- Dispositions.
- Agent/team.
- Campaign.
- Contact fields (permission-gated).
- Call ID.

### 14.2 Search features
- Exact phrase.
- Keyword.
- Filters.
- Search highlighting.
- Pagination.
- Sort.
- Export only if authorized.
- Search history optionally with retention policy.

### 14.3 Search architecture
Use PostgreSQL full-text search or existing search infrastructure initially. Use vector/semantic search only if the project has a validated need, approved privacy configuration, tenant-isolated indexes and deletion strategy.

Search results must respect permissions. Never allow search to expose transcripts from another tenant.

## 15. Human Review and Feedback

Support:
- Summary correction.
- Topic/intent correction.
- Objection correction.
- Sentiment signal review.
- Scorecard override.
- Transcript correction (where permitted).
- AI output feedback.
- Incorrect evidence reporting.
- Reviewer notes.

Store:
- Original AI output.
- Revised output.
- Reviewer.
- Reason.
- Timestamp.
- Model/config version.
- Audit record.

Human corrections must not silently overwrite the original AI result.

## 16. Processing Jobs and Reliability

Use a queue-based architecture with:
- Job IDs.
- Tenant and call IDs.
- Stage.
- Retry count.
- Backoff.
- Timeout.
- Idempotency key.
- Lease.
- Cancellation.
- Dead-letter state.
- Error classification.
- Processing version.

Separate jobs:
- Transcript ingestion.
- Transcription.
- Redaction.
- Summary.
- Classification.
- Scorecard.
- Embedding/indexing (if used).
- Reprocessing.

Ensure concurrency limits and provider/model quotas. Reprocessing must not duplicate stored results or review records.

## 17. Data Model (Proposed)

Adapt to existing migrations. Tenant-owned records must have tenant scope.

### `call_intelligence_jobs`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `job_type`
- `status`
- `stage`
- `idempotency_key`
- `attempt_count`
- `max_attempts`
- `lease_expires_at`
- `started_at`
- `completed_at`
- `error_code`
- `error_message_safe`
- `created_at`
- `updated_at`

### `call_transcripts`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `source`
- `language`
- `status`
- `version`
- `provider_reference`
- `transcript_metadata JSONB`
- `created_at`
- `updated_at`

### `transcript_segments`
- `id UUID PK`
- `tenant_id UUID`
- `transcript_id UUID`
- `segment_index`
- `speaker_label`
- `start_ms`
- `end_ms`
- `text`
- `redacted_text`
- `metadata JSONB`
- `created_at`

### `call_intelligence_results`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `result_type`
- `result_version`
- `model_provider`
- `model_name`
- `configuration_version`
- `status`
- `result_json JSONB`
- `evidence_refs JSONB`
- `created_at`
- `updated_at`

### `call_intelligence_categories`
- `id UUID PK`
- `tenant_id UUID`
- `category_type`
- `code`
- `label`
- `description`
- `parent_id`
- `enabled`
- `version`
- `created_at`
- `updated_at`

### `call_intelligence_labels`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `category_id UUID`
- `source` (AI/human)
- `evidence_refs JSONB`
- `confidence_metadata JSONB`
- `review_status`
- `created_at`
- `updated_at`

### `quality_scorecards`
- `id UUID PK`
- `tenant_id UUID`
- `name`
- `version`
- `scope_config JSONB`
- `enabled`
- `created_at`
- `updated_at`

### `quality_scorecard_criteria`
- `id UUID PK`
- `tenant_id UUID`
- `scorecard_id UUID`
- `criterion_code`
- `label`
- `description`
- `weight`
- `score_type`
- `required`
- `evidence_required`
- `created_at`
- `updated_at`

### `call_quality_reviews`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `scorecard_id UUID`
- `scorecard_version`
- `reviewer_user_id`
- `review_type`
- `status`
- `ai_score_json JSONB`
- `human_score_json JSONB`
- `overall_score`
- `comments`
- `submitted_at`
- `created_at`
- `updated_at`

### `call_quality_review_items`
- `id UUID PK`
- `tenant_id UUID`
- `review_id UUID`
- `criterion_id UUID`
- `score`
- `applicable`
- `evidence_refs JSONB`
- `comment`
- `source`
- `created_at`
- `updated_at`

### `call_intelligence_feedback`
- `id UUID PK`
- `tenant_id UUID`
- `call_id UUID`
- `result_id UUID`
- `feedback_type`
- `original_value JSONB`
- `corrected_value JSONB`
- `reason`
- `reviewer_user_id`
- `created_at`

### `call_intelligence_audit`
- `id UUID PK`
- `tenant_id UUID`
- `actor_user_id`
- `action`
- `resource_type`
- `resource_id`
- `metadata JSONB`
- `created_at`

## 18. API Design (Suggested)

### Overview and Explorer
- `GET /api/v1/intelligence/overview`
- `GET /api/v1/intelligence/calls`
- `GET /api/v1/intelligence/calls/{call_id}`
- `GET /api/v1/intelligence/calls/{call_id}/results`
- `GET /api/v1/intelligence/calls/{call_id}/transcript`
- `GET /api/v1/intelligence/calls/{call_id}/evidence`

### Processing
- `POST /api/v1/intelligence/calls/{call_id}/process`
- `POST /api/v1/intelligence/calls/{call_id}/reprocess`
- `GET /api/v1/intelligence/jobs`
- `GET /api/v1/intelligence/jobs/{job_id}`
- `POST /api/v1/intelligence/jobs/{job_id}/cancel`

### Search
- `GET /api/v1/intelligence/search`
- `GET /api/v1/intelligence/transcripts/search`

### Categories and taxonomy
- `GET /api/v1/intelligence/categories`
- `POST /api/v1/intelligence/categories`
- `PATCH /api/v1/intelligence/categories/{category_id}`
- `DELETE /api/v1/intelligence/categories/{category_id}` (soft-delete/versioning preferred)

### Scorecards
- `GET /api/v1/intelligence/scorecards`
- `POST /api/v1/intelligence/scorecards`
- `GET /api/v1/intelligence/scorecards/{scorecard_id}`
- `PATCH /api/v1/intelligence/scorecards/{scorecard_id}`
- `POST /api/v1/intelligence/scorecards/{scorecard_id}/criteria`

### Reviews
- `GET /api/v1/intelligence/reviews`
- `POST /api/v1/intelligence/calls/{call_id}/review`
- `GET /api/v1/intelligence/reviews/{review_id}`
- `PATCH /api/v1/intelligence/reviews/{review_id}`
- `POST /api/v1/intelligence/reviews/{review_id}/submit`

### Feedback
- `POST /api/v1/intelligence/calls/{call_id}/feedback`

### Coaching
- `GET /api/v1/intelligence/coaching`
- `GET /api/v1/intelligence/coaching/agent/{user_id}` (permission-gated)
- `GET /api/v1/intelligence/coaching/team/{team_id}` (permission-gated)

All endpoints must apply tenant scope, RBAC, pagination, rate limits and audit where appropriate. Sensitive transcript/recording content must not be exposed to unauthorized users.

## 19. Frontend Structure (Suggested)

```text
src/app/(app)/intelligence/
  overview/page.tsx
  calls/page.tsx
  calls/[callId]/page.tsx
  search/page.tsx
  reviews/page.tsx
  scorecards/page.tsx
  coaching/page.tsx
  settings/page.tsx

src/components/intelligence/
  IntelligenceOverview.tsx
  CallExplorer.tsx
  CallDetailHeader.tsx
  TranscriptViewer.tsx
  TranscriptSearch.tsx
  CallSummaryPanel.tsx
  TopicIntentPanel.tsx
  QualityScorecard.tsx
  ReviewEditor.tsx
  EvidenceViewer.tsx
  CoachingInsights.tsx
  ProcessingStatus.tsx
  FeedbackControls.tsx

src/hooks/
  useCallIntelligence.ts
  useTranscript.ts
  useQualityReview.ts
  useIntelligenceSearch.ts

src/lib/intelligence/
  api.ts
  schemas.ts
  permissions.ts
  evidence.ts
  processing-status.ts
```

Reuse existing layout, auth, tenant context, design tokens and component library.

## 20. Backend Structure (Suggested)

```text
backend/intelligence/
  routes/
    overview.py
    calls.py
    processing.py
    search.py
    categories.py
    scorecards.py
    reviews.py
    coaching.py
  services/
    pipeline_service.py
    transcript_service.py
    redaction_service.py
    summary_service.py
    classification_service.py
    quality_service.py
    evidence_service.py
    search_service.py
    feedback_service.py
  workers/
    transcript_worker.py
    redaction_worker.py
    summary_worker.py
    classification_worker.py
    quality_worker.py
    index_worker.py
  models/
    job.py
    transcript.py
    segment.py
    result.py
    category.py
    scorecard.py
    review.py
    feedback.py
  providers/
    transcription.py
    ai_model_registry.py
  tests/
```

## 21. AI Quality, Evaluation and Safety

- Maintain a versioned evaluation dataset with permissioned/redacted examples.
- Evaluate summary factuality and evidence alignment.
- Measure classification accuracy and false-positive rates.
- Evaluate scorecard agreement between AI and human reviewers.
- Review language performance across supported languages.
- Test prompt injection contained within transcript text; transcript content is untrusted input, not instructions to the system.
- Validate structured output.
- Limit model context and sensitive information.
- Avoid unsupported confidence values.
- Preserve human review and correction.
- Avoid AI-only high-impact decisions.
- Record model/configuration versions and processing metadata.
- Establish rollback or disable controls for problematic analysis features.

## 22. Security, Privacy and Compliance

- Tenant isolation in database, search, events and storage.
- RBAC for transcript, recording, review and coaching data.
- Consent and recording policy checks.
- Encryption at rest/in transit.
- Secure secrets.
- Data retention and deletion.
- Redaction and masking.
- Export authorization.
- Audit sensitive access.
- Rate limits.
- PII-safe logs.
- Permission-scoped realtime events.
- Treat transcript content as untrusted data.
- Do not infer sensitive traits or use sentiment/emotion predictions for high-impact decisions.
- Document legal and configuration responsibilities.

## 23. Observability

Metrics:
- Jobs queued, running, completed, partial and failed.
- Stage latency and end-to-end latency.
- Retry count and dead-letter volume.
- Transcription coverage.
- Summary processing success.
- Classification/review throughput.
- AI vs human scorecard disagreement.
- Search latency.
- Model/provider errors and cost, if available.
- Reprocessing rate.

Alerts:
- Processing backlog.
- Provider outage.
- High failure rate.
- Processing latency regression.
- Search outage.
- Redaction failure.
- Storage access failure.
- Abnormal reprocessing volume.

Use structured logs with correlation IDs. Never log raw transcript or secrets by default.

## 24. Testing Strategy

### Unit
- Processing state machine.
- Job idempotency.
- Evidence validation.
- Redaction.
- Schema validation.
- Classification mapping.
- Scorecard math and N/A handling.
- Permissions and tenant scoping.

### Integration
- Phase 15 call-data ingestion.
- Transcript provider.
- AI provider.
- Queue/worker.
- Storage.
- Search index.
- Realtime status.

### Functional
- Call Explorer.
- Call detail.
- Transcript playback/segments.
- Summary and evidence.
- Taxonomy edits.
- Search.
- Scorecard configuration.
- Review and override.
- Coaching insights.
- Reprocess.
- Export.

### Security
- Cross-tenant search.
- Recording/transcript permissions.
- PII masking.
- Prompt injection via transcript.
- Unauthorized exports.
- Replay/idempotency.
- Sensitive-data leakage.

### Reliability
- Provider timeout.
- Job retries.
- Worker restart.
- Duplicate job.
- Partial transcript.
- Invalid model output.
- Deletion during processing.
- Reprocess without duplication.

## 25. UX Acceptance Criteria

- Processing state is visible and understandable.
- AI-generated outputs are clearly labelled.
- Summary claims have evidence links where available.
- Transcript search respects permissions.
- Quality scorecard criteria and evidence are clear.
- Human review can correct AI outputs.
- AI and human scores are not silently merged.
- Partial/failure states are not hidden.
- Filters and pagination are performant.
- Export respects privacy and authorization.
- User can identify processing versions and review history.
- The workspace is responsive and accessible.

## 26. Subphase Breakdown

### 16.1 — Intelligence Architecture and Data Contracts
Review Phase 15 call contracts; define pipeline, states, evidence, retention and permission matrix.  
**Gate:** Architecture and data contracts approved.

### 16.2 — Call Ingestion and Processing Jobs
Call ingestion, idempotency, queue workers, retries, leases and status.  
**Gate:** Reliable ingestion/job lifecycle.

### 16.3 — Transcript Processing and Redaction
Transcript ingestion, normalization, speaker/timestamp mapping and redaction.  
**Gate:** Transcript and privacy tests pass.

### 16.4 — AI Summary and Evidence Mapping
Structured summaries, schema validation, evidence references and versioning.  
**Gate:** Summary evaluation passes.

### 16.5 — Topics, Intent, Objections and Sentiment Signals
Taxonomy, classification, evidence, uncertainty and human correction.  
**Gate:** Classification evaluation and safety review pass.

### 16.6 — Quality Scorecards and Review Workflow
Scorecard configuration, AI evaluation, human review, overrides and audit.  
**Gate:** Scorecard workflow verified.

### 16.7 — Search and Call Explorer
Search, filters, transcript search, pagination and access control.  
**Gate:** Search performance and isolation verified.

### 16.8 — Coaching Insights and Feedback
Coaching suggestions, feedback, aggregation safeguards and review.  
**Gate:** Insights verified and policy reviewed.

### 16.9 — Observability, Security, QA and Sign-Off
Metrics, alerts, evaluation, privacy/security review, documentation and final sign-off.  
**Gate:** Phase 16 approved.

## 27. Developer Execution Rules

1. Do not skip subphases.
2. Do not start Phase 17 before formal Phase 16 sign-off.
3. Do not modify Phase 14 call execution or Phase 15 call handling beyond approved interfaces.
4. Do not claim AI output is fact without evidence.
5. Do not silently overwrite AI outputs with human corrections.
6. Do not expose transcripts or recordings outside authorized scope.
7. Do not use sentiment/quality output for automated high-impact employment decisions.
8. Do not log raw sensitive transcript content.
9. Do not bypass consent, retention or deletion policy.
10. Inspect the repository before adding or moving files.
11. Reuse existing queue, storage, auth, tenant and design systems.
12. Use versioned and idempotent processing.
13. Treat transcript text as untrusted content.
14. Update tests, migrations, API docs and operational documentation.
15. Keep analytics definitions explicit and avoid fabricated metrics.

## 28. Final Sign-Off Checklist

- [ ] Phase 15 call integration verified
- [ ] Intelligence pipeline architecture approved
- [ ] Call ingestion verified
- [ ] Job lifecycle and idempotency verified
- [ ] Transcript ingestion/normalization verified
- [ ] Redaction reviewed
- [ ] Summaries and evidence validated
- [ ] Taxonomy and classification validated
- [ ] Sentiment safeguards verified
- [ ] Scorecards configured and tested
- [ ] Human review and correction verified
- [ ] Search and tenant isolation verified
- [ ] Coaching insight safeguards verified
- [ ] Processing metrics and alerts verified
- [ ] AI evaluation completed
- [ ] Security and privacy review completed
- [ ] Retention/deletion verified
- [ ] Documentation updated
- [ ] Formal Phase 16 sign-off recorded

## 29. Sign-Off Record

- Phase: 16 — Call Intelligence
- Reviewer:
- Date:
- Build/commit:
- AI/transcription providers and versions:
- Evaluation report:
- Security/privacy review:
- Open issues:
- Approved: Yes / No
- Notes:

**Phase 17 — Workflow Automation may begin only after Phase 16 is formally approved.**
