# KVL AI CALL — PHASE 18
# ANALYTICS & REPORTS PLATFORM
## Detailed Developer Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 18 — Analytics & Reports  
**Status:** Implementation specification  
**Prerequisite:** Phases 1–17 must be completed, tested and formally signed off.  
**Next phase:** Phase 19 — Billing & SaaS Monetization (blocked until Phase 18 sign-off).

---

## 1. Phase Objective

Deliver a secure, tenant-aware analytics and reporting platform that transforms operational data from CRM, calling, campaigns, auto-dialing, human call center, call intelligence and workflow automation into understandable dashboards, reports, trends and exports.

Analytics must be reliable and explainable: metrics have defined formulas, time boundaries, data sources, permissions and freshness indicators. Dashboard totals should reconcile with source modules. The platform must not present estimates as exact data or AI-generated conclusions as facts.

### Expected capabilities
- Operational dashboard and configurable KPI cards.
- Calls, campaign, agent, AI agent, CRM, workflow and call-intelligence analytics.
- Date, timezone, tenant, campaign, agent, team, provider and other permission-scoped filters.
- Drill-down from summary to permitted underlying records.
- Charts, tables, trends and comparison periods.
- Saved reports and report templates.
- Export and scheduled delivery.
- Data freshness, definitions and reconciliation.
- Access control, audit trail, privacy and retention.

---

## 2. Scope and Boundaries

### In scope
- Analytics dashboard framework.
- Metric definitions and computation.
- Data collection and aggregation pipelines.
- Call and campaign reporting.
- Human call-center and AI-agent performance analytics.
- CRM funnel and lead analytics.
- Workflow analytics.
- Call intelligence reporting.
- Saved reports and filters.
- Export, scheduled reports and delivery.
- Data freshness and reconciliation.
- Tenant-level analytics permissions.

### Out of scope
- Rebuilding operational modules.
- Replacing CRM or call-state source-of-truth records.
- Billing ledger and subscription analytics beyond usage indicators needed operationally; Phase 19 owns billing.
- Unapproved surveillance or invasive employee monitoring.
- Automatically making high-impact employment decisions based on AI scores, sentiment or transcript analysis.
- Presenting inferred emotion or AI sentiment as objectively established fact.

---

## 3. Data Source Integration

Reuse authoritative data from existing modules.

| Module | Analytics source |
|---|---|
| Phase 5 — CRM | Leads, status, tags, owners, tasks, funnel/source metadata |
| Phase 6 — Telephony | Canonical call events, provider and connectivity metadata |
| Phase 8 — AI Voice Engine | AI call session metrics and runtime quality signals |
| Phase 10 — Agent Builder | Agent configuration/version references |
| Phase 11 — Voice Design | Voice configuration/version references |
| Phase 13 — Campaign Management | Campaign configuration, lifecycle, campaign membership |
| Phase 14 — Auto Dialing | Dialing attempts, eligibility/rejection reasons, dispositions and outcomes |
| Phase 15 — Human Call Center | Agent, queue, routing, task, transfer and call records |
| Phase 16 — Call Intelligence | Summary/classification/scorecard/review data within permissions |
| Phase 17 — Workflow Automation | Workflow executions, steps, outcomes, failures, delays and approvals |

Use source module identifiers and documented interfaces. Analytics should not independently mutate source operational records.

---

## 4. Analytics Architecture

Recommended architecture:
1. Source module events and/or transactional outbox.
2. Event ingestion.
3. Schema validation.
4. Tenant-safe normalization.
5. Raw event store or immutable analytics staging (where justified).
6. Aggregation jobs.
7. Analytics tables/materialized views.
8. Query API.
9. Dashboard/report frontend.
10. Export and scheduled-report service.
11. Reconciliation and data-quality checks.

### Architecture principles
- Analytics data is derived, not the operational source of truth.
- Avoid fragile direct cross-module database access.
- Prefer event-driven ingestion plus periodic reconciliation.
- Maintain event version and aggregation version.
- Keep tenant isolation enforced at every stage.
- Define latency targets for near-real-time vs batch metrics.
- Make metric formulas discoverable.
- Build incremental aggregation where practical.
- Provide a controlled backfill/rebuild mechanism.

