# ADR-2001: Enterprise Security, Privacy Operations & Production Readiness

- **Status:** Proposed (implemented; launch gates need owner evidence and approvals) · **Date:** 2026-12-02 · **Phase:** 20

## Context

Phase 20 asks for an evidence-based audit, the smallest safe change set per gap, and a launch that is an approval decision backed by evidence. The audit (see [threat model](../../security/threat-model.md)) found strong existing controls: Argon2id, rate limits, session fixation defence, security headers, CSRF and trusted origins, RLS with a separate runtime role, signed and deduplicated webhooks, SSRF guard, non-root containers, localhost-only ports, and CI with lint, types, tests, migrations, pip-audit, pnpm audit, gitleaks and E2E. The missing pieces were MFA, privacy operations, operational evidence records and runbooks.

## Decisions

1. **TOTP MFA (RFC 6238), no new dependency.** The algorithm is HMAC-SHA1, 30 s steps, 6 digits and ±1 step drift. A code works once: the last used step is stored. Secrets are Fernet-encrypted with a separate key, `MFA_ENCRYPTION_KEYS`. There are 10 Argon2-hashed recovery codes. Sign-in creates no session until the second factor is proven: a challenge lasting 5 minutes, single use, with 5 attempts plus IP and user rate limits.
2. **Platform tools require an MFA-verified session.** The check sits in the single central dependency, `require_permission`. The `PLATFORM_MFA_REQUIRED` setting defaults to on in staging and production and off in development and test. Production refuses to start without `MFA_ENCRYPTION_KEYS`, or with the setting forced off. Turning MFA off un-verifies the user's sessions.
3. **Privacy operations** are workspace-scoped with RLS and need `privacy.manage` (owner and admin):
   - Retention for transcripts, AI results and call numbers (recordings keep the Phase 15 policy).
   - Legal hold, which requires a reason and is audited.
   - Data-subject **access** (JSON export, 7-day expiry, download audited) and **erasure**.
   - **Four-eyes:** a different admin must approve each request.
   - **Erasure** propagates to:
     - transcripts and their segments
     - AI results, labels, feedback and quality reviews
     - voice turns and call notes
     - recordings deleted at the provider (a failure is recorded, never hidden)
     - campaign and dialer queue copies, and favourites
     - lead notes and custom fields
   - Aggregate call rows remain, with the number replaced by `[erased]`. A salted SHA-256 phone hash keeps an erased person uncallable if they are re-imported; the number itself is not stored.
   - Legal hold blocks erasure and purges.
   - Every purge writes a `deletion_jobs` row. The application cannot update or delete these rows.
4. **Operations console (`/operations`)** for platform staff:
   - Health checks are measured values with an owner and a timestamp, each one of Passed / Failed / Needs review / Not tested / Risk accepted. The checks cover the database, the worker heartbeat, backup age and encryption, the last restore test, staff MFA coverage, open findings, queues and dead letters, deletion failures and sign-in failures.
   - Findings register: seeded with the audit results. "Fixed" requires evidence. Risk acceptance requires a reason and an expiry, and a critical risk also needs compensating controls.
   - Incidents: tied to runbooks, with a timeline. Sev1 and Sev2 cannot close without a post-incident review.
   - Backup runs and restore tests.
   - Deployment records: production go-live is blocked until all six approver roles approve.
   - Launch checklist: "passed" requires evidence.
   - Audit search.
   - Incident session revocation for a whole workspace.
5. **Backups:** `infra/scripts/ops/backup.sh` runs `pg_dump` (custom format) and encrypts with AES-256-CBC + PBKDF2 (200k iterations) using a key _file_. It records the SHA-256 and creates files with umask 077. `restore-test.sh` refuses any file whose checksum is not recorded. It restores into an isolated scratch database, compares schema revision, RLS table count, constraint count and row counts, and records the duration (RTO evidence) and the backup age (RPO evidence). **RPO and RTO targets are not invented**; they await approval.
6. **CI supply chain:** a new job builds both images, generates SPDX SBOMs (Syft), fails on unfixed CRITICAL image vulnerabilities (Trivy), and uploads the digests and SBOMs as release evidence.
7. **Worker heartbeat** in `ops_heartbeats`, every 30 s.

## Consequences / owner actions

- Set `MFA_ENCRYPTION_KEYS` and enrol every platform user. Create the backup key file, schedule backups and copy them off-host.
- Enable GitHub branch protection with CI as a required check, and confirm the first CI and supply-chain runs are green.
- Approve RPO/RTO, the retention matrix, the recording and consent policy, and on-call ownership. Wire the alerts.
- Commission an independent penetration test. Provision staging.
- Not built:
  - Support impersonation (deliberately not offered).
  - Object storage migration, WAF/edge and DB TLS (infrastructure).
  - Automated alert delivery.
  - Data correction workflow (edits already go through the audited CRM).
