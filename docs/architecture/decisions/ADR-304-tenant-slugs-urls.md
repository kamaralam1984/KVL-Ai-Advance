# ADR-304 — Workspace Slugs & URLs

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 03

## Decision

- **Format:** `^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$`, i.e. 3–48 characters, lowercase letters, digits and hyphens, alphanumeric at both ends, no `--`. Enforced by the API and by a DB `CHECK`.
- **Uniqueness:** a global unique constraint, checked by the DB on insert/update. The availability endpoint uses a `SECURITY DEFINER` function that returns only a boolean.
- **Reserved:** platform words (`admin`, `api`, `app`, `auth`, `billing`, `help`, `login`, `platform`, `settings`, `support`, `www`, `workspace(s)`, `kvl…`, …). The list is in `tenant_service.RESERVED_SLUGS`.
- **Suggestion:** the slug is derived from the name (Unicode folded to ASCII). On collision `-2`, `-3`, … is appended.
- **Rename:** allowed for `tenant.settings.manage` (owner, admin) and audited with from/to values. **Old slugs are not reserved or redirected**, which is safe because no URL uses slugs yet.
- **Routes:** web routes do **not** contain the slug. The active workspace comes from the session, and API routes use the immutable tenant **UUID**, so renames never break links or caches.
- **Subdomains / custom domains:** **not implemented**, and need owner approval first. If added later: `<slug>.app.<domain>` with wildcard TLS, a slug-change redirect table, and DNS TXT verification for custom domains, with the session cookie still `__Host-` scoped to the app origin.
