"""Credential encryption at rest (ADR-602).

Fernet (AES-128-CBC + HMAC-SHA256) via `cryptography`. Keys come from
TELEPHONY_ENCRYPTION_KEYS (outside the database); the first key encrypts, all keys
decrypt, so keys can be rotated and old ciphertexts re-encrypted. Plaintext
credentials exist only in memory while calling the provider.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models_telephony import TelephonySecret
from app.db.session import set_rls_context


class SecretsUnavailableError(AppError):
    status_code = 503
    code = "secrets_unavailable"


def _box() -> MultiFernet:
    keys = get_settings().telephony_encryption_keys
    if not keys:
        raise SecretsUnavailableError(
            "Credential encryption is not configured on this server (TELEPHONY_ENCRYPTION_KEYS)."
        )
    try:
        return MultiFernet([Fernet(k.get_secret_value().encode()) for k in keys])
    except (ValueError, TypeError):
        raise SecretsUnavailableError("Credential encryption key is invalid.") from None


def store_secret(db: Session, tenant_id: uuid.UUID, values: dict[str, str]) -> uuid.UUID:
    token = _box().encrypt(json.dumps(values, separators=(",", ":")).encode())
    row = TelephonySecret(tenant_id=tenant_id, ciphertext=token, key_version=0)
    db.add(row)
    db.flush()
    return row.id


def load_secret(db: Session, tenant_id: uuid.UUID, secret_id: uuid.UUID | None) -> dict[str, Any]:
    if secret_id is None:
        raise AppError("This provider has no credentials saved.", code="credentials_missing")
    row = db.get(TelephonySecret, secret_id)
    if row is None or row.tenant_id != tenant_id:
        raise AppError("This provider has no credentials saved.", code="credentials_missing")
    try:
        return dict(json.loads(_box().decrypt(bytes(row.ciphertext))))
    except InvalidToken:
        raise SecretsUnavailableError(
            "Stored credentials cannot be decrypted with the configured keys."
        ) from None


def delete_secret(db: Session, tenant_id: uuid.UUID, secret_id: uuid.UUID | None) -> None:
    """Crypto-shred: removing the ciphertext makes the credential unrecoverable."""
    if secret_id is None:
        return
    row = db.get(TelephonySecret, secret_id)
    if row is not None and row.tenant_id == tenant_id:
        db.delete(row)


def reencrypt_all(db: Session) -> int:
    """Operator task after adding a new primary key: re-encrypt every stored credential
    under it, tenant by tenant (RLS). Afterwards the old key can be removed."""
    from app.services.telephony.operator import tenant_ids

    box = _box()
    count = 0
    for tenant_id in tenant_ids(db):
        set_rls_context(db, tenant_id=str(tenant_id))
        rows = db.scalars(select(TelephonySecret).where(TelephonySecret.tenant_id == tenant_id))
        for row in rows:
            row.ciphertext = box.rotate(bytes(row.ciphertext))
            count += 1
        db.commit()
    return count


def hint(value: str) -> str:
    return f"••••{value[-4:]}" if len(value) >= 8 else "••••"
