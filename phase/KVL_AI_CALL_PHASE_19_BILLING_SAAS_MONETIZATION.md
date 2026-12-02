# KVL AI CALL — PHASE 19
# BILLING & SAAS MONETIZATION
## Detailed Developer Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 19 — Billing & SaaS Monetization  
**Status:** Implementation specification  
**Prerequisite:** Phases 1–18 must be completed, tested and formally signed off.  
**Next phase:** Phase 20 — Enterprise Security & Production Launch (blocked until Phase 19 sign-off).

---

## 1. Phase Objective

Build a secure, multi-tenant SaaS billing and monetization system for KVL AI CALL. It must support configurable subscription plans, trial periods, usage-based metering, billing cycles, invoices, payment collection, entitlements, quota enforcement, subscription lifecycle management, billing history and platform-admin controls.

The billing system must establish a clear distinction between:
- Subscription entitlements (what a workspace is allowed to use).
- Usage measurement (what the workspace actually consumed).
- Usage rating (how metered usage maps to billable units).
- Billing/invoice calculations.
- Payment provider state.
- Account lifecycle and operational access restrictions.

The system must not make paid features available based solely on a client-side UI state or unverified payment callback.

---

## 2. Scope and Boundaries

### In scope
- SaaS plan catalog.
- Workspace subscription management.
- Trial and promotional configuration.
- Subscription lifecycle.
- Plan entitlements and quotas.
- Usage metering.
- Usage aggregation and rating.
- Invoices and billing history.
- Payment-provider adapters.
- Payment webhooks.
- Payment failure handling.
- Billing portal and workspace billing UI.
- Platform billing administration.
- Refund/credit adjustments (permission-controlled).
- Usage alerts and overage controls.
- Audit and reconciliation.

### Out of scope
- Rebuilding the core CRM, call engine, campaign or analytics modules.
- Replacing the payment provider's security-sensitive payment handling.
- Storing raw card numbers, CVV or sensitive payment credentials.
- Accounting/tax advice or claiming universal tax compliance.
- Directly changing provider call costs without a documented cost source.
- Automatically sending calls or messages to bypass plan/consent restrictions.

---

## 3. Module Integration

Use existing module contracts.

| Module | Billing integration |
|---|---|
| Phase 3 — Multi-Tenant SaaS | Tenant/workspace and isolation context |
| Phase 5 — CRM | Plan limits for CRM resources where defined |
| Phase 6 — Telephony | Provider-specific usage and cost data where available |
| Phase 8 — AI Voice Engine | AI runtime usage events |
| Phase 13 — Campaign Management | Campaign/active campaign limits |
| Phase 14 — Auto Dialing | Call attempt and policy-safe usage metering |
| Phase 15 — Human Call Center | Agent-seat and supported usage metering |
| Phase 16 — Call Intelligence | Analysis/transcription usage metering where contractually billable |
| Phase 17 — Workflow Automation | Execution/action usage metering |
| Phase 18 — Analytics | Billing and usage analytics integration |

Billing must not modify source-module records to create consumption. Metering should be based on authoritative events, with reconciliation against source data.

---

## 4. SaaS Pricing and Plan Catalog

### Plan catalog features
- Plan name and description.
- Internal plan identifier.
- Published/unpublished state.
- Version.
- Billing period.
- Currency.
- Base price.
- Trial configuration.
- Included usage.
- Feature entitlements.
- Limits/quotas.
- Optional add-ons.
- Overage policy.
- Upgrade/downgrade rules.
- Grace-period policy.
- Tax/price display configuration.
- Plan-specific terms and effective date.

### Plan examples (configuration only)
The platform may offer:
- Free/trial.
- Starter.
- Growth.
- Pro.
- Business.
- Enterprise.

These are examples, not hardcoded plan names or prices. Admins should configure actual products, prices, currency and limits.

### Plan versioning
- Published plans are immutable versions.
- Editing published prices or entitlements creates a new version.
- Existing subscriptions use the agreed effective plan version.
- Migration to a new plan version requires an explicit policy.
- Preserve historical invoice and subscription terms.

---

## 5. Entitlement System

Entitlements are server-side rules defining what a workspace can access.

### Possible entitlements
- AI voice agent count.
- Concurrent AI calls.
- Monthly call usage.
- Call minutes.
- Human-agent seats.
- Campaign count.
- Active campaign count.
- CRM records.
- Workflow count.
- Workflow execution volume.
- Call intelligence analysis.
- Knowledge-base capacity.
- Recording storage.
- Transcript storage.
- Export/report availability.
- API access.
- Webhook access.
- Integration access.
- White-label access.
- Custom roles.
- Advanced analytics.

