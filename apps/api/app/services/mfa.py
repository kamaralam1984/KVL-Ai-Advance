"""Two-step sign-in with TOTP (RFC 6238) — Phase 20, ADR-2001.

* Standard algorithm only: HMAC-SHA1, 30 s steps, 6 digits, ±1 step clock drift — what every
  authenticator app implements. No custom cryptography.
* The shared secret is encrypted at rest with a separate Fernet key (MFA_ENCRYPTION_KEYS).
* A code is accepted once (the last used step is stored) — a captured code cannot be replayed.
* 10 single-use recovery codes, stored as Argon2 hashes, shown once.
* Sign-in with MFA: the password step returns a short-lived, single-use, attempt-limited
  challenge; only a correct code turns it into a session (marked MFA-verified).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, ServiceUnavailableError, UnauthorizedError
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.db.models import User, UserSession
from app.db.models_ops import MfaChallenge, UserMfa
from app.services.security_events import record_event

STEP_S = 30
DIGITS = 6
DRIFT_STEPS = 1
CHALLENGE_TTL = timedelta(minutes=5)
CHALLENGE_MAX_ATTEMPTS = 5
RECOVERY_CODES = 10
ISSUER = "KVL AI CALL"


def utcnow() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ TOTP primitives


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret_b32: str) -> bytes:
    pad = "=" * (-len(secret_b32) % 8)
    return base64.b32decode(secret_b32.upper() + pad)


def totp(secret_b32: str, step: int) -> str:
    digest = hmac.new(_key(secret_b32), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**DIGITS)
    return str(code).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((now if now is not None else time.time()) // STEP_S)


def match_step(
    secret_b32: str, code: str, *, after_step: int | None, now: float | None = None
) -> int | None:
    """Return the matching step within the drift window, never one already used."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != DIGITS:
        return None
    base = current_step(now)
    for step in range(base - DRIFT_STEPS, base + DRIFT_STEPS + 1):
        if after_step is not None and step <= after_step:
            continue
        if hmac.compare_digest(totp(secret_b32, step), code):
            return step
    return None


def provisioning_uri(secret_b32: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={STEP_S}"


# ------------------------------------------------------------------ storage


def _box() -> MultiFernet:
    keys = get_settings().mfa_encryption_keys
    if not keys:
        raise ServiceUnavailableError(
            "Two-step sign-in is not configured on this server (MFA_ENCRYPTION_KEYS).",
            code="mfa_unavailable",
        )
    try:
        return MultiFernet([Fernet(k.get_secret_value().encode()) for k in keys])
    except (ValueError, TypeError):
        raise ServiceUnavailableError(
            "The MFA encryption key is invalid.", code="mfa_unavailable"
        ) from None


def _secret(row: UserMfa) -> str:
    try:
        return _box().decrypt(row.secret_encrypted.encode()).decode()
    except InvalidToken:
        raise ServiceUnavailableError(
            "The MFA secret cannot be decrypted (key rotated away?).", code="mfa_unavailable"
        ) from None


def factor(db: Session, user_id: uuid.UUID) -> UserMfa | None:
    return db.get(UserMfa, user_id)


def is_enabled(db: Session, user_id: uuid.UUID) -> bool:
    row = factor(db, user_id)
    return bool(row and row.enabled_at)


def status(db: Session, user: User, session: UserSession) -> dict[str, object]:
    row = factor(db, user.id)
    return {
        "enabled": bool(row and row.enabled_at),
        "enabled_at": row.enabled_at.isoformat() if row and row.enabled_at else None,
        "pending_enrollment": bool(row and not row.enabled_at),
        "recovery_codes_left": len(row.recovery_code_hashes) if row and row.enabled_at else 0,
        "session_verified": session.mfa_verified_at is not None,
        "available": bool(get_settings().mfa_encryption_keys),
        "required_for_platform": get_settings().mfa_required_for_platform,
    }


def _new_recovery_codes() -> tuple[list[str], list[str]]:
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(RECOVERY_CODES)]
    return codes, [hash_password(c) for c in codes]


# ------------------------------------------------------------------ enrollment


def begin_enrollment(db: Session, user: User) -> dict[str, str]:
    row = factor(db, user.id)
    if row and row.enabled_at:
        raise ConflictError(
            "Two-step sign-in is already on. Turn it off first to re-enroll.",
            code="mfa_already_enabled",
        )
    secret = new_secret()
    enc = _box().encrypt(secret.encode()).decode()
    if row is None:
        db.add(UserMfa(user_id=user.id, secret_encrypted=enc, recovery_code_hashes=[]))
    else:
        row.secret_encrypted, row.last_used_step = enc, None
    db.commit()
    return {"secret": secret, "otpauth_uri": provisioning_uri(secret, user.email)}


def confirm_enrollment(
    db: Session, user: User, session: UserSession, code: str, client: ClientInfo
) -> list[str]:
    row = factor(db, user.id)
    if row is None or row.enabled_at:
        raise ConflictError("Start enrollment first.", code="mfa_not_enrolling")
    step = match_step(_secret(row), code, after_step=row.last_used_step)
    if step is None:
        record_event(
            db,
            "mfa_changed",
            "failure",
            user_id=user.id,
            client=client,
            details={"action": "enroll", "reason": "bad_code"},
        )
        db.commit()
        raise AppError(
            "That code is not valid. Check the time on your phone and try the newest code.",
            code="mfa_invalid_code",
        )
    codes, hashes = _new_recovery_codes()
    now = utcnow()
    row.enabled_at, row.last_used_step = now, step
    row.recovery_code_hashes, row.recovery_codes_generated_at = hashes, now
    session.mfa_verified_at = now  # the person just proved the factor in this session
    record_event(
        db, "mfa_changed", "success", user_id=user.id, client=client, details={"action": "enabled"}
    )
    db.commit()
    return codes