---

## 5. Metric Definitions and Data Dictionary

Each metric must have a central definition, not separate formulas across UI components.

Metric definition should include:
- Metric identifier.
- Display name.
- Description.
- Formula.
- Source data.
- Inclusion/exclusion rules.
- Time basis.
- Unit.
- Null/missing-data behavior.
- Aggregation method.
- Permission requirements.
- Version.
- Freshness target.
- Validation/reconciliation logic.

### Suggested metrics

#### Call metrics
- Total call sessions.
- Attempted calls.
- Connected calls.
- Calls with no connection.
- Unique leads called.
- Inbound calls.
- Outbound calls.
- AI calls.
- Human-handled calls.
- Average call duration.
- Average connected duration.
- Total talk time.
- Average wait time (where valid).
- Transfer count.
- Calls by disposition.
- Calls by provider.
- Calls by hour/day.
- Call completion rate with clearly defined denominator.

#### AI call metrics
- AI call count.
- Connected AI calls.
- AI call duration.
- Agent version distribution.
- Voice configuration distribution.
- Runtime error rate.
- Handoff to human rate.
- Handoff success rate.
- Call outcomes by agent version.
- Quality indicators, separately labelled.

#### Campaign metrics
- Campaign attempts.
- Unique leads in campaign.
- Eligible leads.
- Ineligible leads.
- Started/paused/completed campaigns.
- Connected calls.
- Outcomes and dispositions.
- Attempts per lead.
- Campaign duration.
- Campaign performance over time.
- Campaign-level cost where a verified cost source is available.

#### Human call-center metrics
- Calls handled by agent/team.
- Calls connected.
- Talk time.
- Wrap-up time (where captured).
- Queue waiting time.
- Transfers.
- Follow-ups created/completed.
- Disposition distribution.
- Service-level metrics only when the policy and denominator are explicitly defined.
- Agent availability/presence time based on approved, clearly documented states.

Do not use a single opaque composite ranking as the default measure of agent quality.

#### CRM metrics
- Leads created.
- Leads by source.
- Leads by funnel.
- Leads by status.
- Lead conversion rate with denominator definition.
- Lead aging.
- Assignment distribution.
- Tasks created/completed/overdue.
- Follow-up completion.
- Duplicate detection metrics.
- Pipeline movement (where the CRM data supports it).

#### Call-intelligence metrics
- Calls eligible for analysis.
- Analysis completed/failed/pending.
- Transcription status.
- Review volume.
- Scorecard completion.
- Criterion-level results.
- AI draft score vs human-reviewed score (separate).
- Category/topic counts.
- Feedback/correction counts.
- Search usage where useful.

Sentiment and emotion-related labels must be treated as uncertain analytical signals and not objective facts or standalone employment-performance measures.

#### Workflow metrics
- Executions created.
- Executions completed.
- Executions failed/cancelled.
- Executions waiting.
- Executions requiring approval.
- Step success/failure.
- Retry volume.
- Execution duration.
- Queue delay.
- Failure by node/action.
- Approval wait time.
- Workflow throughput.

---

## 6. Metric Formula and Counting Rules

Centralize counting rules and document them.

### Examples
- A call session is not necessarily the same as a dialing attempt; report both where the data model distinguishes them.
- A connected call must follow the canonical call-state mapping, not a UI-only status.
- Unique leads called should use a defined tenant-scoped key and date window.
- Duration metrics must identify whether they represent ringing, connected/talk, total session or wrap-up duration.
- Conversion rates must define numerator and denominator and should not divide by zero.
- Transfers may result in multiple call legs; analytics must avoid double-counting the logical call when the metric is session-based.
- Retries/replays should not duplicate aggregate counts.
- Late events should update aggregates according to the documented correction policy.
- Reprocessed intelligence should not create duplicate analysis counts.
- Workflow executions and steps must be counted separately.
- Scheduled reports must use the selected timezone and period boundaries.

---

## 7. Main Analytics Dashboard