### Entitlement types
- Boolean feature.
- Numeric quota.
- Concurrent capacity.
- Rate limit.
- Storage capacity.
- Included usage.
- Feature-specific policy.

### Entitlement evaluation
1. Authenticate user.
2. Resolve tenant.
3. Resolve subscription state and effective plan.
4. Resolve entitlement policy.
5. Apply add-ons and authorized overrides.
6. Check usage and limits.
7. Return decision and reason.
8. Log sensitive/critical access decisions as configured.

### Entitlement requirements
- Server-side only.
- Tenant-scoped.
- Cached with controlled invalidation.
- Versioned.
- Explainable to administrators.
- Fail closed for critical paid features when entitlement state is uncertain.
- No frontend-only gating.

---

## 6. Subscription Lifecycle

### Suggested states
- `trialing`
- `active`
- `pending`
- `past_due`
- `grace_period`
- `paused`
- `cancel_at_period_end`
- `cancelled`
- `expired`
- `incomplete`
- `suspended`

### Lifecycle operations
- Create subscription.
- Start trial.
- Trial conversion.
- Upgrade.
- Downgrade.
- Add/remove add-on.
- Change billing interval.
- Renew.
- Cancel immediately (permission and policy).
- Cancel at period end.
- Pause/resume (provider and business-policy support dependent).
- Reactivate where supported.
- Payment failure.
- Grace period.
- Expiry.

### Lifecycle rules
- State changes must be recorded with source and timestamp.
- Subscription state is reconciled with payment provider state.
- Webhooks are not assumed to arrive in order.
- Duplicate webhooks must not cause duplicate state transitions.
- Plan-change effective dates must be explicit.
- Cancellation should clearly explain what happens to workspace data and access.
- Retention and deletion are governed by privacy/retention policy, not billing status alone.

---

## 7. Trial Management

- Configurable trial duration.
- Trial eligibility policy.
- Optional payment method requirement.
- Trial entitlements.
- Trial start/end.
- Trial reminder policy.
- Trial conversion.
- Trial expiry.
- Trial extension by authorized admin.
- Trial extension audit.

### Trial safety
- Prevent abuse using policy-defined signals without invasive or unjustified profiling.
- Avoid duplicate trials only using documented, privacy-conscious rules.
- Trial expiry should not delete customer data automatically.
- Clearly notify workspace users of trial expiration and available options.

---

## 8. Usage Metering

Metering must be accurate, idempotent, auditable and independent of the UI.

### Metered units (configurable)
- Call attempts.
- Connected calls.
- Call minutes or seconds.
- AI runtime duration.
- AI analysis jobs.
- Transcription units.
- Human-agent seats.
- Campaign usage.
- Workflow executions.
- Workflow action units.
- Storage.
- API requests.
- Optional provider usage units.

Actual billable meters must be configured, documented and consistent with customer terms.

### Usage event contract

```json
{
  "event_id": "uuid",
  "tenant_id": "uuid",
  "meter_key": "ai_call_duration",
  "meter_version": 1,
  "source_module": "ai_voice",
  "source_record_id": "uuid",
  "occurred_at": "2026-12-01T12:00:00Z",
  "quantity": 1,
  "unit": "minute",
  "dimensions": {
    "campaign_id": "uuid",
    "agent_version_id": "uuid"
  },
  "correlation_id": "uuid"
}
```

### Metering rules
- Validate event schema.
- Tenant ID validated server-side.
- Deduplicate by event ID and meter-specific key.
- Validate units and quantities.
- Store original event/reference for audit.
- Support corrections and reversal events.
- Never overwrite an event to hide historical usage.
- Late events must be handled by documented policy.
- Define whether usage is rounded, billed by whole unit, fractional unit or exact duration.
- Define start/end boundaries for billing periods.
- Preserve timezone semantics for displayed billing periods.
- Do not meter unverified or fabricated usage.

### Metering pipeline
1. Receive usage event.
2. Validate source and tenant.
3. Deduplicate.
4. Normalize unit.
5. Store event.
6. Aggregate usage.
7. Apply included allowance.
8. Apply rate/pricing version.
9. Calculate overage (if enabled).
10. Reconcile and lock invoice period as configured.

---

## 9. Usage Limits and Overage Policy

Support policies:
- Hard limit.
- Soft limit with alerts.
- Overage billing.
- Grace allowance.
- Manual approval.
- Temporary exception.

