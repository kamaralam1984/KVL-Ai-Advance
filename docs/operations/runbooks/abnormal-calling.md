# Abnormal outbound calling or consent-control failure

- **This is a stop-the-rollout criterion.**
- **Contain:**
  - Press the dialer **Emergency stop** for the workspace (or all of them).
  - Pause campaigns.
  - Suspend the workspace if the cause is abuse.
- **Preserve evidence:** execution event log and call attempts (with eligibility reasons) for the window.
- **Assess:** which calls violated consent, DNC, quiet hours or suppression, and why the per-attempt re-check failed.
- **Communicate:** owner, legal/privacy, and affected contacts if required.
- **Recover and validate:** fix it with a test proving an opted-out contact cannot be dialed by a queued campaign, then resume under watch.