### Layout
- KPI summary row.
- Calls trend.
- Connection/ outcome breakdown.
- Campaign performance.
- AI vs human call overview.
- CRM funnel.
- Call-center overview.
- Workflow health.
- Call-intelligence processing/review summary.
- Recent operational alerts or data freshness status.

### Dashboard controls
- Date range.
- Comparison period.
- Timezone.
- Campaign.
- Team.
- Agent.
- AI agent.
- Call direction.
- Provider.
- Call disposition.
- CRM funnel/source.
- Workflow.
- Call-intelligence status.
- Filters should be contextually available and permission-scoped.

### KPI cards
Each card must show:
- Metric value.
- Previous-period value (if selected).
- Change indicator.
- Formula tooltip or definition.
- Data freshness.
- Empty/error state.
- Drill-down action where supported.

Do not use misleading red/green indicators without clear context. Trends should not imply improvement for metrics where higher is not necessarily better.

---

## 8. Analytics Navigation and Pages

Suggested sections:
- Overview.
- Calls.
- Campaigns.
- Auto Dialer.
- AI Agents.
- Human Call Center.
- CRM.
- Call Intelligence.
- Workflow Automation.
- Reports.
- Scheduled Reports.
- Data Quality (admin-only).

---

## 9. Calls Analytics

### Filters
- Date range.
- Call direction.
- AI/human.
- Provider.
- Campaign.
- Agent/team.
- Disposition.
- Call status.
- Duration band.
- Lead source/funnel (if permitted).

### Visualizations
- Calls over time.
- Connection trend.
- Outcome distribution.
- Duration distribution.
- Call volume by hour/day.
- Provider distribution.
- AI vs human.
- Transfers.
- Call status funnel.

### Drill-down
- Table of calls.
- Call record details in permitted modules.
- Transcript/intelligence links only when the user has access.
- Export filtered call list.

---

## 10. Campaign and Auto-Dialer Analytics

### Campaign dashboard
- Campaign overview.
- Attempt and unique-lead counts.
- Eligible/ineligible breakdown.
- Connection/outcome trends.
- Disposition distribution.
- Attempts per lead.
- Campaign status and duration.
- Campaign comparison.

### Auto-dialer operational analytics
- Queued, claimed, started, completed and failed attempts.
- Worker/queue throughput.
- Retry volume.
- Rejected attempts with reason.
- Policy blocks (consent, DNC, schedule, limit) aggregated without exposing unnecessary sensitive details.
- Provider error distribution.
- Stop/pause events.
- Reconciliation discrepancies.

Analytics must not encourage circumventing contact policies by identifying blocked leads for repeated attempts.

---

## 11. AI Agent Analytics

- Calls by published agent version.
- Outcome distribution.
- Connection metrics.
- Average call duration.
- Runtime errors.
- Handoff to human.
- Handoff reason where supported.
- Agent configuration/version comparison.
- Voice configuration comparison.
- AI call-intelligence indicators.
- Trend over time.

### Guardrails
- Use versioned agent identifiers.
- Do not infer that a configuration is superior without valid comparable data.
- Account for sample size and selection bias.
- Display sample size.
- Avoid unsupported causal claims.
- Human review remains available.

---

## 12. Human Call Center Analytics

### Team dashboard
- Calls handled.
- Queue volume.
- Waiting time.
- Transfer volume.
- Follow-up tasks.
- Disposition breakdown.
- Team-level trends.
- Presence distribution/time (where policy allows).

### Agent dashboard
- Call count and duration.
- Follow-up completion.
- Disposition distribution.
- Transfers.
- Review/scorecard information with appropriate access.
- Data and metric definitions.

### Privacy and fairness
- Access to individual performance data requires role-based permission and a documented purpose.
- Avoid ranking agents solely by sentiment, AI score or uncontextualized metrics.
- Account for team, shift, workload, call type and data quality.
- Restrict raw transcript access independently from aggregate metrics.
- No covert monitoring feature is introduced by this phase.

---

## 13. CRM Analytics

### Funnel view
- Lead creation by source.
- Funnel distribution.
- Lead status.
- Conversion stages.
- Aging.
- Assignment distribution.
- Follow-up activity.
- Tasks.
- Campaign attribution where the data supports it.