### Limits
- Monthly usage.
- Concurrent calls.
- Agent seats.
- Active campaigns.
- AI agents.
- Workflow execution volume.
- Storage.
- API rate.

### Limit enforcement
- Evaluate before resource creation or operation.
- Revalidate at the authoritative module boundary.
- Avoid race conditions using atomic reservations where necessary.
- Reserve and release capacity for concurrent operations.
- Handle cancellation and failure to avoid leaking reservations.
- Provide actionable limit-exceeded errors.
- Use idempotent quota updates.

### Overage
- Must be explicitly enabled in plan terms.
- Display unit price and policy.
- Notify workspace before threshold and at configured thresholds.
- Do not silently incur unexpected charges.
- Use configurable caps or approval gates.
- Reconcile metered usage before invoice finalization.

---

## 10. Pricing and Rating Engine

### Pricing models
- Flat subscription.
- Included usage.
- Usage-based.
- Tiered usage.
- Volume-based.
- Seat-based.
- Add-on.
- Hybrid model (base fee plus usage).
- Enterprise/custom pricing (admin-managed).

### Rating requirements
- Versioned pricing rules.
- Currency handling.
- Decimal-safe calculations.
- Explicit rounding policy.
- Billing period boundaries.
- Included usage deduction.
- Tier thresholds.
- Add-on price.
- Proration policy.
- Credits/adjustments.
- Tax calculation integration only through configured, reviewed implementation.
- Invoice calculation snapshots.

Do not use floating-point arithmetic for money. Use integer minor units or a precise decimal library.

---

## 11. Billing Periods and Proration

Support:
- Monthly.
- Annual.
- Other intervals if provider and product policy support them.
- Billing timezone policy.
- Start/end timestamps.
- Renewal date.
- Proration for upgrades/downgrades.
- Add-on proration.
- Credit for unused time (policy-dependent).
- Immediate or next-period changes.

### Proration
- Formula and policy must be documented.
- Display preview before confirmation.
- Avoid duplicate charges during retries.
- Snapshot calculations on invoice.
- Provider reconciliation for external billing events.
- Do not silently change customer pricing.

---

## 12. Invoice System

### Invoice lifecycle
- `draft`
- `pending`
- `open`
- `paid`
- `partially_paid` (only if supported)
- `overdue`
- `void`
- `refunded` (where applicable)
- `uncollectible` (where supported)

### Invoice contents
- Invoice number.
- Workspace/customer.
- Billing address and tax fields (where configured).
- Plan and subscription reference.
- Period.
- Line items.
- Quantity.
- Unit.
- Unit price.
- Included usage.
- Overage.
- Add-ons.
- Discounts/credits.
- Tax.
- Total.
- Currency.
- Due date.
- Payment status.
- Payment provider references.
- Invoice version and audit.

### Invoice rules
- Invoice calculation is immutable after finalization except through controlled adjustment/credit note process.
- Invoice line items must be explainable.
- Usage references are traceable.
- Duplicate invoice prevention.
- Invoice number generation must be concurrency-safe.
- Invoice PDF generation is a separate service/capability with validated output.
- Invoice downloads must be permission-controlled.

---

## 13. Payment Provider Integration

Implement a provider adapter pattern.

### Provider adapter contract
- Customer create/update.
- Payment method setup (provider-hosted/tokenized).
- Checkout/session creation.
- Subscription create/update/cancel.
- Payment attempt.
- Invoice/payment status retrieval.
- Refund/credit operation (permission-controlled).
- Webhook verification.
- Provider reconciliation.
- Provider capability declaration.

### Provider selection
The project must select providers based on supported country, currency, subscription/usage billing capabilities, webhook reliability, API, operational support and commercial requirements.

Do not assume every provider supports every feature. Use capability flags and adapter-specific handling.

### Security
- Never store raw card data.
- Use provider-hosted/tokenized payment flows.
- Store only permitted provider tokens/references.
- Verify webhook signatures.
- Rotate secrets.
- Restrict provider API keys.
- Do not expose secrets to frontend or logs.
- Maintain provider reconciliation jobs.

---

## 14. Payment Webhook Processing

### Webhook pipeline
1. Receive raw request safely.
2. Verify signature using provider-specific method.
3. Validate timestamp/replay rules where supported.
4. Deduplicate event.
5. Persist event.
6. Enqueue processing.
7. Apply state transition.
8. Reconcile affected subscription/invoice.
9. Emit internal event.
10. Record audit.

