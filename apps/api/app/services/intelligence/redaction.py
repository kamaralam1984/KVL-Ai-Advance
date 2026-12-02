"""Transcript redaction (spec §8). Pure functions, versioned.

Runs before the searchable text is stored and before anything is sent to an AI model.
Pattern-based: it WILL miss some sensitive data (spoken numbers split across words,
unusual formats) and may over-mask; that limitation is shown in the UI and documented.
Payment cards are only masked when the digits pass the Luhn check, to avoid masking
ordinary numbers; phone-like digit runs are masked regardless.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

VERSION: Final = "r1"
EMAIL: Final = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD: Final = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
PHONE: Final = re.compile(r"(?<![\w])(?:\+?\d[\d ()-]{7,}\d)(?![\w])")
# India: Aadhaar (12 digits, often 4-4-4), PAN (AAAAA9999A). US SSN (123-45-6789).
AADHAAR: Final = re.compile(r"(?<!\d[ -])(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?![ -]?\d)")
PAN: Final = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
SSN: Final = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")


@dataclass(frozen=True)
class Policy:
    phone: bool = True
    email: bool = True
    payment: bool = True
    gov_id: bool = True
    custom: tuple[tuple[str, str], ...] = ()  # (label, regex)


@dataclass
class Result:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d > 4 else d * 2
        total, alt = total + d, not alt
    return total % 10 == 0


def validate_custom(pattern: str) -> str | None:
    """Error message for an unusable tenant pattern, else None."""
    if len(pattern) > 200:
        return "Pattern is too long (max 200 characters)."
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        return f"Invalid pattern: {exc.msg}."
    if rx.search(""):
        return "The pattern matches empty text."
    return None


def redact(text: str, policy: Policy) -> Result:
    counts: dict[str, int] = {}

    def sub(rx: re.Pattern[str], tag: str, s: str, check: object = None) -> str:
        def rep(m: re.Match[str]) -> str:
            if check is not None and not check(m.group(0)):  # type: ignore[operator]
                return m.group(0)
            counts[tag] = counts.get(tag, 0) + 1
            return f"[{tag}]"

        return rx.sub(rep, s)

    out = text
    if policy.email:
        out = sub(EMAIL, "EMAIL", out)
    if policy.payment:
        out = sub(CARD, "CARD", out, lambda v: _luhn(re.sub(r"\D", "", v)))
    if policy.gov_id:
        out = sub(SSN, "ID", out)
        out = sub(PAN, "ID", out)
        out = sub(AADHAAR, "ID", out)
    if policy.phone:
        out = sub(PHONE, "PHONE", out, lambda v: len(re.sub(r"\D", "", v)) >= 8)
    for label, pattern in policy.custom:
        tag = re.sub(r"[^A-Z0-9_]", "", label.upper())[:20] or "REDACTED"
        try:
            out = sub(re.compile(pattern), tag, out)
        except re.error:
            continue
    return Result(out, counts)