def _consume(db: Session, row: UserMfa, code: str) -> str | None:
    """Accept a TOTP code (once) or a recovery code (once). Returns the method used."""
    step = match_step(_secret(row), code, after_step=row.last_used_step)
    if step is not None:
        row.last_used_step = step
        return "totp"
    cleaned = code.strip().lower()
    for h in list(row.recovery_code_hashes):
        if verify_password(h, cleaned):
            row.recovery_code_hashes = [x for x in row.recovery_code_hashes if x != h]
            return "recovery_code"
    return None


def disable(db: Session, user: User, code: str, client: ClientInfo) -> None:
    row = factor(db, user.id)
    if row is None or not row.enabled_at:
        raise ConflictError("Two-step sign-in is not on.", code="mfa_not_enabled")
    if _consume(db, row, code) is None:
        record_event(
            db,
            "mfa_changed",
            "failure",
            user_id=user.id,
            client=client,
            details={"action": "disable", "reason": "bad_code"},
        )
        db.commit()
        raise AppError("That code is not valid.", code="mfa_invalid_code")
    db.delete(row)
    # Sessions verified with the removed factor lose platform access until re-verified.
    for s in db.scalars(
        select(UserSession).where(
            UserSession.user_id == user.id, UserSession.mfa_verified_at.is_not(None)
        )
    ):
        s.mfa_verified_at = None
    record_event(
        db, "mfa_changed", "success", user_id=user.id, client=client, details={"action": "disabled"}
    )
    db.commit()


def regenerate_recovery_codes(db: Session, user: User, code: str, client: ClientInfo) -> list[str]:
    row = factor(db, user.id)
    if row is None or not row.enabled_at:
        raise ConflictError("Two-step sign-in is not on.", code="mfa_not_enabled")
    if _consume(db, row, code) is None:
        raise AppError("That code is not valid.", code="mfa_invalid_code")
    codes, hashes = _new_recovery_codes()
    row.recovery_code_hashes, row.recovery_codes_generated_at = hashes, utcnow()
    record_event(
        db,
        "mfa_changed",
        "success",
        user_id=user.id,
        client=client,
        details={"action": "recovery_codes_regenerated"},
    )
    db.commit()
    return codes


def step_up(db: Session, user: User, session: UserSession, code: str, client: ClientInfo) -> None:
    """Verify the factor inside an existing session (e.g. before opening platform tools)."""
    row = factor(db, user.id)
    if row is None or not row.enabled_at:
        raise ConflictError("Turn on two-step sign-in first.", code="mfa_not_enabled")
    method = _consume(db, row, code)
    if method is None:
        record_event(
            db,
            "mfa_verify",
            "failure",
            user_id=user.id,
            client=client,
            details={"stage": "step_up"},
        )
        db.commit()
        raise AppError("That code is not valid.", code="mfa_invalid_code")
    session.mfa_verified_at = utcnow()
    record_event(
        db,
        "mfa_verify",
        "success",
        user_id=user.id,
        client=client,
        details={"stage": "step_up", "method": method},
    )
    db.commit()


# ------------------------------------------------------------------ sign-in challenge


def create_challenge(db: Session, user: User, client: ClientInfo) -> str:
    token = new_token()
    db.add(
        MfaChallenge(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=utcnow() + CHALLENGE_TTL,
            ip_address=client.ip,
        )
    )
    db.flush()
    return token


def resolve_challenge(db: Session, token: str, code: str, client: ClientInfo) -> tuple[User, str]:
    """Return the user once the second factor is correct. Fails closed on any doubt."""
    ch = db.scalar(
        select(MfaChallenge).where(MfaChallenge.token_hash == hash_token(token)).with_for_update()
    )
    expired = UnauthorizedError(
        "This sign-in attempt expired. Sign in again.", code="mfa_challenge_expired"
    )
    if (
        ch is None
        or ch.used_at is not None
        or ch.expires_at <= utcnow()
        or ch.attempts >= CHALLENGE_MAX_ATTEMPTS
    ):
        raise expired
    ch.attempts += 1
    user = db.get(User, ch.user_id)
    row = factor(db, ch.user_id)
    if user is None or user.status != "active" or row is None or not row.enabled_at:
        db.commit()
        raise expired
    method = _consume(db, row, code)
    if method is None:
        record_event(
            db,
            "mfa_verify",
            "failure",
            user_id=user.id,
            client=client,
            details={"stage": "sign_in", "attempt": ch.attempts},
        )
        db.commit()
        if ch.attempts >= CHALLENGE_MAX_ATTEMPTS:
            raise expired
        raise AppError("That code is not valid.", code="mfa_invalid_code")
    ch.used_at = utcnow()
    record_event(
        db,
        "mfa_verify",
        "success",
        user_id=user.id,
        client=client,
        details={"stage": "sign_in", "method": method},
    )
    return user, method