### Requirements
- Idempotent.
- Event-order resilient.
- Retry.
- Dead-letter.
- Replay controls.
- Signature failure metrics.
- Webhook secret rotation.
- Event payload minimization.
- No unverified webhook may activate entitlements.

---

## 15. Payment Failure, Grace Period and Suspension

### Policy-configurable sequence
- Payment failure notification.
- Retry schedule.
- Grace period.
- Limited access or warning mode.
- Restriction of selected paid operations.
- Suspension (if configured).
- Reactivation on payment recovery.

### Access behavior
- Do not disable emergency/admin access indiscriminately.
- Avoid data deletion on non-payment.
- Preserve access to billing and support.
- Clearly display subscription state and recovery steps.
- Apply restrictions through entitlement policy, not scattered UI checks.
- Revalidate payment state with provider where needed.

---

## 16. Billing Dashboard UX

### Workspace billing page
- Current plan.
- Subscription state.
- Trial status.
- Renewal date.
- Usage this period.
- Included usage.
- Overage.
- Quota status.
- Add-ons.
- Upgrade/downgrade options.
- Payment method management link (provider-hosted).
- Billing contact.
- Invoice history.
- Billing address.
- Tax fields where configured.
- Cancel/pause policy.
- Payment status and recovery instructions.

### Usage page
- Usage by meter.
- Current period.
- Included allowance.
- Used.
- Remaining.
- Overage.
- Trend.
- Threshold warnings.
- Meter definition.
- Usage-event breakdown (permission-controlled).
- Usage freshness.

### Subscription change flow
1. Select new plan/add-on.
2. Show current vs proposed entitlements.
3. Display price, interval and proration preview.
4. Display effective date.
5. Display terms and overage policy.
6. Confirm action.
7. Payment/provider operation.
8. Verify result.
9. Apply entitlements only after verified state.
10. Audit and notify.

---

## 17. Platform Billing Admin

Admin panel features:
- Plan catalog.
- Plan versions.
- Entitlements.
- Pricing.
- Add-ons.
- Trial policies.
- Subscription search.
- Subscription state and history.
- Customer billing profile.
- Usage details.
- Invoice search.
- Payment status.
- Provider events.
- Webhook failures.
- Reconciliation.
- Credits/refunds (restricted).
- Manual adjustments (restricted).
- Trial extensions.
- Overage policies.
- Usage caps.
- Billing audit logs.

### Admin safeguards
- Separate permission for financial actions.
- Approval for refunds/credits above configured thresholds.
- Require reason for manual adjustment.
- Audit before/after.
- Restrict bulk operations.
- Reconciliation before manual override where possible.
- No hidden or unaudited balance changes.

---

## 18. Add-ons and Entitlement Overrides

- Add-on catalog.
- Add-on version.
- Pricing.
- Effective period.
- Quantity.
- Compatible plans.
- Subscription association.
- Renewal/cancellation.
- Proration.
- Entitlement expansion.

### Overrides
- Workspace-specific exception.
- Override type and value.
- Reason.
- Authorizer.
- Effective/expiry date.
- Audit.
- No permanent invisible override.

---

## 19. Billing Notifications

Configurable notifications:
- Trial ending.
- Trial ended.
- Usage threshold.
- Limit reached.
- Overage approaching.
- Invoice generated.
- Invoice due.
- Payment success.
- Payment failure.
- Retry scheduled.
- Grace period.
- Subscription change.
- Renewal.
- Cancellation.
- Refund/credit.
- Scheduled plan change.

Channels:
- In-app.
- Email.
- Optional supported integrations.

Notification rules:
- Respect notification preferences and legally required billing notices.
- Avoid duplicate delivery.
- Use validated billing contacts.
- Audit scheduled and delivered notifications where appropriate.
- Do not include sensitive payment details.

---

## 20. Billing and Usage Analytics

Integrate with Phase 18 Analytics:
- MRR/ARR only where the underlying subscription data and definition support them.
- Active subscriptions by plan.
- Trial conversion.
- Subscription churn.
- Upgrade/downgrade.
- Payment success/failure.
- Past-due accounts.
- Usage by meter.
- Included vs billable usage.
- Overage.
- Revenue by plan.
- Add-on adoption.
- Refund/credit totals.
- Billing-provider reconciliation.

Metric definitions must be documented. Avoid treating unpaid invoices, refunds or one-time charges as recurring revenue without explicit rules.

---

## 21. Data Model (Proposed)

Adapt to existing migration conventions and provider integration.

### `billing_plans`
- `id`
- `plan_key`
- `name`
- `description`
- `status`
- `created_at`