### Conversion definitions
Each funnel conversion must specify:
- Starting stage.
- Target stage.
- Time window.
- Cohort basis (created date, stage-entry date, etc.).
- Deduplication rule.
- Attribution rule.
- Excluded statuses.

Provide a funnel definition panel so users can understand what each conversion metric represents.

---

## 14. Call Intelligence Analytics

### Dashboard
- Analysis processing status.
- Analysis throughput.
- Failed analysis.
- Transcription completion.
- Reviews completed.
- Scorecard coverage.
- Category/topic trends.
- Human feedback/corrections.
- Quality criterion distribution.

### Scorecards
- Display scorecard version.
- Display AI-generated draft separately from human-reviewed result.
- Display criteria and evidence references where permitted.
- Provide sample size and coverage.
- Avoid treating scores as definitive facts.

### Privacy
- Aggregate results should not reveal transcript content.
- Drill-down requires separate transcript permission.
- Exports of transcript-derived information require explicit permission and audit.

---

## 15. Workflow Analytics

### Dashboard
- Executions by status.
- Success/failure trend.
- Execution duration.
- Step failure.
- Retry.
- Queue delay.
- Approval backlog.
- Workflow comparison.
- Action/integration failure.

### Drill-down
- Workflow version.
- Execution details.
- Step details.
- Redacted error.
- Retry history.
- Approval history.
- Correlation ID.

Workflow analytics should use Phase 17 execution records as the authoritative source.

---

## 16. Reports Builder

Provide a report builder with:
- Report title.
- Description.
- Data domain.
- Metric selection.
- Dimension selection.
- Filter selection.
- Date/time range.
- Grouping.
- Sort.
- Table/chart layout.
- Save.
- Duplicate.
- Preview.
- Export.

### Report templates
- Daily Call Summary.
- Campaign Performance.
- AI Agent Performance.
- Human Call Center Summary.
- CRM Funnel.
- Follow-up Tasks.
- Call Intelligence Review.
- Workflow Execution Health.
- Provider/Telephony Health.
- Operational Summary.

### Builder constraints
- Use supported metric and dimension catalog.
- Validate incompatible combinations.
- Limit query complexity.
- No user-supplied SQL.
- No raw database access.
- No unrestricted data joins.
- Enforce tenant and permission filters.
- Show query/data freshness and report definition.

---

## 17. Saved Reports and Sharing

- Save reports per workspace.
- User-specific and workspace-shared reports.
- Folder/category organization.
- Report owner.
- Permission-controlled sharing.
- Report versioning.
- Duplicate report.
- Archive.
- Report usage audit.
- Optional public link only if security review and access controls explicitly support it; default is no public report link.

---

## 18. Export System

Supported formats may include:
- CSV.
- XLSX (if supported by the export service).
- PDF summary (if supported).
- JSON for authorized integrations.

### Export requirements
- Permission checks.
- Export size limits.
- Background jobs for large datasets.
- Secure download links with expiry.
- Audit.
- Data redaction.
- Export status.
- Failure/retry.
- Tenant isolation.
- Avoid placing sensitive information in filenames or public URLs.
- Do not bypass source-module permissions.
- Exports of transcripts or sensitive fields require separate permissions.

---

## 19. Scheduled Reports

### Scheduling
- Daily.
- Weekly.
- Monthly.
- Custom supported recurrence.
- Timezone.
- Report version.
- Recipients.
- Delivery channel.
- Expiration/disable.
- Preview upcoming delivery.

### Delivery
- In-app notification.
- Email via approved provider.
- Secure report link with expiry.
- Optional attachments only within size and privacy limits.

### Safety
- Revalidate recipients and permissions at delivery time.
- If a recipient's access has changed, do not send restricted content.
- Workspace admin approval for external recipients.
- Audit schedule creation, change, delivery, failure and disable.
- Rate-limit scheduled report delivery.
- Handle DST.

---

## 20. Data Freshness and Quality

### Freshness indicators
- Last source event received.
- Last aggregate update.
- Last successful reconciliation.
- Freshness target.
- Stale/late data warning.

