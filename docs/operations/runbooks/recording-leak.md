# Recording / transcript leak

- **Contain:**
  - Delete the exposed recordings at the provider (call-center recording delete, or a privacy erasure for one contact).
  - Playback links are bound to one user and expire within 5 minutes. To kill outstanding links at once, put a new key first in `TELEPHONY_ENCRYPTION_KEYS` (the links are signed with the first key) and restart the API.
- **Preserve evidence:** recording access events in the tenant audit log and Audit search.
- **Communicate:** workspace owner and affected contacts as required by law.
- **Recover and validate:** confirm the links return 403/404; check for failed rows in `deletion_jobs`.
- **Review:** recording policy, retention days and permissions.