### `billing_plan_versions`
- `id`
- `plan_id`
- `version_number`
- `pricing_config_json`
- `entitlements_json`
- `billing_interval`
- `currency`
- `effective_from`
- `effective_to`
- `published_at`

### `billing_addons`
- `id`
- `addon_key`
- `name`
- `status`
- `created_at`

### `billing_addon_versions`
- `id`
- `addon_id`
- `version_number`
- `pricing_config_json`
- `entitlements_json`
- `effective_from`
- `effective_to`

### `billing_customers`
- `id`
- `tenant_id`
- `provider_customer_reference`
- `billing_contact`
- `billing_address_json`
- `tax_data_json`
- `created_at`
- `updated_at`

### `billing_subscriptions`
- `id`
- `tenant_id`
- `billing_customer_id`
- `plan_version_id`
- `subscription_status`
- `provider_subscription_reference`
- `current_period_start`
- `current_period_end`
- `trial_start`
- `trial_end`
- `cancel_at_period_end`
- `cancelled_at`
- `created_at`
- `updated_at`

### `billing_subscription_addons`
- `id`
- `tenant_id`
- `subscription_id`
- `addon_version_id`
- `quantity`
- `effective_from`
- `effective_to`
- `status`

### `billing_entitlement_overrides`
- `id`
- `tenant_id`
- `entitlement_key`
- `value_json`
- `reason`
- `created_by`
- `effective_from`
- `expires_at`
- `created_at`

### `billing_usage_events`
- `id`
- `tenant_id`
- `event_id`
- `meter_key`
- `meter_version`
- `source_module`
- `source_record_id`
- `occurred_at`
- `quantity_decimal`
- `unit`
- `dimensions_json`
- `dedupe_key`
- `correction_reference`
- `created_at`

### `billing_usage_aggregates`
- `id`
- `tenant_id`
- `subscription_id`
- `meter_key`
- `period_start`
- `period_end`
- `quantity_decimal`
- `included_quantity`
- `billable_quantity`
- `aggregation_version`
- `updated_at`

### `billing_prices`
- `id`
- `price_key`
- `currency`
- `amount_minor`
- `pricing_model`
- `price_config_json`
- `effective_from`
- `effective_to`

### `billing_invoices`
- `id`
- `tenant_id`
- `subscription_id`
- `invoice_number`
- `invoice_status`
- `currency`
- `period_start`
- `period_end`
- `subtotal_minor`
- `discount_minor`
- `tax_minor`
- `total_minor`
- `due_at`
- `finalized_at`
- `provider_invoice_reference`
- `created_at`

### `billing_invoice_lines`
- `id`
- `invoice_id`
- `line_type`
- `description`
- `quantity_decimal`
- `unit`
- `unit_price_minor`
- `amount_minor`
- `source_reference`
- `pricing_snapshot_json`

### `billing_payments`
- `id`
- `tenant_id`
- `invoice_id`
- `provider_payment_reference`
- `payment_status`
- `amount_minor`
- `currency`
- `paid_at`
- `created_at`

### `billing_adjustments`
- `id`
- `tenant_id`
- `invoice_id`
- `adjustment_type`
- `amount_minor`
- `currency`
- `reason`
- `created_by`
- `approved_by`
- `created_at`

### `billing_provider_events`
- `id`
- `provider`
- `provider_event_reference`
- `event_type`
- `signature_verified`
- `payload_safe_json`
- `processing_status`
- `received_at`
- `processed_at`

### `billing_webhook_delivery_logs`
- `id`
- `tenant_id`
- `event_type`
- `delivery_status`
- `attempt_count`
- `next_retry_at`
- `last_error`
- `created_at`

### `billing_notifications`
- `id`
- `tenant_id`
- `notification_type`
- `delivery_channel`
- `recipient_reference`
- `delivery_status`
- `scheduled_at`
- `delivered_at`
- `created_at`

### `billing_audit_logs`
- `id`
- `tenant_id`
- `actor_user_id`
- `action`
- `resource_type`
- `resource_id`
- `before_json`
- `after_json`
- `reason`
- `created_at`

---

## 22. API Specification (Proposed)

All endpoints must authenticate, tenant-scope, validate and apply RBAC.

### Plan catalog
- `GET /api/v1/billing/plans`
- `GET /api/v1/billing/plans/{plan_id}`
- `GET /api/v1/billing/addons`

