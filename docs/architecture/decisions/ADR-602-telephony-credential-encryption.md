# ADR-602 — Telephony Credential Encryption

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-30
- **Phase:** 06

## Context

Tenants store carrier credentials (e.g. Twilio Auth Token) in KVL. The spec (§8) prefers a dedicated secrets manager. When none is available, it requires documented encrypted storage with keys kept outside the database. No managed secrets service is part of the current deployment (ADR-006).

## Decision

- **Envelope:** Fernet (AES-128-CBC + HMAC-SHA256) via `cryptography`, wrapped in `MultiFernet`.
- **Keys:** `TELEPHONY_ENCRYPTION_KEYS` env var, comma-separated, newest first. The first key encrypts; all keys decrypt. Keys never touch the database or git. **Required** in staging/production (startup fails without it).
- **Storage:** secret values live only in `telephony_secrets.ciphertext` (tenant-scoped, RLS). `telephony_providers.secret_reference` points to that row; `config_public` holds non-secret fields only; `secret_hint` keeps the last 4 characters for display.
- **Exposure:** plaintext exists only in memory while an adapter calls the provider. It is never returned by the API, never logged (key-based redaction plus phone masking), never audited by value, and never exported.
- **Rotation of a tenant credential:** `POST …/rotate-credentials` stores a new ciphertext, **deletes** the old row (crypto-shred), and resets the provider to `configured` + disabled until a new test passes.
- **Rotation of the encryption key:** prepend the new key, deploy, run `python -m app.cli telephony-reencrypt-secrets` (re-encrypts every tenant's rows under the new key, tenant by tenant under RLS), then remove the old key.
- **Decommission:** deleting a provider soft-deletes it and destroys its ciphertext.

## Migration path

The service only uses `store_secret` / `load_secret` / `delete_secret`. Moving to AWS Secrets Manager, GCP Secret Manager or Vault means changing `secrets.py` so `secret_reference` becomes an external key. No caller changes.

## Consequences

Losing every configured key makes stored credentials unrecoverable: tenants re-enter them, and the API returns `secrets_unavailable` (503) instead of failing silently. Back up keys separately from database backups.
