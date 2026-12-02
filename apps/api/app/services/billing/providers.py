# ruff: noqa: E501
"""Payment providers (ADR-1901 §Providers).

* ``manual`` — always available. The workspace pays by bank transfer/UPI per the invoice;
  a platform staff member with ``billing.financial`` records the payment (reason required).
* ``stripe`` — hosted Checkout + signed webhooks. Disabled (and reported as such) until both
  STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are set. Card data never touches our servers.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError, ServiceUnavailableError

STRIPE_API = "https://api.stripe.com/v1"
SIGNATURE_TOLERANCE_S = 300


def stripe_available() -> bool:
    s = get_settings()
    return bool(s.stripe_secret_key and s.stripe_webhook_secret)


def status() -> dict[str, Any]:
    return {
        "manual": {"available": True, "detail": "Pay by bank transfer/UPI quoting the invoice number; staff confirm the payment."},
        "stripe": {"available": stripe_available(),
                   "detail": "Card checkout hosted by Stripe." if stripe_available() else "Not configured: STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are unset."},
    }  # fmt: skip


def _stripe_post(path: str, data: dict[str, str]) -> dict[str, Any]:
    key = get_settings().stripe_secret_key
    if key is None:
        raise ServiceUnavailableError(
            "Card payments are not configured.", code="provider_not_configured"
        )
    try:
        r = httpx.post(
            f"{STRIPE_API}{path}", data=data, auth=(key.get_secret_value(), ""), timeout=15
        )
    except httpx.HTTPError:
        raise ServiceUnavailableError(
            "The payment provider could not be reached. Try again.", code="provider_unavailable"
        ) from None
    if r.status_code >= 400:
        msg = (
            (r.json().get("error") or {}).get("message", "")
            if r.headers.get("content-type", "").startswith("application/json")
            else ""
        )
        raise AppError(
            f"The payment provider rejected the request. {msg[:200]}".strip(),
            code="provider_rejected",
        )
    out: dict[str, Any] = r.json()
    return out


def stripe_checkout(*, invoice_id: str, tenant_id: str, number: str, amount_minor: int, currency: str, email: str | None,
                    success_url: str, cancel_url: str) -> dict[str, str]:  # fmt: skip
    meta = {"invoice_id": invoice_id, "tenant_id": tenant_id, "invoice_number": number}
    data = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": invoice_id,
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": currency.lower(),
        "line_items[0][price_data][unit_amount]": str(amount_minor),
        "line_items[0][price_data][product_data][name]": f"KVL AI CALL invoice {number}",
    }
    for k, v in meta.items():
        data[f"metadata[{k}]"] = v
        data[f"payment_intent_data[metadata][{k}]"] = v
    if email:
        data["customer_email"] = email
    out = _stripe_post("/checkout/sessions", data)
    return {"id": out["id"], "url": out["url"]}


def stripe_refund(payment_intent: str, amount_minor: int) -> str:
    return str(
        _stripe_post("/refunds", {"payment_intent": payment_intent, "amount": str(amount_minor)})[
            "id"
        ]
    )


def verify_stripe_signature(
    payload: bytes, header: str | None, *, now: float | None = None
) -> None:
    """Stripe-Signature: t=<ts>,v1=<hex hmac-sha256 of "<ts>.<payload>">. Raises on any mismatch."""
    secret = get_settings().stripe_webhook_secret
    if secret is None:
        raise ServiceUnavailableError(
            "Stripe webhooks are not configured.", code="provider_not_configured"
        )
    parts: dict[str, list[str]] = {}
    for item in (header or "").split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        ts = int(parts["t"][0])
    except (KeyError, ValueError, IndexError):
        raise AppError("Invalid signature.", code="invalid_signature") from None
    if abs((now or time.time()) - ts) > SIGNATURE_TOLERANCE_S:
        raise AppError("Signature timestamp outside tolerance.", code="invalid_signature")
    expected = hmac.new(
        secret.get_secret_value().encode(), f"{ts}.".encode() + payload, hashlib.sha256
    ).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise AppError("Invalid signature.", code="invalid_signature")


def minimize_stripe_event(event: dict[str, Any]) -> dict[str, Any]:
    """Keep only what billing needs (no card details, addresses or customer PII)."""
    obj = (event.get("data") or {}).get("object") or {}
    return {
        "object": obj.get("object"),
        "id": obj.get("id"),
        "payment_intent": obj.get("payment_intent")
        if isinstance(obj.get("payment_intent"), str)
        else None,
        "amount": obj.get("amount_total", obj.get("amount")),
        "currency": obj.get("currency"),
        "status": obj.get("status"),
        "payment_status": obj.get("payment_status"),
        "metadata": {
            k: v
            for k, v in (obj.get("metadata") or {}).items()
            if k in ("invoice_id", "tenant_id", "invoice_number")
        },
        "failure_message": ((obj.get("last_payment_error") or {}).get("message") or "")[:200]
        or None,
    }
