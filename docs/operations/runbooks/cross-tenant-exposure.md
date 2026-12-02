# Cross-tenant data exposure

- **This is a stop-the-rollout criterion (Sev1).**
- **Contain:**
  - Disable the affected feature (roll back the release).
  - Revoke sessions of affected workspaces.
  - Suspend a workspace if needed.
- **Preserve evidence:** the request IDs, `authorization_denied` logs, and the exact endpoint and query; snapshot the DB with `backup.sh`.
- **Assess:** which records crossed which boundary (tenant audit plus the request logs).
- **Communicate:** affected workspace owners; legal/privacy review of notification duties.
- **Recover and validate:**
  1. Ship the fix with a negative test proving tenant A cannot reach tenant B on that path.
  2. Run the full isolation suite.
- **Review:** mandatory post-incident review.