### Data-quality checks
- Event duplication.
- Missing source fields.
- Invalid event order.
- Unmatched call records.
- Duplicate call-leg/session mapping.
- Aggregate mismatch.
- Invalid tenant mapping.
- Unknown status/disposition.
- Late-arriving event.
- Missing campaign attribution.
- Failed backfill.

### Data Quality dashboard
Admin-only:
- Issue type.
- Severity.
- Affected metric/table.
- Source module.
- Detection time.
- Resolution status.
- Safe diagnostic details.
- Reconciliation results.

---

## 21. Aggregation and Performance

### Strategy
- Use database indexes for filtered queries.
- Use pre-aggregated daily/hourly tables for high-volume metrics.
- Avoid heavy report queries on transactional databases.
- Use analytics store/warehouse if volume justifies it.
- Incremental aggregates with correction/rebuild strategy.
- Cache common dashboards with tenant-aware keys.
- Cache invalidation or refresh policy.
- Query limits and pagination.
- Asynchronous export.

### Aggregation grain
Possible dimensions:
- Tenant.
- Date/hour.
- Campaign.
- Agent/team.
- AI agent version.
- Provider.
- Direction.
- Disposition.
- Funnel/source.
- Workflow/version.
- Intelligence status.

Do not create all combinations blindly; use measured demand and cost.

---

## 22. Proposed Data Model

Adapt to current repository and data architecture.

### `analytics_events`
- `id`
- `tenant_id`
- `event_id`
- `source_module`
- `event_type`
- `event_version`
- `occurred_at`
- `received_at`
- `source_record_id`
- `payload_reference_or_safe_payload`
- `dedupe_key`
- `processing_status`

### `analytics_metric_definitions`
- `id`
- `metric_key`
- `version`
- `name`
- `description`
- `formula_document`
- `source_mapping_json`
- `unit`
- `aggregation_method`
- `freshness_target`
- `active`

### `analytics_aggregation_jobs`
- `id`
- `tenant_id`
- `job_type`
- `range_start`
- `range_end`
- `status`
- `attempt_count`
- `started_at`
- `finished_at`
- `error_summary`

### `analytics_daily_call_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json` or normalized dimension columns
- `metric_values_json` or normalized values
- `aggregation_version`
- `updated_at`

### `analytics_daily_crm_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json`
- `metric_values_json`
- `aggregation_version`
- `updated_at`

### `analytics_daily_campaign_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json`
- `metric_values_json`
- `aggregation_version`
- `updated_at`

### `analytics_daily_callcenter_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json`
- `metric_values_json`
- `aggregation_version`
- `updated_at`

### `analytics_daily_intelligence_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json`
- `metric_values_json`
- `aggregation_version`
- `updated_at`

### `analytics_daily_workflow_metrics`
- `tenant_id`
- `metric_date`
- `dimensions_json`
- `metric_values_json`
- `aggregation_version`
- `updated_at`

### `analytics_saved_reports`
- `id`
- `tenant_id`
- `owner_user_id`
- `name`
- `description`
- `report_definition_json`
- `report_version`
- `sharing_mode`
- `created_at`
- `updated_at`
- `archived_at`

### `analytics_report_schedules`
- `id`
- `tenant_id`
- `report_id`
- `report_version`
- `schedule_config_json`
- `timezone`
- `recipient_config_json`
- `delivery_config_json`
- `next_delivery_at`
- `status`
- `created_by`

### `analytics_exports`
- `id`
- `tenant_id`
- `requested_by`
- `report_definition_json`
- `export_format`
- `status`
- `storage_reference`
- `expires_at`
- `created_at`
- `finished_at`

### `analytics_data_quality_issues`
- `id`
- `tenant_id`
- `issue_type`
- `severity`
- `source_module`
- `source_record_reference`
- `diagnostic_json`
- `status`
- `detected_at`
- `resolved_at`

### `analytics_audit_logs`
- `id`
- `tenant_id`
- `actor_user_id`
- `action`
- `resource_type`
- `resource_id`
- `metadata_json`
- `created_at`

