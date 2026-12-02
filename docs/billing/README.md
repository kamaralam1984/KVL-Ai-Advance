# Billing & Plans (Phase 19)

See [ADR-1901](../architecture/decisions/ADR-1901-billing-saas.md) for the design.

## For workspace owners/admins — `/billing`

- **Subscription:** plan, state (tower light + lamps), days left in trial/period, next-invoice estimate, overage so far, entitlements with live counts, recovery steps when something is unpaid. Cancelling needs the safety key first; it takes effect at period end and can be resumed until then.
- **Usage:** each meter with used / included / remaining, policy (hard, soft, overage) and its definition; "Breakdown" shows the daily trend and the individual records counted.
- **Plans & add-ons:** preview any public plan — charge now, effective date, conflicts — then confirm. Upgrades issue a prorated invoice and apply once paid; downgrades apply at period end. Add-on quantity via fader.
- **Invoices:** lines, credits, tax, total; bank/UPI instructions, or "Pay by card" when Stripe is configured.
- **Billing profile:** legal name, billing email, address, tax ID (GSTIN). Finalized invoices keep the profile they were issued with.

## For platform staff — Platform billing tab

Needs platform role: `platform_admin` (`billing.admin`) or `platform_owner` (+ `billing.financial`).
Record bank/UPI payments (reference + reason), issue credits, approve/reject refunds (a different staff member must approve), extend trials, move a workspace to any plan (e.g. Enterprise or Internal), add/remove entitlement overrides, retry failed provider webhooks.

## Configuration (`.env`)

| Variable                                          | Default | Meaning                                                                                                                                                     |
| ------------------------------------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`      | empty   | Both set ⇒ card checkout enabled. Webhook URL: `POST /api/v1/hooks/billing/stripe` (events: `checkout.session.completed`, `payment_intent.payment_failed`). |
| `BILLING_TAX_PERCENT`                             | 0       | e.g. 18 for GST once confirmed.                                                                                                                             |
| `BILLING_INVOICE_DUE_DAYS` / `BILLING_GRACE_DAYS` | 7 / 7   | Due date after issue; grace before paid features pause.                                                                                                     |
| `BILLING_CREDIT_APPROVAL_MINOR`                   | 500000  | Credits above this (₹5,000) need a second staff approval.                                                                                                   |

## Changing prices

`POST /api/v1/platform/billing/plans/{code}/versions` (needs `billing.financial`) publishes a new immutable version for new subscribers; move existing workspaces deliberately with "Set plan".
