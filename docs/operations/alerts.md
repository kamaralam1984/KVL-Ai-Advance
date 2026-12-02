# Alert catalogue

The operations console shows these signals. **Paging is not wired yet**; that is finding `alert-routing`. Until it is, someone has to watch the console. Thresholds marked _proposed_ need owner approval.

| Alert                                | Signal (console check / metric)                                                  | Severity | Owner            | Runbook                           |
| ------------------------------------ | -------------------------------------------------------------------------------- | -------- | ---------------- | --------------------------------- |
| API down / elevated 5xx              | `/ready` fails; database check failed                                            | Sev1     | Operations owner | provider_outage / database_loss   |
| Worker stuck                         | worker heartbeat older than 5 min                                                | Sev2     | Operations owner | — (restart worker; check logs)    |
| Suspicious sign-ins                  | password + code failures in 24 h ≥ 50 _(proposed)_                               | Sev2     | Security owner   | account_takeover                  |
| Cross-tenant probe                   | `authorization_denied` log bursts from one user/IP                               | Sev2     | Security owner   | cross_tenant_exposure             |
| Queue backlog / dead letters         | workflow needs-attention, failed payment events, calls stuck `unknown` > 1 h     | Sev3     | Operations owner | payment_anomaly / provider_outage |
| Provider outage / call failure spike | failed calls 24 h, circuit breaker open                                          | Sev2     | Operations owner | provider_outage                   |
| Payment reconciliation               | failed/dead-letter billing events, overdue invoices spike                        | Sev2     | Finance + Ops    | payment_anomaly                   |
| Backup failure / stale               | last successful backup older than `BACKUP_MAX_AGE_HOURS` (26 h) or not encrypted | Sev2     | Operations owner | database_loss                     |
| Deletion failure                     | failed deletion jobs in 7 d                                                      | Sev3     | Privacy owner    | recording_leak                    |
| Critical security finding open       | findings check failed                                                            | Sev2     | Security owner   | —                                 |
| Unexpected outbound volume           | calls 24 h far above normal _(threshold proposed per tenant)_                    | Sev1     | Operations owner | abnormal_calling                  |
| Certificate expiry                   | edge / TLS (infrastructure; not visible to the app)                              | Sev2     | Operations owner | infrastructure_compromise         |