---

## 23. API Specification (Proposed)

All endpoints must authenticate, tenant-scope, validate and apply RBAC.

### Dashboard
- `GET /api/v1/analytics/overview`
- `GET /api/v1/analytics/kpis`
- `GET /api/v1/analytics/trends`
- `GET /api/v1/analytics/filters`
- `GET /api/v1/analytics/definitions`

### Domain reports
- `GET /api/v1/analytics/calls`
- `GET /api/v1/analytics/campaigns`
- `GET /api/v1/analytics/auto-dialer`
- `GET /api/v1/analytics/ai-agents`
- `GET /api/v1/analytics/call-center`
- `GET /api/v1/analytics/crm`
- `GET /api/v1/analytics/call-intelligence`
- `GET /api/v1/analytics/workflows`

### Report builder
- `GET /api/v1/analytics/report-catalog`
- `POST /api/v1/analytics/reports/preview`
- `GET /api/v1/analytics/reports`
- `POST /api/v1/analytics/reports`
- `GET /api/v1/analytics/reports/{report_id}`
- `PATCH /api/v1/analytics/reports/{report_id}`
- `POST /api/v1/analytics/reports/{report_id}/duplicate`
- `POST /api/v1/analytics/reports/{report_id}/archive`

### Exports
- `POST /api/v1/analytics/exports`
- `GET /api/v1/analytics/exports`
- `GET /api/v1/analytics/exports/{export_id}`
- `POST /api/v1/analytics/exports/{export_id}/cancel`
- `GET /api/v1/analytics/exports/{export_id}/download` (permission/expiry checked)

### Schedules
- `GET /api/v1/analytics/report-schedules`
- `POST /api/v1/analytics/report-schedules`
- `GET /api/v1/analytics/report-schedules/{schedule_id}`
- `PATCH /api/v1/analytics/report-schedules/{schedule_id}`
- `POST /api/v1/analytics/report-schedules/{schedule_id}/pause`
- `POST /api/v1/analytics/report-schedules/{schedule_id}/resume`

### Data quality/admin
- `GET /api/v1/analytics/data-quality`
- `GET /api/v1/analytics/reconciliation`
- `POST /api/v1/analytics/backfills` (admin only; approval/limits may apply)
- `GET /api/v1/analytics/jobs`

---

## 24. Realtime Events

Reuse existing realtime transport.

Examples:
- `analytics.aggregate.updated`
- `analytics.export.started`
- `analytics.export.completed`
- `analytics.export.failed`
- `analytics.report.delivered`
- `analytics.report.delivery_failed`
- `analytics.data_quality.issue_detected`

Requirements:
- Tenant-filtered.
- Permission-filtered.
- Redacted payloads.
- Reconnect/catch-up strategy.
- Do not expose raw analytics payloads indiscriminately.

---

## 25. Suggested Frontend Structure

Adapt to the existing application.

```text
src/
  app/
    (dashboard)/
      analytics/
        page.tsx
        calls/page.tsx
        campaigns/page.tsx
        auto-dialer/page.tsx
        ai-agents/page.tsx
        call-center/page.tsx
        crm/page.tsx
        call-intelligence/page.tsx
        workflows/page.tsx
        reports/page.tsx
        reports/[reportId]/page.tsx
        scheduled/page.tsx
        data-quality/page.tsx
  components/
    analytics/
      analytics-layout.tsx
      filter-bar.tsx
      date-range-picker.tsx
      kpi-card.tsx
      chart-panel.tsx
      trend-chart.tsx
      breakdown-chart.tsx
      data-table.tsx
      metric-definition-popover.tsx
      freshness-indicator.tsx
      drilldown-link.tsx
      report-builder.tsx
      report-preview.tsx
      saved-report-list.tsx
      export-dialog.tsx
      schedule-report-dialog.tsx
      data-quality-panel.tsx
  lib/
    analytics/
      api.ts
      schemas.ts
      metric-definitions.ts
      filters.ts
      permissions.ts
      formatters.ts
```