### Workspace subscription
- `GET /api/v1/billing/subscription`
- `POST /api/v1/billing/subscription`
- `POST /api/v1/billing/subscription/change-plan`
- `POST /api/v1/billing/subscription/add-addon`
- `POST /api/v1/billing/subscription/remove-addon`
- `POST /api/v1/billing/subscription/cancel`
- `POST /api/v1/billing/subscription/reactivate`
- `POST /api/v1/billing/subscription/pause` (capability/policy dependent)
- `POST /api/v1/billing/subscription/resume`

### Entitlements and usage
- `GET /api/v1/billing/entitlements`
- `GET /api/v1/billing/usage`
- `GET /api/v1/billing/usage/{meter_key}`
- `GET /api/v1/billing/usage/events`
- `GET /api/v1/billing/usage/limits`
- `POST /api/v1/billing/usage/refresh` (restricted/internal as appropriate)

### Invoice and payment
- `GET /api/v1/billing/invoices`
- `GET /api/v1/billing/invoices/{invoice_id}`
- `GET /api/v1/billing/invoices/{invoice_id}/download`
- `GET /api/v1/billing/payments`
- `POST /api/v1/billing/checkout`
- `POST /api/v1/billing/payment-portal`

### Admin
- `GET /api/v1/admin/billing/plans`
- `POST /api/v1/admin/billing/plans`
- `POST /api/v1/admin/billing/plans/{plan_id}/publish-version`
- `GET /api/v1/admin/billing/subscriptions`
- `GET /api/v1/admin/billing/customers/{tenant_id}`
- `POST /api/v1/admin/billing/trial-extension`
- `POST /api/v1/admin/billing/adjustment`
- `POST /api/v1/admin/billing/refund` (restricted)
- `GET /api/v1/admin/billing/provider-events`
- `GET /api/v1/admin/billing/reconciliation`

### Webhooks
- `POST /api/v1/billing/webhooks/{provider}`

Webhook routes must be provider-specific, signature-verified and idempotent.

---

## 23. Realtime Events

Reuse existing transport.

Examples:
- `billing.subscription.created`
- `billing.subscription.updated`
- `billing.subscription.trial_ending`
- `billing.subscription.past_due`
- `billing.subscription.cancelled`
- `billing.usage.threshold_reached`
- `billing.usage.limit_reached`
- `billing.invoice.created`
- `billing.invoice.finalized`
- `billing.invoice.paid`
- `billing.payment.failed`
- `billing.payment.succeeded`
- `billing.entitlement.updated`

Requirements:
- Tenant and permission filtering.
- Redacted payloads.
- Event ordering/reconciliation strategy.
- No payment credential disclosure.

---

## 24. Suggested Frontend Structure

Adapt to existing project.

```text
src/
  app/
    (dashboard)/
      billing/
        page.tsx
        plans/page.tsx
        usage/page.tsx
        invoices/page.tsx
        invoices/[invoiceId]/page.tsx
        subscription/page.tsx
        payment-method/page.tsx
      admin/
        billing/
          plans/page.tsx
          plans/[planId]/page.tsx
          subscriptions/page.tsx
          customers/[tenantId]/page.tsx
          usage/page.tsx
          provider-events/page.tsx
          reconciliation/page.tsx
  components/
    billing/
      billing-overview.tsx
      plan-card.tsx
      plan-comparison.tsx
      subscription-status.tsx
      subscription-change-dialog.tsx
      usage-meter.tsx
      usage-alert.tsx
      invoice-list.tsx
      invoice-detail.tsx
      billing-history.tsx
      payment-portal-link.tsx
      addon-selector.tsx
      billing-contact-form.tsx
      cancellation-dialog.tsx
      payment-recovery-panel.tsx
  lib/
    billing/
      api.ts
      schemas.ts
      entitlements.ts
      formatters.ts
      permissions.ts
```

### Frontend requirements
- Typed API client.
- No client-side entitlement enforcement as the sole control.
- Clear price/usage/period display.
- Confirm plan change/cancellation.
- Proration preview.
- Empty/loading/error states.
- Provider-hosted payment methods.
- Accessible forms.
- No secrets in browser state or logs.
- Confirmed provider/backend result before success UI.

---

## 25. Suggested Backend Structure

