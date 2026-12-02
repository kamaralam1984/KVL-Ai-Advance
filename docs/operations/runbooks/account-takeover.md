# Account takeover

- **Detect:** sign-in failure spike on the console; new-device emails users did not expect; `mfa_verify` failures in Audit.
- **Contain:**
  - Revoke the user's sessions (Account security, or platform **Revoke workspace sessions** if it is widespread).
  - Force a password reset.
  - If the account is platform staff, remove their platform role until it is cleared.
- **Preserve evidence:** export the Audit search for the user and IPs (IP, request ID, details); keep the logs.
- **Communicate:** tell the affected user and workspace owner. If a breach is confirmed, a privacy assessment follows.
- **Recover and validate:** have the user re-enrol MFA and generate new recovery codes, then review what changed (tenant audit log).
- **Review:** post-incident review; require MFA for that workspace's admins.
