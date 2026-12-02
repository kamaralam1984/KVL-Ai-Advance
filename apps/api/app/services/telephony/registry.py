"""Provider registry: which adapters exist, their config schema, and construction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final

import httpx

from app.core.config import Environment, get_settings
from app.core.errors import AppError
from app.services.telephony.adapters.base import ProviderAdapter, WebhookEvent
from app.services.telephony.adapters.twilio import TwilioAdapter


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    secret: bool
    pattern: str
    help: str


@dataclass(frozen=True)
class ProviderSpec:
    key: str
    name: str
    description: str
    fields: tuple[FieldSpec, ...]
    docs_url: str


PROVIDERS: Final[dict[str, ProviderSpec]] = {
    "twilio": ProviderSpec(
        key="twilio",
        name="Twilio",
        description="Twilio Programmable Voice: outbound/inbound calls, numbers, status callbacks.",
        fields=(
            FieldSpec(
                "account_sid",
                "Account SID",
                False,
                r"^AC[0-9a-fA-F]{32}$",
                "Starts with AC; Twilio Console → Account info.",
            ),
            FieldSpec(
                "auth_token",
                "Auth Token",
                True,
                r"^[0-9a-fA-F]{32}$",
                "32 hex characters; kept encrypted and never shown again.",
            ),
        ),
        docs_url="https://www.twilio.com/docs/voice/api",
    ),
}

# Test hook: contract tests inject an httpx MockTransport (never used in production).
_TEST_TRANSPORT: dict[str, httpx.BaseTransport | None] = {"twilio": None}


def get_spec(key: str) -> ProviderSpec:
    spec = PROVIDERS.get(key)
    if spec is None:
        raise AppError("Unsupported telephony provider.", code="unsupported_provider")
    return spec


def validate_config(
    key: str, values: dict[str, Any], *, partial: bool = False
) -> tuple[dict[str, str], dict[str, str]]:
    """Split + validate into (public, secret). Unknown keys are rejected."""
    spec = get_spec(key)
    known = {f.key: f for f in spec.fields}
    unknown = set(values) - set(known)
    if unknown:
        raise AppError(
            "Unknown configuration field.",
            code="invalid_config",
            details={"field": sorted(unknown)[0]},
        )
    public: dict[str, str] = {}
    secret: dict[str, str] = {}
    for f in spec.fields:
        raw = values.get(f.key)
        if raw is None:
            if partial:
                continue
            raise AppError(
                f"{f.label} is required.", code="invalid_config", details={"field": f.key}
            )
        val = str(raw).strip()
        if not re.fullmatch(f.pattern, val):
            raise AppError(
                f"{f.label} is not in the expected format.",
                code="invalid_config",
                details={"field": f.key},
            )
        (secret if f.secret else public)[f.key] = val
    return public, secret


def build_adapter(key: str, public: dict[str, Any], secret: dict[str, Any]) -> ProviderAdapter:
    settings = get_settings()
    if key == "twilio":
        base = settings.telephony_twilio_api_base
        if settings.app_env not in (Environment.DEVELOPMENT, Environment.TEST):
            base = "https://api.twilio.com"
        return TwilioAdapter(
            account_sid=str(public["account_sid"]),
            auth_token=str(secret["auth_token"]),
            base_url=base,
            timeout_s=settings.telephony_http_timeout_s,
            transport=_TEST_TRANSPORT.get("twilio"),
        )
    raise AppError("Unsupported telephony provider.", code="unsupported_provider")


def parse_webhook(key: str, params: dict[str, str]) -> WebhookEvent:
    if key == "twilio":
        return TwilioAdapter.parse_webhook(params)
    raise AppError("Unsupported telephony provider.", code="unsupported_provider")


def webhook_url(key: str, provider_id: object) -> str:
    return f"{get_settings().public_api_base_url}/api/v1/webhooks/telephony/{key}/{provider_id}"


def voice_url(key: str, provider_id: object) -> str:
    """Phase 7 softphone: the TwiML App's Voice URL (signed like status callbacks)."""
    return f"{webhook_url(key, provider_id)}/voice"
