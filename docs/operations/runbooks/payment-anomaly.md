# Payment anomaly (duplicate charge, failed webhooks, mismatch)

- **Detect:** failed or dead-letter billing events, a reconciliation mismatch, a customer report.
- **Contain:** do not edit invoices (they are immutable). Retry failed provider events from Platform billing after fixing the cause.
- **Recover:**
  - Issue refunds or credits through Platform billing. A second staff member must approve refunds; credits above the threshold need one too.
  - Compare against the Stripe dashboard.
- **Validate:** subscription states are correct (grace, suspended or active), and no duplicate payment rows exist (`uq_billing_payments_provider`).
- **Review:** the root cause, and add a test.