### Frontend requirements
- Typed API client.
- Shared filters.
- Metric definitions surfaced in UI.
- Consistent chart/table layouts.
- Accessible charts and tables.
- Export progress and error handling.
- Responsive dashboard.
- Loading, empty, stale and error states.
- Drill-down links with permission checks.
- No misleading optimistic metric updates.

---

## 26. Suggested Backend Structure

```text
backend/
  analytics/
    api/
      dashboard_routes.py
      domain_routes.py
      report_routes.py
      export_routes.py
      schedule_routes.py
      data_quality_routes.py
    services/
      event_ingestion.py
      normalization_service.py
      metric_registry.py
      aggregation_service.py
      query_service.py
      report_builder_service.py
      export_service.py
      schedule_service.py
      reconciliation_service.py
      backfill_service.py
      data_quality_service.py
      audit_service.py
    aggregations/
      calls.py
      campaigns.py
      crm.py
      callcenter.py
      intelligence.py
      workflows.py
    workers/
      aggregation_worker.py
      export_worker.py
      scheduled_report_worker.py
      reconciliation_worker.py
      backfill_worker.py
    schemas/
      event_schemas.py
      metrics.py
      report_definitions.py
      filters.py
    migrations/
```

---

## 27. Security, Privacy and Compliance

- Tenant isolation for ingestion, aggregates, queries, reports, exports and schedules.
- RBAC for individual and aggregate analytics.
- Transcript/recording access must be independently permission checked.
- Secure export storage and expiring links.
- No sensitive payloads in logs.
- Data minimization and retention.
- Audit report creation, sharing, export, schedule and backfill.
- External recipient validation.
- Report query limits.
- No raw SQL.
- No cross-tenant joins.
- No public links by default.
- Fairness safeguards for agent metrics.
- No automatic high-impact decisions from AI scores or sentiment.
- Consent and privacy policy requirements remain governed by operational modules.

---

## 28. Performance, Observability and Reliability

### Performance
- Dashboard response target should be agreed and load-tested.
- Common dashboards use cached/preaggregated data.
- Pagination for detail tables.
- Large exports run asynchronously.
- Queries have timeout and cost limits.
- Avoid expensive real-time joins across operational tables.

### Observability
- Structured logs.
- Trace/correlation IDs.
- Aggregation job metrics.
- Query latency.
- Cache hit rate.
- Export latency.
- Scheduled delivery success.
- Data freshness.
- Reconciliation mismatch.
- Backfill progress.

### Reliability
- Idempotent ingestion.
- Retry with backoff.
- Worker leases.
- Dead-letter handling.
- Rebuild/backfill tools.
- Aggregate versioning.
- Source-to-aggregate reconciliation.
- Late-event correction.
- Export cancellation and expiry.

---

## 29. QA and Testing

### Unit tests
- Metric formula correctness.
- Denominator rules.
- Timezone/date boundaries.
- DST behavior.
- Filter combinations.
- Aggregation grain.
- Deduplication.
- Late-event correction.
- Report validation.
- Query limits.
- Permission logic.
- Export redaction.

### Integration tests
- CRM data.
- Call session and attempt data.
- Campaign data.
- Auto-dialer events.
- Call-center data.
- Call-intelligence data.
- Workflow data.
- Scheduled report delivery.
- Export service.
- Backfill/reconciliation.

### End-to-end tests
- Overview dashboard.
- Date range and filters.
- Drill-down.
- Saved report.
- Report duplication.
- Preview and export.
- Scheduled delivery.
- Pause/resume schedule.
- Data freshness warning.
- Data-quality issue.
- Permission denied states.

### Security tests
- Cross-tenant analytics.
- Unauthorized detail drill-down.
- Export privilege escalation.
- External recipient access.
- Expired download link.
- Transcript leakage.
- Sensitive data in report logs.
- Query complexity abuse.
- Backfill privilege abuse.

### Performance tests
- High-volume tenants.
- Concurrent dashboards.
- Detail table pagination.
- Export load.
- Aggregation backlog.
- Backfill load.
- Cache invalidation.

---

## 30. Subphase Implementation Plan