```text
backend/
  billing/
    api/
      plans_routes.py
      subscription_routes.py
      usage_routes.py
      invoice_routes.py
      payment_routes.py
      webhook_routes.py
      admin_routes.py
    services/
      plan_service.py
      subscription_service.py
      entitlement_service.py
      usage_ingestion.py
      metering_service.py
      aggregation_service.py
      rating_service.py
      invoice_service.py
      payment_service.py
      provider_reconciliation.py
      proration_service.py
      trial_service.py
      notification_service.py
      audit_service.py
    providers/
      base_adapter.py
      provider_a.py
      provider_b.py
    workers/
      usage_worker.py
      invoice_worker.py
      payment_retry_worker.py
      webhook_worker.py
      reconciliation_worker.py
      notification_worker.py
    schemas/
      plans.py
      subscription.py
      usage.py
      invoice.py
      provider_events.py
    migrations/
```

---

## 26. Security, Privacy and Financial Controls

- Strict tenant isolation.
- RBAC and separate financial permissions.
- Secure provider integration.
- No raw card storage.
- Webhook signature verification.
- Secret management and rotation.
- Idempotency.
- Audit logs.
- Financial decimal precision.
- Invoice snapshots.
- Refund/credit approvals.
- Usage reconciliation.
- Rate limiting.
- Billing data retention.
- Secure invoice downloads.
- No secrets or payment data in logs.
- Protect billing endpoints from replay and CSRF as appropriate.
- Validate provider/customer/subscription references.
- Do not activate paid entitlements from client request alone.
- Restrict manual financial adjustments.
- Reconcile state with payment provider.

---

## 27. Reliability and Observability

### Reliability
- Durable webhook processing.
- Idempotent usage ingestion.
- Queue retries.
- Dead-letter handling.
- Provider reconciliation.
- Subscription state reconciliation.
- Usage backfill/correction.
- Invoice generation deduplication.
- Worker leases.
- Payment retry policy.
- Grace-period recovery.
- Secure cancellation and reactivation.

### Metrics
- Subscription counts by state.
- Trial conversions.
- Payment success/failure.
- Webhook latency.
- Webhook failures.
- Usage ingestion lag.
- Usage reconciliation differences.
- Invoice generation failures.
- Provider API latency/error.
- Entitlement check latency.
- Quota rejection counts.
- Billing notification delivery.
- Refund/adjustment audit volume.

### Alerts
- Webhook signature failures.
- Webhook processing backlog.
- Usage mismatch.
- Provider reconciliation failure.
- Invoice-generation failure.
- Payment retry backlog.
- Subscription state inconsistency.
- Unexpected quota enforcement.
- Entitlement cache inconsistency.

---

## 28. Testing and QA

### Unit tests
- Entitlement resolution.
- Plan versioning.
- Usage dedupe.
- Meter units.
- Decimal precision.
- Tiered rating.
- Included allowance.
- Overage.
- Proration.
- Invoice calculations.
- Lifecycle transitions.
- Trial rules.
- Retry policy.
- Webhook idempotency.

### Integration tests
- Subscription create/update/cancel.
- Provider checkout.
- Provider webhook.
- Payment success/failure.
- Usage ingestion from Phase 8.
- Usage from Phase 14.
- Seat usage from Phase 15.
- Intelligence usage from Phase 16.
- Workflow usage from Phase 17.
- Analytics integration from Phase 18.
- Invoice finalization.
- Payment recovery.
- Entitlement refresh.
- Provider reconciliation.

### End-to-end tests
- Trial start.
- Trial conversion.
- Plan selection.
- Upgrade.
- Downgrade.
- Add-on purchase.
- Usage display.
- Usage threshold notification.
- Invoice creation.
- Payment.
- Payment failure.
- Grace-period recovery.
- Cancellation.
- Reactivation.
- Invoice download.
- Billing portal.
- Admin adjustment with approval.

### Security tests
- Cross-tenant billing access.
- Unauthorized plan change.
- Unauthorized refund.
- Webhook signature failure.
- Webhook replay.
- Entitlement bypass.
- Usage tampering.
- Invoice download access.
- Secret leakage.
- Provider reference manipulation.
- Concurrent quota race.
- Duplicate charge/invoice risk.

### Performance tests
- Entitlement checks under load.
- Usage event bursts.
- Concurrent subscription operations.
- Invoice generation.
- Provider webhook bursts.
- Billing dashboard queries.
- Reconciliation jobs.

---

## 29. Configuration and Limits

Configurable policies:
- Trial length.
- Trial eligibility.
- Plan limits.
- Usage meters.
- Included usage.
- Overage.
- Hard/soft limit.
- Grace period.
- Payment retry policy.
- Billing intervals.
- Proration.
- Cancellation policy.
- Add-on availability.
- Currency.
- Tax integration.
- Invoice numbering.
- Notification thresholds.
- Billing retention.
- Export permissions.

