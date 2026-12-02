"""Password hashing, password policy and opaque token primitives (ADR-201).

- Passwords: Argon2id via argon2-cffi (library defaults follow RFC 9106 guidance).
- Tokens: 256-bit random, URL-safe. Only SHA-256 digests are ever persisted, so a
  database leak does not yield usable session, reset or verification tokens.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PASSWORD_MAX_LENGTH = 128

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


@lru_cache
def dummy_password_hash() -> str:
    """Hash verified when an account does not exist, so response timing does not
    reveal whether an email is registered."""
    return _hasher.hash(secrets.token_urlsafe(16))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(raw: str, expected_hash: str) -> bool:
    return hmac.compare_digest(hash_token(raw), expected_hash)


def fingerprint(value: str) -> str:
    """Stable, non-reversible identifier for rate-limit keys and log correlation."""
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Password policy — length-based, no composition rules (NIST SP 800-63B).
# ---------------------------------------------------------------------------

# Long but predictable passwords that pass the length check. Short common
# passwords are already rejected by the minimum length.
_COMMON_PASSWORDS = frozenset(
    {
        "password1234",
        "password12345",
        "password123456",
        "passwordpassword",
        "123456789012",
        "1234567890123",
        "12345678901234",
        "123456123456",
        "qwertyuiopas",
        "qwertyuiop123",
        "qwerty123456",
        "1q2w3e4r5t6y",
        "iloveyou1234",
        "welcome12345",
        "letmein12345",
        "administrator",
        "adminadmin123",
        "changeme1234",
        "trustno11234",
        "football1234",
        "baseball1234",
        "abc123abc123",
        "aaaaaaaaaaaa",
        "abcdefghijkl",
        "kvlaicall123",
        "kvlaicall1234",
    }
)
_SEQUENCES = ("0123456789", "abcdefghijklmnopqrstuvwxyz", "qwertyuiopasdfghjklzxcvbnm")


def _is_trivial(lowered: str) -> bool:
    if len(set(lowered)) <= 2:
        return True
    return any(lowered in seq or lowered in seq[::-1] for seq in _SEQUENCES)


def password_problems(
    password: str, *, min_length: int, email: str | None = None, full_name: str | None = None
) -> list[str]:
    """Return user-facing reasons a password is rejected (empty list = acceptable)."""
    problems: list[str] = []
    if len(password) < min_length:
        problems.append(f"Use at least {min_length} characters.")
    if len(password) > PASSWORD_MAX_LENGTH:
        problems.append(f"Use at most {PASSWORD_MAX_LENGTH} characters.")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or _is_trivial(lowered):
        problems.append("This password is too common or predictable.")
    context: list[str] = []
    if email:
        local = email.split("@", 1)[0].lower()
        context.append(local)
    if full_name:
        context.extend(p for p in re.split(r"\W+", full_name.lower()) if p)
    if any(len(c) >= 4 and c in lowered for c in context):
        problems.append("Do not include your name or email address.")
    return problems
