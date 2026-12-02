# Incident runbooks

Every incident is opened in **/operations → Incidents** with the matching category. That gives it a timeline, and Sev1/Sev2 incidents need a post-incident review before they can close. Each runbook below covers six stages:

1. **Detect**
2. **Contain**
3. **Preserve evidence**
4. **Communicate**
5. **Recover and validate**
6. **Review**

| Category                  | Runbook                                                      |
| ------------------------- | ------------------------------------------------------------ |
| account_takeover          | [account-takeover.md](account-takeover.md)                   |
| credential_exposed        | [credential-exposed.md](credential-exposed.md)               |
| cross_tenant_exposure     | [cross-tenant-exposure.md](cross-tenant-exposure.md)         |
| recording_leak            | [recording-leak.md](recording-leak.md)                       |
| provider_outage           | [provider-outage.md](provider-outage.md)                     |
| unsafe_ai_output          | [unsafe-ai-output.md](unsafe-ai-output.md)                   |
| payment_anomaly           | [payment-anomaly.md](payment-anomaly.md)                     |
| database_loss             | [database-loss.md](database-loss.md)                         |
| infrastructure_compromise | [infrastructure-compromise.md](infrastructure-compromise.md) |
| abnormal_calling          | [abnormal-calling.md](abnormal-calling.md)                   |

**Emergency controls in the product:**

- **Dialing:** the dialer **Emergency stop** (Dialing limits) halts all campaign execution for a workspace.
- **Accounts:** Account security → sign out other sessions, or platform **Revoke workspace sessions** (/operations → Audit).
- **Workspaces:** platform **Suspend workspace**.
- **Billing:** a billing suspension stops paid operations without deleting data.