All policies must be versioned and visible to authorized administrators.

---

## 30. Subphase Implementation Plan

### 19.1 — Billing Foundation and Catalog
- Billing domain and migration.
- Plan catalog.
- Versioned pricing and entitlements.
- Workspace billing profile.
- Admin permissions.

**Gate:** Plan catalog and versioning tests pass.

### 19.2 — Subscription Lifecycle
- Subscription creation.
- Trial.
- Upgrade/downgrade.
- Add-ons.
- Cancel/reactivate.
- Lifecycle state and audit.

**Gate:** Lifecycle state transitions and tenant isolation pass.

### 19.3 — Entitlement and Quota Engine
- Entitlement resolver.
- Feature flags.
- Quotas.
- Concurrency reservations.
- Cache and invalidation.

**Gate:** Authoritative modules enforce entitlement and quota policies.

### 19.4 — Usage Metering
- Usage event schema.
- Event ingestion.
- Deduplication.
- Meter normalization.
- Aggregation.
- Correction/reconciliation.

**Gate:** Meter accuracy is verified against source records.

### 19.5 — Pricing, Rating and Overage
- Rating engine.
- Included allowances.
- Tiered/volume rules.
- Overage.
- Decimal-safe calculations.
- Proration preview.

**Gate:** Calculation fixtures and precision tests pass.

### 19.6 — Invoices and Payment Provider
- Invoice service.
- Invoice lines.
- Provider adapter.
- Checkout/payment.
- Provider-hosted payment method.
- Webhooks.

**Gate:** Verified provider events cannot duplicate invoices/payments or grant entitlements improperly.

### 19.7 — Billing Dashboard and Customer Portal
- Plan UI.
- Usage UI.
- Subscription management.
- Invoice history.
- Payment portal.
- Notifications.
- Payment recovery.

**Gate:** UI accurately reflects server/provider state.

### 19.8 — Admin, Reconciliation and Billing Analytics
- Admin panel.
- Adjustments.
- Refund controls.
- Provider reconciliation.
- Billing metrics.
- Alerts.

**Gate:** Financial actions are permission-controlled and audited.

### 19.9 — Security, QA and Sign-off
- Security review.
- Integration tests.
- Load tests.
- Financial precision tests.
- Provider reconciliation.
- Documentation.
- Migration/rollback.
- Formal sign-off.

**Gate:** Phase 19 formally signed off; Phase 20 remains blocked until approval.

---

## 31. Definition of Done

- [ ] Plan catalog implemented.
- [ ] Published plan versioning implemented.
- [ ] Subscription lifecycle implemented.
- [ ] Trial rules implemented.
- [ ] Add-ons implemented.
- [ ] Entitlement engine implemented.
- [ ] Quotas and concurrency reservations verified.
- [ ] Usage metering implemented.
- [ ] Usage dedupe/correction verified.
- [ ] Meter reconciliation implemented.
- [ ] Rating and overage rules verified.
- [ ] Money precision verified.
- [ ] Proration preview and policy verified.
- [ ] Invoice lifecycle implemented.
- [ ] Invoice line snapshots verified.
- [ ] Payment provider adapter implemented.
- [ ] Webhook verification and replay protection verified.
- [ ] Payment failure/grace recovery implemented.
- [ ] Billing customer portal implemented.
- [ ] Usage alerts implemented.
- [ ] Admin billing controls implemented.
- [ ] Refund/adjustment approvals and audit implemented.
- [ ] Provider reconciliation implemented.
- [ ] Billing analytics integration verified.
- [ ] Tenant isolation verified.
- [ ] Security tests passed.
- [ ] Load tests passed.
- [ ] Documentation completed.
- [ ] Migration and rollback plan approved.
- [ ] Formal Phase 19 sign-off recorded.

---

## 32. Final Developer Instruction

Implement Phase 19 strictly in subphases 19.1 through 19.9. Inspect the existing repository and reuse its tenant context, authentication, module contracts, database migration strategy, queue, realtime infrastructure, analytics, notifications and provider adapters where possible.

Choose and verify payment provider capabilities before implementation. Keep financial calculations precise and auditable. Do not store raw payment credentials. Do not grant entitlements based on unverified callbacks or frontend state. Do not begin Phase 20 until Phase 19 has passed all gates and received formal sign-off.

**Phase 19 objective: deliver a reliable, secure, tenant-aware SaaS Billing & Monetization platform with plans, subscriptions, entitlements, metering, pricing, invoices, payments, quotas, admin controls and reconciliation.**
