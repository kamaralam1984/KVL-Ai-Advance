"""Field normalisation and validation shared by the API, bulk actions and imports."""

from __future__ import annotations

import re
from typing import Any, Final
from urllib.parse import urlsplit

import phonenumbers
from email_validator import EmailNotValidError, validate_email

from app.core.errors import AppError

LANGUAGE_RE: Final = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
# Default phone region from the workspace locale (Phase 3 settings).
LOCALE_REGION: Final[dict[str, str]] = {"en-IN": "IN", "hi-IN": "IN", "en-US": "US", "en-GB": "GB"}


class FieldError(AppError):
    status_code = 422
    code = "invalid_field"

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message, details={"field": field})
        self.field = field


def default_region(tenant_settings: dict[str, Any]) -> str | None:
    return LOCALE_REGION.get(str(tenant_settings.get("locale") or ""))


def normalize_phone(raw: str | None, region: str | None) -> str | None:
    """E.164 for numbers libphonenumber considers *valid* (not merely parseable).

    Numbers without a country code use the workspace's default region; when the
    workspace has no region a leading `+` is required.
    """
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    if len(text) > 40:
        raise FieldError("phone", "Phone number is too long.")
    try:
        parsed = phonenumbers.parse(text, None if text.startswith("+") else region)
    except phonenumbers.NumberParseException:
        hint = "" if region else " Include the country code (e.g. +91…)."
        raise FieldError("phone", f"Not a recognisable phone number.{hint}") from None
    if not phonenumbers.is_valid_number(parsed):
        raise FieldError("phone", "This phone number is not valid for its country.")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return validate_email(str(raw).strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise FieldError("email", "Not a valid email address.") from None


def normalize_language(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    value = str(raw).strip().replace("_", "-")
    parts = value.split("-")
    value = parts[0].lower() + (f"-{parts[1].upper()}" if len(parts) > 1 else "")
    if not LANGUAGE_RE.match(value):
        raise FieldError("preferred_language", "Use a language code such as en, hi or en-IN.")
    return value


def normalize_website(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    value = str(raw).strip()
    scheme = re.match(r"^([a-z][a-z0-9+.-]*):", value, re.I)
    if scheme and scheme.group(1).lower() not in ("http", "https"):
        raise FieldError("website", "Only http(s) website addresses are allowed.")
    if not scheme:
        value = f"https://{value}"
    host = urlsplit(value).hostname or ""
    if (
        len(value) > 300
        or re.search(r"\s", value)
        or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host, re.I)
    ):
        raise FieldError("website", "Not a valid website address.")
    return value


def clean_text(raw: Any, field: str, max_len: int) -> str | None:
    if raw is None:
        return None
    value = " ".join(str(raw).split())
    if not value:
        return None
    if len(value) > max_len:
        raise FieldError(field, f"Use at most {max_len} characters.")
    return value


def mask_phone(e164: str | None) -> str | None:
    if not e164:
        return None
    return f"{e164[:3]}{'•' * max(0, len(e164) - 5)}{e164[-2:]}"


def mask_email(email: str | None) -> str | None:
    if not email:
        return None
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"