### 18.1 — Analytics Foundation and Metric Registry
- Analytics domain.
- Metric definitions.
- Tenant context.
- Data source mapping.
- Data dictionary.
- API foundation.

**Gate:** Metrics have documented formulas, sources, units and permissions.

### 18.2 — Event Ingestion and Aggregation
- Event normalization.
- Dedupe.
- Incremental aggregation.
- Aggregation version.
- Reconciliation.

**Gate:** Source-to-aggregate tests and reconciliation pass.

### 18.3 — Main Dashboard
- KPI cards.
- Trend charts.
- Common filters.
- Freshness.
- Drill-down.
- Responsive UX.

**Gate:** Dashboard metric results reconcile and filters work.

### 18.4 — Calls, Campaign and Auto-Dialer Analytics
- Call analytics.
- Campaign analytics.
- Auto-dialer reporting.
- Detail tables.
- Filter and drill-down.

**Gate:** Call/session/attempt counts are verified against source modules.

### 18.5 — AI Agent and Human Call Center Analytics
- AI agent metrics.
- Agent/team metrics.
- Queue/transfer/follow-up metrics.
- Fairness and permission safeguards.

**Gate:** Individual metrics access and aggregate reconciliation pass.

### 18.6 — CRM and Call Intelligence Analytics
- CRM funnel.
- Lead/source/aging/task metrics.
- Intelligence processing/review/scorecard reporting.
- Evidence-aware metric definitions.

**Gate:** CRM cohort and intelligence metrics are tested and permission-scoped.

### 18.7 — Workflow Analytics
- Execution metrics.
- Step outcomes.
- Failure/retry.
- Approval backlog.
- Queue and duration metrics.

**Gate:** Workflow metrics reconcile with Phase 17 records.

### 18.8 — Reports, Exports and Scheduled Delivery
- Report builder.
- Templates.
- Saved reports.
- Exports.
- Scheduling.
- Secure delivery.

**Gate:** Export and schedule permission/expiry/audit tests pass.

### 18.9 — Data Quality, Security, QA and Sign-off
- Admin data-quality dashboard.
- Reconciliation.
- Backfill.
- Load/security tests.
- Documentation.
- Release/rollback.
- Formal sign-off.

**Gate:** Phase 18 formally signed off; Phase 19 remains blocked until approval.

---

## 31. Definition of Done

- [ ] Tenant isolation verified throughout analytics.
- [ ] Metric registry and definitions implemented.
- [ ] Data sources documented.
- [ ] Ingestion and aggregation reliable.
- [ ] Duplicate and late events handled.
- [ ] Reconciliation is available.
- [ ] Dashboard KPIs verified.
- [ ] Common filters work.
- [ ] Calls analytics verified.
- [ ] Campaign and auto-dialer analytics verified.
- [ ] AI agent analytics verified.
- [ ] Human call-center analytics verified.
- [ ] CRM funnel metrics verified.
- [ ] Call-intelligence metrics verified.
- [ ] Workflow analytics verified.
- [ ] Drill-down permissions enforced.
- [ ] Saved report builder works.
- [ ] Export jobs and expiry work.
- [ ] Scheduled reports and recipient validation work.
- [ ] Data freshness displayed.
- [ ] Data-quality issue tracking available.
- [ ] Sensitive data redaction verified.
- [ ] Audit logs implemented.
- [ ] Performance/load tests passed.
- [ ] Security tests passed.
- [ ] Documentation and migration plan completed.
- [ ] Formal Phase 18 sign-off recorded.

---

## 32. Final Developer Instruction

Implement Phase 18 strictly in subphases 18.1 through 18.9. Inspect the existing repository and reuse established UI, auth, tenant middleware, source module contracts, realtime transport, queue, database migrations, reporting and export infrastructure.

Do not duplicate operational records or create inconsistent metric formulas. Establish a centralized metric registry, verify aggregate accuracy and use permission-controlled drill-down. Do not begin Phase 19 until Phase 18 has passed all gates and received formal sign-off.

**Phase 18 objective: deliver a trustworthy, tenant-aware Analytics & Reports platform with verified metrics, operational dashboards, report builder, exports, scheduled delivery, data quality and reconciliation.**
