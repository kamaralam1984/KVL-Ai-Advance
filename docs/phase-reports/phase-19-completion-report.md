# Phase 19 Completion Report: Billing & SaaS Monetization

- **Date:** 2026-12-02 · **Spec:** `phase/KVL_AI_CALL_PHASE_19_BILLING_SAAS_MONETIZATION.md` · **ADR:** [ADR-1901](../architecture/decisions/ADR-1901-billing-saas.md) · **Guide:** [billing](../billing/README.md)

## Delivered

Migration `0023`: plan catalog with immutable versions and add-ons (platform-wide); workspace tables with RLS: customers, subscriptions, state history, add-ons, entitlement overrides, append-only usage ledger, invoices + lines (sequence numbers, frozen snapshot), payments, credit/refund adjustments; provider events; 2 workspace + 2 platform permissions. Seeded plans (Internal, Starter, Pro, Enterprise). Existing workspaces moved to Internal (no behaviour change); new workspaces start a 14-day Pro trial.

Services: server-side entitlement engine (fails closed, 402 with actionable message) wired into invitations, AI agents, workflow publish/runs, campaign execution, every outbound call, AI analysis and analytics exports; six meters reconciled idempotently from real module records; rating (advance base + arrears overage, proration, credits, configurable tax); invoices; manual provider + Stripe Checkout with verified, deduplicated, minimized webhooks; dunning (grace → suspended → recovered); usage threshold and trial reminders; platform admin (payments, four-eyes refunds/credits, overrides, trial extension, plan moves, plan versions, webhook retry); worker step.

UI: `/billing` in the gold machine-panel style — subscription panel (tower light, lamps, 7-segment trial/renewal/estimate, LCD plan/state), entitlement lamps, usage meters with gauges and per-record breakdown, plan preview/confirm with conflicts, add-on faders, invoices with lines and pay-by-card (only when configured), billing profile, key-armed cancellation, platform billing console. Navigation "Billing & Plans" is now available.

## Tests (2026-12-02)

| Suite      | Result                                                                                                                                             |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| API pytest | **461 passed**, 0 failed (2 new billing tests; 3 older tests adapted to trials/quotas)                                                             |
| Web vitest | 196 passed (3 new billing tests)                                                                                                                   |
| E2E        | full run 90 passed / 16 skipped / 3 failed (billing axe `definition-list`) → fixed; billing + smoke re-run **22/22** (desktop/tablet/mobile + axe) |

## Issues found and fixed

- Connected calls were dated by answer time while minutes used end time → both meters now count when the call finishes (one period rule).
- Restarting a cancelled workspace on the same plan was rejected as "unchanged" → allowed when the subscription is restricted.
- Gold `PushButton`/`KeySwitch` disable themselves whenever a `disabledReason` is passed → billing controls pass a reason only when actually disabled (otherwise "Pay by card" and the cancel key would have been permanently off).

- A `<dl>` without `<dt>/<dd>` on the subscription panel failed axe → plain list.
- New-workspace trial audit event inflated workspace-activity KPIs → trial start is recorded only in the subscription history.

## Not done / needs the owner

- Confirm prices, tax rate and invoice seller details, payment provider account (Stripe keys or another provider), trial policy.
- Not built: pause/resume, monthly↔yearly switch, coupons, multi-currency, invoice PDF/email, duplicate-trial detection, entitlement cache (see ADR consequences).
