# Backups & disaster recovery

## Backup

```bash
# once: a key file only operators can read (keep a copy in your password manager)
umask 077; openssl rand -base64 48 > /secure/kvl-backup.key
# every run (schedule with cron/systemd, e.g. hourly or nightly)
BACKUP_ENCRYPTION_KEY_FILE=/secure/kvl-backup.key infra/scripts/ops/backup.sh
```

- The backup is a `pg_dump` in custom format, encrypted with AES-256-CBC + PBKDF2 (200k iterations). It is written to `var/backups/` with permission 0600, and its SHA-256 is recorded in `backup_runs`.
- **Copy each `.enc` file off this host**, to separate storage with its own credentials. Until you do, finding `backups-offhost` stays open.
- Recordings live at the telephony provider; follow that provider's retention. Knowledge files are on the `kb` volume, so back the volume up with the same schedule.

## Restore test (evidence)

```bash
BACKUP_ENCRYPTION_KEY_FILE=/secure/kvl-backup.key infra/scripts/ops/restore-test.sh [file]
```

1. Refuses any file whose checksum is not a recorded successful backup (tamper check).
2. Restores into an isolated scratch database on the same server, then drops it.
3. Compares schema revision, RLS table count, constraint count and key row counts with live.
4. Records `duration_s` (restore time) and `data_loss_window_s` (backup age) in `restore_tests`.

**Evidence from 2026-12-02:** an encrypted 1.6 MB dump restored in 6 s. All checks matched:

- RLS tables 126/126
- constraints 757/757
- schema 0024

A deliberately tampered copy was refused (exit 3).

## Recovery objectives

RPO and RTO must be **approved by the business**. They are not set in code. Propose targets, then compare them with the measured restore evidence above and record the approval on the launch checklist (`operations.backups`).

## Full recovery outline

1. Provision Postgres 17 with the pgvector image.
2. Create the `kvl_app` role (see migration 0003).
3. Restore: `pg_restore --no-owner`.
4. Run `alembic upgrade head`.
5. Start the API and worker.
6. Reconcile external state:
   - telephony calls in `unknown` state, via the provider reconcile in the dialer worker
   - payments, via the Stripe dashboard and the billing provider-event retry
7. Verify tenant isolation with the smoke tests before reopening.
