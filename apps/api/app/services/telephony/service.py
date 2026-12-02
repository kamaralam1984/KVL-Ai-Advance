"""Telephony service: providers, numbers, controlled call initiation, lifecycle,
webhook ingestion/processing/replay, reconciliation and diagnostics.

Status values always come from a real provider response or a verified webhook —
never from configuration alone (spec §2, §6).
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

import phonenumbers
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext
from app.db.models import TenantAuditEvent, User
from app.db.models_crm import Lead
from app.db.models_telephony import (
    TelephonyCall,
    TelephonyCallEvent,
    TelephonyNumber,
    TelephonyProvider,
    TelephonyWebhookEvent,
)
from app.db.session import set_rls_context
from app.services.telephony import circuit, operator, registry
from app.services.telephony import secrets as vault
from app.services.telephony.adapters.base import (
    CallInfo,
    CallRequest,
    ProviderAdapter,
    ProviderError,
    WebhookEvent,
)
from app.services.telephony.adapters.twilio import mask_e164
from app.services.telephony.lifecycle import (
    EVENT_FOR_STATUS,
    SUCCESSFUL_CONNECT,
    can_transition,
    is_terminal,
)
from app.services.tenant_audit import record_tenant_event

logger = logging.getLogger("kvl.telephony")

TEST_CALL_MESSAGE: Final = (
    "This is a test call from KVL AI CALL to verify your telephony connection. "
    "No action is needed. Goodbye."
)
AMBIGUOUS_GRACE: Final = timedelta(minutes=5)
# Channels where the provider call IS the customer call (no separate agent leg).
DIRECT_CHANNELS: Final = frozenset({"provider_message", "ai_voice", "inbound", "conference"})


def now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ providers


def list_providers(ctx: TenantContext) -> list[TelephonyProvider]:
    return list(
        ctx.db.scalars(
            select(TelephonyProvider)
            .where(
                TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.deleted_at.is_(None)
            )
            .order_by(TelephonyProvider.created_at)
        )
    )


def get_provider(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    p = ctx.db.scalar(
        select(TelephonyProvider).where(
            TelephonyProvider.id == provider_id,
            TelephonyProvider.tenant_id == ctx.tenant_id,
            TelephonyProvider.deleted_at.is_(None),
        )
    )
    if p is None:
        raise NotFoundError("Provider not found.", code="provider_not_found")
    return p


def adapter_for(db: Session, p: TelephonyProvider) -> ProviderAdapter:
    secret = vault.load_secret(db, p.tenant_id, p.secret_reference)
    return registry.build_adapter(p.provider_key, p.config_public, secret)


def _audit(
    ctx: TenantContext, event: str, p: TelephonyProvider | None = None, **details: Any
) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="telephony_provider" if p else "telephony",
        resource_id=p.id if p else None,
        details=details,
    )


def create_provider(
    ctx: TenantContext,
    *,
    provider_key: str,
    display_name: str,
    environment: str,
    config: dict[str, Any],
) -> TelephonyProvider:
    public, secret = registry.validate_config(provider_key, config)
    if environment not in ("sandbox", "production"):
        raise AppError("Environment must be sandbox or production.", code="invalid_config")
    p = TelephonyProvider(
        tenant_id=ctx.tenant_id,
        provider_key=provider_key,
        display_name=" ".join(display_name.split())[:80],
        environment=environment,
        status="configured",
        enabled=False,
        config_public=public,
        created_by=ctx.user_id,
        updated_by=ctx.user_id,
    )
    p.secret_reference = vault.store_secret(ctx.db, ctx.tenant_id, secret)
    p.secret_hint = vault.hint(next(iter(secret.values()), ""))
    ctx.db.add(p)
    ctx.db.flush()
    _audit(ctx, "telephony.provider.created", p, provider=provider_key, environment=environment)
    ctx.db.commit()
    return p


def update_provider(
    ctx: TenantContext, provider_id: uuid.UUID, *, display_name: str | None, environment: str | None
) -> TelephonyProvider:
    p = get_provider(ctx, provider_id)
    changed: dict[str, Any] = {}
    if display_name and display_name.strip() != p.display_name:
        p.display_name = " ".join(display_name.split())[:80]
        changed["display_name"] = p.display_name
    if environment and environment != p.environment:
        if environment not in ("sandbox", "production"):
            raise AppError("Environment must be sandbox or production.", code="invalid_config")
        p.environment, p.enabled, p.status = (
            environment,
            False,
            "configured",
        )  # re-verify after env change
        changed["environment"] = environment
    if changed:
        p.updated_by = ctx.user_id
        _audit(ctx, "telephony.provider.updated", p, changed=sorted(changed))
    ctx.db.commit()
    return p


def rotate_credentials(
    ctx: TenantContext, provider_id: uuid.UUID, config: dict[str, Any]
) -> TelephonyProvider:
    p = get_provider(ctx, provider_id)
    public, secret = registry.validate_config(p.provider_key, config)
    old = p.secret_reference
    p.secret_reference = vault.store_secret(ctx.db, ctx.tenant_id, secret)
    p.secret_hint = vault.hint(next(iter(secret.values()), ""))
    softphone = p.config_public.get("softphone")
    if softphone and public.get("account_sid") != p.config_public.get("account_sid"):
        # A different account: the old softphone key/app belong to the old account.
        vault.delete_secret(ctx.db, ctx.tenant_id, p.softphone_secret_reference)
        p.softphone_secret_reference, softphone = None, None
    p.config_public = {**public, **({"softphone": softphone} if softphone else {})}
    vault.delete_secret(ctx.db, ctx.tenant_id, old)
    # New credentials are unverified: calling stops until a passing test + activation.
    p.status, p.enabled, p.last_test_result, p.updated_by = "configured", False, None, ctx.user_id
    _audit(ctx, "telephony.provider.credentials_rotated", p)
    ctx.db.commit()
    return p


def test_provider(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    """Real connectivity check: credentials + account status + capabilities from the provider."""
    p = get_provider(ctx, provider_id)
    p.status = "testing"
    ctx.db.commit()
    adapter = adapter_for(ctx.db, p)
    try:
        account = adapter.validate_credentials()
        caps = adapter.get_capabilities()
        p.capabilities = {**caps.as_dict(), "account_type": account.account_type}
        p.status, p.last_test_result = "connected", "passed"
        kind = account.account_type or account.status
        p.last_test_message = f"Connected to {account.display_name or 'account'} ({kind})."
        circuit.record_success(p.id)
    except ProviderError as exc:
        p.status = (
            "error"
            if exc.code in ("auth_failed", "forbidden", "account_suspended")
            else "disconnected"
        )
        p.last_test_result, p.last_test_message = exc.code, exc.message
        p.enabled = False if p.status == "error" else p.enabled
    finally:
        _close(adapter)
    p.last_test_at = now()
    _audit(ctx, "telephony.provider.tested", p, result=p.last_test_result)
    ctx.db.commit()
    return p


def activate_provider(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    p = get_provider(ctx, provider_id)
    if (
        p.status != "connected"
        or p.last_test_result != "passed"
        or not p.last_test_at
        or now() - p.last_test_at > timedelta(hours=24)
    ):
        raise AppError(
            "Run a successful connection test (within 24 hours) before activating.",
            code="test_required",
        )
    p.enabled, p.updated_by = True, ctx.user_id
    _audit(ctx, "telephony.provider.activated", p)
    ctx.db.commit()
    return p


def disable_provider(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    p = get_provider(ctx, provider_id)
    p.enabled, p.status, p.updated_by = False, "disabled", ctx.user_id
    _audit(ctx, "telephony.provider.disabled", p)
    ctx.db.commit()
    return p


def delete_provider(ctx: TenantContext, provider_id: uuid.UUID) -> None:
    """Decommission: soft-delete (call history keeps its reference) + crypto-shred credentials."""
    p = get_provider(ctx, provider_id)
    if p.config_public.get("softphone"):
        _remove_softphone_remote(ctx.db, p)
    vault.delete_secret(ctx.db, ctx.tenant_id, p.softphone_secret_reference)
    vault.delete_secret(ctx.db, ctx.tenant_id, p.secret_reference)
    p.softphone_secret_reference = None
    p.config_public = {k: v for k, v in p.config_public.items() if k != "softphone"}
    p.secret_reference, p.enabled, p.status, p.deleted_at = None, False, "disabled", now()
    ctx.db.execute(
        text(
            "UPDATE telephony_numbers SET enabled = false, status = 'inactive' "
            "WHERE tenant_id = :t AND provider_id = :p"
        ),
        {"t": ctx.tenant_id, "p": p.id},
    )
    _audit(ctx, "telephony.provider.deleted", p)
    ctx.db.commit()


def _close(adapter: ProviderAdapter) -> None:
    close = getattr(adapter, "close", None)
    if callable(close):
        close()


# ------------------------------------------------------------------ numbers


def sync_numbers(ctx: TenantContext, provider_id: uuid.UUID) -> tuple[int, int, int]:
    p = get_provider(ctx, provider_id)
    if not p.capabilities.get("number_listing"):
        raise AppError(
            "Test the provider first (or it does not support listing numbers).", code="unsupported"
        )
    adapter = adapter_for(ctx.db, p)
    try:
        numbers = adapter.list_numbers()
    except ProviderError as exc:
        raise AppError(exc.message, code=f"provider_{exc.code}") from None
    finally:
        _close(adapter)
    seen: set[str] = set()
    added = 0
    stamp = now()
    existing = {
        n.provider_resource_id: n
        for n in ctx.db.scalars(
            select(TelephonyNumber).where(
                TelephonyNumber.tenant_id == ctx.tenant_id, TelephonyNumber.provider_id == p.id
            )
        )
    }
    for info in numbers:
        seen.add(info.resource_id)
        row = existing.get(info.resource_id)
        caps = {"voice": info.voice, "inbound": info.inbound, "outbound": info.outbound}
        if row is None:
            ctx.db.add(
                TelephonyNumber(
                    tenant_id=ctx.tenant_id,
                    provider_id=p.id,
                    provider_resource_id=info.resource_id,
                    number_e164=info.number_e164,
                    display_label=info.label,
                    country=info.country,
                    capabilities=caps,
                    status="active",
                    last_verified_at=stamp,
                )
            )
            added += 1
        else:
            row.number_e164, row.capabilities, row.status, row.last_verified_at = (
                info.number_e164,
                caps,
                "active",
                stamp,
            )
            row.country = info.country or row.country
    released = 0
    for rid, row in existing.items():
        if rid not in seen and row.status != "released":
            row.status, row.enabled, row.last_verified_at = (
                "released",
                False,
                stamp,
            )  # no longer on the account
            released += 1
    _audit(ctx, "telephony.numbers.synced", p, found=len(numbers), added=added, released=released)
    ctx.db.commit()
    return len(numbers), added, released


def list_numbers(ctx: TenantContext, provider_id: uuid.UUID | None = None) -> list[TelephonyNumber]:
    stmt = select(TelephonyNumber).where(TelephonyNumber.tenant_id == ctx.tenant_id)
    if provider_id:
        stmt = stmt.where(TelephonyNumber.provider_id == provider_id)
    return list(ctx.db.scalars(stmt.order_by(TelephonyNumber.status, TelephonyNumber.number_e164)))


def get_number(ctx: TenantContext, number_id: uuid.UUID) -> TelephonyNumber:
    n = ctx.db.scalar(
        select(TelephonyNumber).where(
            TelephonyNumber.id == number_id, TelephonyNumber.tenant_id == ctx.tenant_id
        )
    )
    if n is None:
        raise NotFoundError("Number not found.", code="number_not_found")
    return n


def update_number(
    ctx: TenantContext,
    number_id: uuid.UUID,
    *,
    label: str | None,
    purpose: str | None,
    enabled: bool | None,
) -> TelephonyNumber:
    n = get_number(ctx, number_id)
    if label is not None:
        n.display_label = label.strip()[:80] or None
    if purpose is not None:
        n.purpose = purpose.strip()[:80] or None
    if enabled is not None:
        if enabled and n.status != "active":
            raise AppError(
                "Only active numbers can be enabled. Sync numbers first.", code="number_inactive"
            )
        n.enabled = enabled
    _audit(ctx, "telephony.number.updated", None, number_id=str(n.id), enabled=n.enabled)
    ctx.db.commit()
    return n


# ------------------------------------------------------------------ calls


class CallBlockedError(AppError):
    status_code = 422


def _normalize_destination(raw: str) -> str:
    try:
        parsed = phonenumbers.parse(raw.strip(), None)
    except phonenumbers.NumberParseException:
        raise CallBlockedError(
            "Enter the destination in international format, e.g. +919876543210.",
            code="invalid_destination",
        ) from None
    if not phonenumbers.is_valid_number(parsed):
        raise CallBlockedError("The destination number is not valid.", code="invalid_destination")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _block(ctx: TenantContext, code: str, message: str, **details: Any) -> CallBlockedError:
    """Blocked attempts are audited (no call row is created)."""
    _audit(ctx, "telephony.call.blocked", None, reason=code, **details)
    ctx.db.commit()
    return CallBlockedError(message, code=code)


def initiate_call(
    ctx: TenantContext,
    limiter: RateLimiter,
    *,
    provider_id: uuid.UUID,
    from_number_id: uuid.UUID,
    to: str | None,
    lead_id: uuid.UUID | None,
    idempotency_key: str,
    source_type: str = "test",
    channel: str = "provider_message",
    agent_phone: str | None = None,
    twiml_factory: Callable[[TelephonyCall], str] | None = None,
) -> tuple[TelephonyCall, bool]:
    """Returns (call, created). Every policy check happens before the provider is contacted.

    Phase 8 `ai_voice`: after the call row is stored, `twiml_factory(call)` creates the
    voice session (and its single-use stream token) and returns the connect TwiML.

    Channels (Phase 7): `provider_message` plays the Phase 6 test message;
    `phone_bridge` rings `agent_phone` first and then dials the customer; `softphone`
    only records the authorised call — the browser connects it through the voice webhook.
    """
    existing = ctx.db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.tenant_id == ctx.tenant_id,
            TelephonyCall.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        return existing, False
    limiter.hit("telephony_call_user", str(ctx.user_id))
    limiter.hit("telephony_call_tenant", str(ctx.tenant_id))

    p = get_provider(ctx, provider_id)
    if not p.enabled or p.status not in ("connected", "degraded"):
        raise _block(
            ctx,
            "provider_not_active",
            "This provider is not active. Test and activate it first.",
            provider_id=str(p.id),
        )
    if not p.capabilities.get("outbound_calls"):
        raise _block(
            ctx, "capability_unsupported", "This provider does not support outbound calls."
        )
    number = ctx.db.scalar(
        select(TelephonyNumber).where(
            TelephonyNumber.id == from_number_id,
            TelephonyNumber.tenant_id == ctx.tenant_id,
            TelephonyNumber.provider_id == p.id,
        )
    )
    if (
        number is None
        or not number.enabled
        or number.status != "active"
        or not number.capabilities.get("outbound")
    ):
        raise _block(
            ctx,
            "caller_not_authorized",
            "Choose an active, enabled number from this provider with outbound voice.",
        )

    lead: Lead | None = None
    if lead_id is not None:
        lead = ctx.db.scalar(
            select(Lead).where(Lead.id == lead_id, Lead.tenant_id == ctx.tenant_id)
        )
        if lead is None or lead.archived_at is not None:
            raise _block(ctx, "lead_not_found", "Lead not found.")
        if lead.contact_eligibility != "eligible":
            raise _block(
                ctx,
                "contact_not_eligible",
                "This lead is not eligible to call: record consent (and no do-not-contact) first.",
                lead_id=str(lead.id),
                eligibility=lead.contact_eligibility,
            )
        if not lead.phone_e164:
            raise _block(ctx, "invalid_destination", "This lead has no phone number.")
        destination = lead.phone_e164
    else:
        if not to:
            raise CallBlockedError(
                "Enter a destination number or choose a lead.", code="invalid_destination"
            )
        destination = _normalize_destination(to)
        suppressed = ctx.db.scalar(
            select(func.count())
            .select_from(Lead)
            .where(
                Lead.tenant_id == ctx.tenant_id,
                Lead.phone_e164 == destination,
                Lead.contact_eligibility == "restricted",
            )
        )
        if suppressed:
            raise _block(
                ctx,
                "dnc_suppressed",
                "This number belongs to a do-not-contact lead in this workspace.",
            )
        if source_type == "manual":
            # A typed number that belongs to a CRM lead gets that lead's eligibility rules
            # (no consent bypass by typing the number instead of choosing the lead).
            matches = list(
                ctx.db.scalars(
                    select(Lead).where(
                        Lead.tenant_id == ctx.tenant_id,
                        Lead.phone_e164 == destination,
                        Lead.archived_at.is_(None),
                    )
                )
            )
            if any(m.contact_eligibility != "eligible" for m in matches):
                raise _block(
                    ctx,
                    "contact_not_eligible",
                    "This number belongs to a lead without recorded consent. "
                    "Record consent on the lead first.",
                )
            if len(matches) == 1:
                lead = matches[0]
    if destination == number.number_e164:
        raise CallBlockedError("A number cannot call itself.", code="invalid_destination")
    agent_e164: str | None = None
    if channel == "phone_bridge":
        if not p.capabilities.get("phone_bridge"):
            raise _block(
                ctx,
                "capability_unsupported",
                "This provider does not support phone-bridge calls (re-test it to refresh).",
            )
        if not agent_phone:
            raise CallBlockedError(
                "Set your bridge phone number in dialer settings first.",
                code="bridge_phone_missing",
            )
        agent_e164 = _normalize_destination(agent_phone)
        if agent_e164 in (destination, number.number_e164):
            raise CallBlockedError(
                "Your bridge phone must differ from the caller and destination numbers.",
                code="invalid_bridge_phone",
            )
    elif channel == "softphone":
        if not p.capabilities.get("softphone") or not p.config_public.get("softphone"):
            raise _block(
                ctx,
                "softphone_not_configured",
                "The browser softphone is not enabled for this provider.",
            )
    elif channel == "ai_voice":
        if not p.capabilities.get("media_streams"):
            raise _block(
                ctx,
                "capability_unsupported",
                "This provider does not support real-time call audio (re-test it to refresh).",
            )
        if twiml_factory is None:
            raise AppError("AI calls need a voice session.", code="invalid_channel")
    elif channel == "conference":
        # Phase 15 call center: the customer is dialled straight into a conference room
        # that the agent joins as a participant (hold, consult, monitoring, recording).
        if not p.capabilities.get("conference"):
            raise _block(
                ctx,
                "capability_unsupported",
                "This provider does not support conference calls (re-test it to refresh).",
            )
        if twiml_factory is None:
            raise AppError("Conference calls need a room.", code="invalid_channel")
    elif channel != "provider_message":
        raise AppError("Unknown call channel.", code="invalid_channel")
    from app.services.billing import entitlements as billing  # Phase 19: plan state + call minutes

    if channel == "conference":
        billing.require_feature(ctx.db, ctx.tenant_id, "call_center")
    billing.require_meter(ctx.db, ctx.tenant_id, "call_minutes")
    if circuit.is_open(p.id):
        raise _block(
            ctx,
            "provider_unavailable",
            "The provider is failing right now; calls are paused briefly.",
        )

    call = TelephonyCall(
        tenant_id=ctx.tenant_id,
        provider_id=p.id,
        caller_resource_id=number.id,
        direction="outbound",
        from_e164=number.number_e164,
        destination=destination,
        contact_id=lead.id if lead else None,
        initiated_by_user_id=ctx.user_id,
        source_type=source_type,
        normalized_status="created",
        start_requested_at=now(),
        idempotency_key=idempotency_key,
        channel=channel,
        agent_phone_e164=agent_e164,
    )
    ctx.db.add(call)
    try:
        # Persisted BEFORE contacting the provider, so an ambiguous outcome is never lost.
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        dup = ctx.db.scalar(
            select(TelephonyCall).where(
                TelephonyCall.tenant_id == ctx.tenant_id,
                TelephonyCall.idempotency_key == idempotency_key,
            )
        )
        if dup is None:
            raise
        return dup, False
    _event(
        ctx.db,
        call,
        "call.created",
        "created",
        None,
        None,
        {"source": source_type, "channel": channel},
    )
    if lead is not None:
        _lead_activity(ctx.db, call, "call.placed", ctx.user_id, channel=channel)

    if channel == "softphone":
        # Nothing is sent to the provider yet: the browser connects with this call id and
        # the signed voice webhook links the provider call (see voice_webhook).
        _audit(
            ctx,
            "telephony.call.authorized",
            None,
            call_id=str(call.id),
            provider_id=str(p.id),
            channel=channel,
            destination=mask_e164(destination),
            lead_id=str(lead.id) if lead else None,
        )
        ctx.db.commit()
        return call, True

    custom_twiml = (
        twiml_factory(call) if channel in ("ai_voice", "conference") and twiml_factory else None
    )
    adapter = adapter_for(ctx.db, p)
    try:
        bridge = channel == "phone_bridge"
        info = adapter.initiate_call(
            CallRequest(
                from_e164=number.number_e164 or "",
                to_e164=agent_e164 if bridge and agent_e164 else destination,
                status_callback_url=registry.webhook_url(p.provider_key, p.id),
                twiml_say=TEST_CALL_MESSAGE,
                bridge_to_e164=destination if bridge else None,
                twiml=custom_twiml,
            )
        )
        circuit.record_success(p.id)
        call.provider_call_id = info.provider_call_id
        if bridge:
            # The provider's answer is about the agent's phone, not the customer.
            _apply_agent_leg(ctx.db, call, info.normalized_status, info.provider_status, None)
            _apply(ctx.db, call, "initiating", None, None, source="initiate")
        else:
            _apply(
                ctx.db, call, info.normalized_status, info.provider_status, None, source="initiate"
            )
        outcome = "accepted"
    except ProviderError as exc:
        if exc.ambiguous:
            circuit.record_failure(p.id)
            call.normalized_status, call.provider_status = "unknown", "request_ambiguous"
            call.provider_error_code = exc.code
            call.safe_error_message = (
                "The provider did not confirm the request. Reconcile before retrying."
            )
            outcome = "ambiguous"
        else:
            call.normalized_status, call.provider_status = "failed", exc.provider_code or exc.code
            call.provider_error_code, call.safe_error_message = exc.code, exc.message
            if channel == "phone_bridge" and exc.code == "invalid_destination":
                call.safe_error_message = "The provider cannot call your bridge phone number."
            call.ended_at = now()
            outcome = "failed"
        _event(
            ctx.db,
            call,
            EVENT_FOR_STATUS[call.normalized_status],
            call.normalized_status,
            call.provider_status,
            None,
            {"error": exc.code},
        )
    finally:
        _close(adapter)
    _audit(
        ctx,
        f"telephony.call.{outcome}",
        None,
        call_id=str(call.id),
        provider_id=str(p.id),
        channel=channel,
        destination=mask_e164(destination),
        lead_id=str(lead.id) if lead else None,
    )
    ctx.db.commit()
    return call, True


def _lead_activity(
    db: Session, call: TelephonyCall, event_type: str, actor: uuid.UUID | None, **details: Any
) -> None:
    """CRM timeline entry that references the call record (no call data is copied)."""
    if call.contact_id is None:
        return
    from app.services.crm.leads import record_activity  # local: avoids import cycle

    lead = db.scalar(
        select(Lead).where(Lead.id == call.contact_id, Lead.tenant_id == call.tenant_id)
    )
    if lead is not None:
        record_activity(
            db, call.tenant_id, lead, event_type, actor, {"call_id": str(call.id), **details}
        )


def _apply_agent_leg(
    db: Session,
    call: TelephonyCall,
    status: str,
    provider_status: str | None,
    ts: datetime | None,
    *,
    source: str = "webhook",
) -> bool:
    """Agent leg (the agent's phone or browser) of a bridge/softphone call. It never
    changes the customer lifecycle directly — except that an agent leg that ends before
    the customer was dialled ends the call as cancelled."""
    current = call.agent_leg_status or "created"
    applied = can_transition(current, status)
    if applied:
        call.agent_leg_status = status
    _event(
        db,
        call,
        "call.agent_leg",
        None,
        provider_status,
        ts,
        {"source": source, "agent_leg_status": status},
        applied=applied,
    )
    if (
        applied
        and is_terminal(status)
        and call.customer_leg_call_id is None
        and not is_terminal(call.normalized_status)
    ):
        _apply(db, call, "cancelled", "agent_leg_ended", ts, source=source)
        call.safe_error_message = (
            "Your phone did not answer, so the customer was not called."
            if call.channel == "phone_bridge" and status != "completed"
            else "The call ended before the customer was dialled."
        )
    return applied


def _event(
    db: Session,
    call: TelephonyCall,
    event_type: str,
    normalized: str | None,
    provider_status: str | None,
    ts: datetime | None,
    details: dict[str, Any],
    applied: bool = True,
) -> None:
    db.add(
        TelephonyCallEvent(
            tenant_id=call.tenant_id,
            call_id=call.id,
            provider_id=call.provider_id,
            event_type=event_type,
            normalized_status=normalized,
            provider_status=provider_status,
            event_timestamp=ts,
            applied=applied,
            details=details,
        )
    )


def _apply(
    db: Session,
    call: TelephonyCall,
    status: str,
    provider_status: str | None,
    ts: datetime | None,
    *,
    duration: int | None = None,
    error_code: str | None = None,
    source: str = "webhook",
) -> bool:
    """Apply a provider status if the lifecycle allows it. Returns whether it was applied."""
    applied = can_transition(call.normalized_status, status)
    if applied:
        call.normalized_status = status
        call.provider_status = provider_status
        stamp = ts or now()
        if status == "ringing" and not call.ring_started_at:
            call.ring_started_at = stamp
        if status in ("answered", "in_progress") and not call.answered_at:
            call.answered_at = stamp
        if is_terminal(status):
            call.ended_at = call.ended_at or stamp
            if duration is not None:
                call.duration_seconds = duration
            elif call.answered_at and status == "completed":
                call.duration_seconds = max(
                    0, int((call.ended_at - call.answered_at).total_seconds())
                )
            if status != "completed" and error_code:
                call.provider_error_code = error_code
            _lead_activity(
                db,
                call,
                "call.ended",
                None,
                status=status,
                duration_seconds=call.duration_seconds,
            )
            from app.services.workflows.events import call_ended  # local: avoids import cycle

            call_ended(db, call, status)
        if call.normalized_status != "unknown":
            call.safe_error_message = (
                None
                if not is_terminal(status) or status == "completed"
                else call.safe_error_message
            )
    _event(
        db,
        call,
        EVENT_FOR_STATUS.get(status, "call.event"),
        status,
        provider_status,
        ts,
        {"source": source, "duration": duration} if duration is not None else {"source": source},
        applied=applied,
    )
    return applied


def list_calls(
    ctx: TenantContext,
    *,
    status: str | None,
    provider_id: uuid.UUID | None,
    lead_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> tuple[list[TelephonyCall], int]:
    stmt = select(TelephonyCall).where(TelephonyCall.tenant_id == ctx.tenant_id)
    if status == "active":
        stmt = stmt.where(
            TelephonyCall.normalized_status.in_(
                ["created", "queued", "initiating", "ringing", "answered", "in_progress"]
            )
        )
    elif status:
        stmt = stmt.where(TelephonyCall.normalized_status == status)
    if provider_id:
        stmt = stmt.where(TelephonyCall.provider_id == provider_id)
    if lead_id:
        stmt = stmt.where(TelephonyCall.contact_id == lead_id)
    total = int(ctx.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        ctx.db.scalars(
            stmt.order_by(TelephonyCall.created_at.desc(), TelephonyCall.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return rows, total


def get_call(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    c = ctx.db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.id == call_id, TelephonyCall.tenant_id == ctx.tenant_id
        )
    )
    if c is None:
        raise NotFoundError("Call not found.", code="call_not_found")
    return c


def call_events(ctx: TenantContext, call_id: uuid.UUID) -> list[TelephonyCallEvent]:
    get_call(ctx, call_id)
    return list(
        ctx.db.scalars(
            select(TelephonyCallEvent)
            .where(
                TelephonyCallEvent.tenant_id == ctx.tenant_id, TelephonyCallEvent.call_id == call_id
            )
            .order_by(TelephonyCallEvent.received_at, TelephonyCallEvent.id)
        )
    )


def hangup(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    call = get_call(ctx, call_id)
    if (
        call.channel == "softphone"
        and not call.provider_call_id
        and not is_terminal(call.normalized_status)
    ):
        # Authorised but the browser never connected: nothing exists at the provider.
        _apply(ctx.db, call, "cancelled", "not_connected", None, source="hangup")
        _audit(ctx, "telephony.call.hangup", None, call_id=str(call.id))
        ctx.db.commit()
        return call
    if is_terminal(call.normalized_status) or not call.provider_call_id:
        raise AppError("This call is not in progress.", code="call_not_active")
    p = ctx.db.get(TelephonyProvider, call.provider_id)
    if p is None or not p.capabilities.get("hangup"):
        raise AppError("This provider does not support hanging up calls.", code="unsupported")
    adapter = adapter_for(ctx.db, p)
    try:
        if call.channel in DIRECT_CHANNELS:
            info = adapter.hangup_call(call.provider_call_id, call.normalized_status)
            _apply(
                ctx.db, call, info.normalized_status, info.provider_status, None, source="hangup"
            )
        else:
            # Ending the agent leg ends the bridge; the customer leg reports its own end.
            info = adapter.hangup_call(call.provider_call_id, call.agent_leg_status or "queued")
            _apply_agent_leg(
                ctx.db, call, info.normalized_status, info.provider_status, None, source="hangup"
            )
    except ProviderError as exc:
        raise AppError(exc.message, code=f"provider_{exc.code}") from None
    finally:
        _close(adapter)
    _audit(ctx, "telephony.call.hangup", None, call_id=str(call.id))
    ctx.db.commit()
    return call


def reconcile(ctx: TenantContext, call_id: uuid.UUID) -> TelephonyCall:
    """Ask the provider for the truth (missing webhooks or ambiguous initiation)."""
    call = get_call(ctx, call_id)
    p = ctx.db.get(TelephonyProvider, call.provider_id)
    if p is None or p.deleted_at is not None:
        raise AppError("The provider for this call was removed.", code="provider_not_found")
    if call.channel not in DIRECT_CHANNELS:
        return _reconcile_legs(ctx, p, call)
    adapter = adapter_for(ctx.db, p)
    result = "unchanged"
    try:
        info: CallInfo | None = None
        if call.provider_call_id:
            info = adapter.get_call_status(call.provider_call_id)
        else:
            after = (call.start_requested_at or call.created_at) - timedelta(seconds=60)
            matches = adapter.find_calls(
                to_e164=call.destination, from_e164=call.from_e164 or "", after=after
            )
            if len(matches) == 1:
                info = matches[0]
                call.provider_call_id = info.provider_call_id
                result = "linked"
            elif (
                not matches
                and now() - (call.start_requested_at or call.created_at) > AMBIGUOUS_GRACE
            ):
                info = None
                if can_transition(call.normalized_status, "failed"):
                    _apply(
                        ctx.db, call, "failed", "not_found_at_provider", None, source="reconcile"
                    )
                    call.safe_error_message = (
                        "The provider has no record of this call; it was not placed."
                    )
                    result = "not_placed"
            elif len(matches) > 1:
                result = "ambiguous_multiple"
        if info is not None:
            applied = _apply(
                ctx.db,
                call,
                info.normalized_status,
                info.provider_status,
                info.ended_at,
                duration=info.duration_s,
                source="reconcile",
            )
            result = result if result == "linked" else ("updated" if applied else "unchanged")
    except ProviderError as exc:
        raise AppError(exc.message, code=f"provider_{exc.code}") from None
    finally:
        _close(adapter)
    _audit(ctx, "telephony.call.reconciled", None, call_id=str(call.id), result=result)
    ctx.db.commit()
    return call


def _reconcile_legs(ctx: TenantContext, p: TelephonyProvider, call: TelephonyCall) -> TelephonyCall:
    """Bridge/softphone: ask the provider for the agent leg and its customer (child) leg."""
    result = "unchanged"
    if not call.provider_call_id:
        if (
            not is_terminal(call.normalized_status)
            and now() - (call.start_requested_at or call.created_at) > AMBIGUOUS_GRACE
        ):
            _apply(ctx.db, call, "cancelled", "not_connected", None, source="reconcile")
            call.safe_error_message = "The call was never connected to the provider."
            result = "not_placed"
        _audit(ctx, "telephony.call.reconciled", None, call_id=str(call.id), result=result)
        ctx.db.commit()
        return call
    adapter = adapter_for(ctx.db, p)
    try:
        parent = adapter.get_call_status(call.provider_call_id)
        children = adapter.list_child_calls(call.provider_call_id)
        child = next(
            (c for c in children if c.provider_call_id == call.customer_leg_call_id),
            children[0] if len(children) == 1 else None,
        )
        changed = False
        if child is not None:
            call.customer_leg_call_id = child.provider_call_id
            changed = _apply(
                ctx.db,
                call,
                child.normalized_status,
                child.provider_status,
                child.ended_at,
                duration=child.duration_s,
                source="reconcile",
            )
        changed = (
            _apply_agent_leg(
                ctx.db,
                call,
                parent.normalized_status,
                parent.provider_status,
                parent.ended_at,
                source="reconcile",
            )
            or changed
        )
        result = "ambiguous_multiple" if len(children) > 1 and child is None else result
        result = "updated" if changed else result
    except ProviderError as exc:
        raise AppError(exc.message, code=f"provider_{exc.code}") from None
    finally:
        _close(adapter)
    _audit(ctx, "telephony.call.reconciled", None, call_id=str(call.id), result=result)
    ctx.db.commit()
    return call


# ------------------------------------------------------------------ webhooks


@dataclass(frozen=True)
class IngestResult:
    status: str  # stored | duplicate
    event_id: uuid.UUID | None
    tenant_id: uuid.UUID


def ingest_webhook(
    db: Session,
    *,
    provider_key: str,
    provider_id: uuid.UUID,
    params: dict[str, str],
    headers: dict[str, str],
) -> IngestResult:
    """Verify, deduplicate and persist. Heavy processing happens afterwards."""
    tenant_id = db.scalar(text("SELECT kvl_telephony_provider_tenant(:p)"), {"p": provider_id})
    if tenant_id is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    set_rls_context(db, tenant_id=str(tenant_id))
    p = db.get(TelephonyProvider, provider_id)
    if p is None or p.provider_key != provider_key or p.secret_reference is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    adapter = adapter_for(db, p)
    try:
        if not adapter.verify_webhook(
            registry.webhook_url(provider_key, provider_id), params, headers
        ):
            logger.warning("webhook_signature_invalid", extra={"provider_id": str(provider_id)})
            raise ForbiddenError("Invalid webhook signature.", code="invalid_signature")
        event = registry.parse_webhook(provider_key, params)
    finally:
        _close(adapter)
    row = TelephonyWebhookEvent(
        tenant_id=tenant_id,
        provider_id=p.id,
        provider_event_id=event.provider_event_id,
        event_type=event.event_type,
        provider_timestamp=event.provider_timestamp,
        payload_redacted=event.redacted,
    )
    db.add(row)
    p.last_event_at = now()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return IngestResult("duplicate", None, tenant_id)
    return IngestResult("stored", row.id, tenant_id)


def process_webhook_event(db: Session, tenant_id: uuid.UUID, event_id: uuid.UUID) -> str:
    """Normalise + apply one stored event. Safe to run repeatedly (replay)."""
    set_rls_context(db, tenant_id=str(tenant_id))
    row = db.get(TelephonyWebhookEvent, event_id)
    if row is None or row.tenant_id != tenant_id:
        return "missing"
    row.attempt_count += 1
    try:
        p = db.get(TelephonyProvider, row.provider_id)
        if p is None:
            raise LookupError("provider missing")
        payload = {k: str(v) for k, v in row.payload_redacted.items()}
        event: WebhookEvent = registry.parse_webhook(p.provider_key, payload)
        call = db.scalar(
            select(TelephonyCall).where(
                TelephonyCall.tenant_id == tenant_id,
                TelephonyCall.provider_id == row.provider_id,
                TelephonyCall.provider_call_id == event.provider_call_id,
            )
        )
        customer_leg = False
        if call is None and event.parent_call_id:
            # Customer leg of a bridge/softphone call: matched through its parent (agent leg).
            call = db.scalar(
                select(TelephonyCall).where(
                    TelephonyCall.tenant_id == tenant_id,
                    TelephonyCall.provider_id == row.provider_id,
                    TelephonyCall.provider_call_id == event.parent_call_id,
                    TelephonyCall.channel.in_(("phone_bridge", "softphone")),
                )
            )
            customer_leg = call is not None
        if call is None or event.normalized_status is None:
            row.processing_status, row.last_error_safe = (
                "ignored",
                "No matching call for this event.",
            )
        elif call.channel not in DIRECT_CHANNELS and not customer_leg:
            applied = _apply_agent_leg(
                db, call, event.normalized_status, event.provider_status, event.provider_timestamp
            )
            row.processing_status = "processed"
            row.last_error_safe = (
                None if applied else "Out-of-order or duplicate status; recorded, not applied."
            )
        elif customer_leg and call.customer_leg_call_id not in (None, event.provider_call_id):
            row.processing_status, row.last_error_safe = (
                "ignored",
                "A second customer leg for this call was ignored.",
            )
        else:
            if customer_leg:
                call.customer_leg_call_id = event.provider_call_id
            applied = _apply(
                db,
                call,
                event.normalized_status,
                event.provider_status,
                event.provider_timestamp,
                duration=event.duration_s,
                error_code=event.error_code,
            )
            if event.sequence is not None:
                call.last_event_sequence = max(call.last_event_sequence or 0, event.sequence)
            row.processing_status = "processed"
            row.last_error_safe = (
                None if applied else "Out-of-order or duplicate status; recorded, not applied."
            )
        db.commit()
        return row.processing_status
    except Exception as exc:
        db.rollback()
        set_rls_context(db, tenant_id=str(tenant_id))
        failed = db.get(TelephonyWebhookEvent, event_id)
        if failed is not None:
            failed.processing_status, failed.last_error_safe = (
                "failed",
                f"Processing error ({type(exc).__name__}).",
            )
            failed.attempt_count += 1
            db.commit()
        logger.error(
            "webhook_processing_failed",
            extra={"event_id": str(event_id), "error_type": type(exc).__name__},
        )
        return "failed"


MAX_PROCESS_ATTEMPTS: Final = 3
RETRY_BACKOFF_S: Final = (0.5, 2.0)
DEAD_LETTER_MESSAGE: Final = "Retries exhausted; held for review. Replay it from the provider page."


def _dead_letter(db: Session, tenant_id: uuid.UUID, event_id: uuid.UUID) -> None:
    set_rls_context(db, tenant_id=str(tenant_id))
    row = db.get(TelephonyWebhookEvent, event_id)
    if row is not None and row.processing_status == "failed":
        base = row.last_error_safe or "Processing error."
        row.last_error_safe = f"{base} {DEAD_LETTER_MESSAGE}"[:300]
        db.commit()
    logger.error("webhook_dead_lettered", extra={"event_id": str(event_id)})


def process_with_retry(
    db: Session,
    tenant_id: uuid.UUID,
    event_id: uuid.UUID,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Bounded retries (spec §18): never more than MAX_PROCESS_ATTEMPTS; then dead-letter.

    Processing only updates internal state — it never contacts the provider — so a
    retry can never place or duplicate a call.
    """
    result = "failed"
    for attempt in range(MAX_PROCESS_ATTEMPTS):
        result = process_webhook_event(db, tenant_id, event_id)
        if result != "failed":
            return result
        if attempt < MAX_PROCESS_ATTEMPTS - 1:
            sleep(RETRY_BACKOFF_S[min(attempt, len(RETRY_BACKOFF_S) - 1)])
    _dead_letter(db, tenant_id, event_id)
    return result


def process_in_background(session_factory: Any, tenant_id: uuid.UUID, event_id: uuid.UUID) -> None:
    db: Session = session_factory()
    try:
        process_with_retry(db, tenant_id, event_id)
    finally:
        db.close()


def process_pending(
    db: Session, *, stale_after: timedelta = timedelta(minutes=2)
) -> dict[str, int]:
    """Recovery sweep (operator CLI / cron): events stuck in `received` (the worker died
    before processing) or `failed` with attempts left. Dead-lettered events are skipped —
    they need an authorised replay."""
    counts: dict[str, int] = {}
    cutoff = now() - stale_after
    for tenant_id in operator.tenant_ids(db):
        set_rls_context(db, tenant_id=str(tenant_id))
        ids = list(
            db.scalars(
                select(TelephonyWebhookEvent.id).where(
                    TelephonyWebhookEvent.tenant_id == tenant_id,
                    TelephonyWebhookEvent.received_at < cutoff,
                    (TelephonyWebhookEvent.processing_status == "received")
                    | (
                        (TelephonyWebhookEvent.processing_status == "failed")
                        & (TelephonyWebhookEvent.attempt_count < MAX_PROCESS_ATTEMPTS)
                    ),
                )
            )
        )
        db.rollback()
        for event_id in ids:
            result = process_webhook_event(db, tenant_id, event_id)
            counts[result] = counts.get(result, 0) + 1
    return counts


def purge_webhook_events(db: Session, *, older_than_days: int) -> int:
    """Retention control (spec §4.2): drop stored (already redacted) webhook envelopes
    older than the window. Unprocessed (`received`) events are kept for recovery.
    Call records and their normalised timeline are not affected."""
    if older_than_days < 1:
        raise ValueError("older_than_days must be at least 1")
    cutoff = now() - timedelta(days=older_than_days)
    total = 0
    for tenant_id in operator.tenant_ids(db):
        set_rls_context(db, tenant_id=str(tenant_id))
        result = db.execute(
            delete(TelephonyWebhookEvent).where(
                TelephonyWebhookEvent.tenant_id == tenant_id,
                TelephonyWebhookEvent.received_at < cutoff,
                TelephonyWebhookEvent.processing_status != "received",
            )
        )
        total += int(getattr(result, "rowcount", 0) or 0)
        db.commit()
    return total


def replay(ctx: TenantContext, event_id: uuid.UUID) -> str:
    row = ctx.db.scalar(
        select(TelephonyWebhookEvent).where(
            TelephonyWebhookEvent.id == event_id, TelephonyWebhookEvent.tenant_id == ctx.tenant_id
        )
    )
    if row is None:
        raise NotFoundError("Event not found.", code="event_not_found")
    if row.processing_status == "processed":
        raise AppError("This event was already processed.", code="already_processed")
    _audit(ctx, "telephony.webhook.replayed", None, event_id=str(row.id))
    ctx.db.commit()
    return process_webhook_event(ctx.db, ctx.tenant_id, row.id)


def provider_events(
    ctx: TenantContext, provider_id: uuid.UUID, limit: int = 50
) -> list[TelephonyWebhookEvent]:
    get_provider(ctx, provider_id)
    return list(
        ctx.db.scalars(
            select(TelephonyWebhookEvent)
            .where(
                TelephonyWebhookEvent.tenant_id == ctx.tenant_id,
                TelephonyWebhookEvent.provider_id == provider_id,
            )
            .order_by(TelephonyWebhookEvent.received_at.desc())
            .limit(limit)
        )
    )


def provider_audit(
    ctx: TenantContext, provider_id: uuid.UUID, limit: int = 50
) -> list[tuple[TenantAuditEvent, str | None]]:
    """Audit history for one provider (spec §7.10). Details are already allow-listed and
    redacted at write time; credential values are never audited."""
    get_provider(ctx, provider_id)
    rows = ctx.db.execute(
        select(TenantAuditEvent, User.full_name)
        .outerjoin(User, User.id == TenantAuditEvent.actor_user_id)
        .where(
            TenantAuditEvent.tenant_id == ctx.tenant_id,
            TenantAuditEvent.resource_type == "telephony_provider",
            TenantAuditEvent.resource_id == provider_id,
        )
        .order_by(TenantAuditEvent.created_at.desc(), TenantAuditEvent.id.desc())
        .limit(limit)
    ).all()
    return [(r[0], r[1]) for r in rows]


# ------------------------------------------------------------------ diagnostics


def diagnostics(ctx: TenantContext, provider_id: uuid.UUID) -> dict[str, Any]:
    p = get_provider(ctx, provider_id)
    since = now() - timedelta(hours=24)
    wh = dict(
        ctx.db.execute(
            select(TelephonyWebhookEvent.processing_status, func.count())
            .where(
                TelephonyWebhookEvent.tenant_id == ctx.tenant_id,
                TelephonyWebhookEvent.provider_id == p.id,
                TelephonyWebhookEvent.received_at >= since,
            )
            .group_by(TelephonyWebhookEvent.processing_status)
        ).all()
    )
    latency = ctx.db.scalar(
        select(
            func.avg(
                func.extract(
                    "epoch",
                    TelephonyWebhookEvent.received_at - TelephonyWebhookEvent.provider_timestamp,
                )
            )
        ).where(
            TelephonyWebhookEvent.tenant_id == ctx.tenant_id,
            TelephonyWebhookEvent.provider_id == p.id,
            TelephonyWebhookEvent.received_at >= since,
            TelephonyWebhookEvent.provider_timestamp.is_not(None),
        )
    )
    calls = dict(
        ctx.db.execute(
            select(TelephonyCall.normalized_status, func.count())
            .where(
                TelephonyCall.tenant_id == ctx.tenant_id,
                TelephonyCall.provider_id == p.id,
                TelephonyCall.created_at >= since,
            )
            .group_by(TelephonyCall.normalized_status)
        ).all()
    )
    url = registry.webhook_url(p.provider_key, p.id)
    checks = [
        {
            "key": "credentials",
            "label": "Credentials stored (encrypted)",
            "ok": p.secret_reference is not None,
            "detail": p.secret_hint or "Missing",
        },
        {
            "key": "connection",
            "label": "Last connection test",
            "ok": p.last_test_result == "passed",
            "detail": p.last_test_message or "Never tested",
        },
        {
            "key": "webhook_url",
            "label": "Webhook URL is public HTTPS",
            "ok": url.startswith("https://"),
            "detail": (
                "Providers cannot reach http://localhost — "
                "set PUBLIC_API_BASE_URL to a public HTTPS URL."
            )
            if not url.startswith("https://")
            else "Configured",
        },
        {
            "key": "webhooks",
            "label": "Webhook processing (24 h)",
            "ok": not wh.get("failed"),
            "detail": ", ".join(f"{wh.get(k, 0)} {k}" for k in ("processed", "ignored", "failed")),
        },
        {
            "key": "circuit",
            "label": "Provider API health (circuit breaker)",
            "ok": circuit.state(p.id) == "closed",
            "detail": circuit.state(p.id),
        },
    ]
    return {
        "provider_id": p.id,
        "status": p.status,
        "enabled": p.enabled,
        "webhook_url": url,
        "last_event_at": p.last_event_at,
        "checks": checks,
        "webhook_counts": {k: int(v) for k, v in wh.items()},
        "avg_event_latency_s": round(float(latency), 2) if latency is not None else None,
        "calls_24h": {k: int(v) for k, v in calls.items()},
        "connected_rate_24h": (
            round(
                sum(v for k, v in calls.items() if k in SUCCESSFUL_CONNECT) / sum(calls.values()), 3
            )
            if calls
            else None
        ),
    }


# ------------------------------------------------------------------ softphone (Phase 7)

SOFTPHONE_TOKEN_TTL_S: Final = 3600
SOFTPHONE_CONNECT_WINDOW: Final = timedelta(minutes=10)


def softphone_identity(user_id: uuid.UUID) -> str:
    return f"kvl_{user_id.hex}"


def enable_softphone(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    """Create the provider-side API key + TwiML App the browser softphone needs. The key
    secret is encrypted like other credentials and never returned."""
    p = get_provider(ctx, provider_id)
    if p.last_test_result != "passed" or not p.capabilities.get("softphone"):
        raise AppError(
            "Run a successful connection test first (it confirms softphone support).",
            code="test_required",
        )
    if p.config_public.get("softphone"):
        return p
    adapter = adapter_for(ctx.db, p)
    try:
        creds = adapter.provision_softphone(
            name=f"KVL softphone {str(p.id)[:8]}",
            voice_url=registry.voice_url(p.provider_key, p.id),
            status_callback_url=registry.webhook_url(p.provider_key, p.id),
        )
    except ProviderError as exc:
        raise AppError(exc.message, code=f"provider_{exc.code}") from None
    finally:
        _close(adapter)
    p.softphone_secret_reference = vault.store_secret(
        ctx.db, ctx.tenant_id, {"api_key_secret": creds.api_key_secret}
    )
    p.config_public = {
        **p.config_public,
        "softphone": {
            "api_key_sid": creds.api_key_sid,
            "app_sid": creds.app_sid,
            "enabled_at": now().isoformat(),
        },
    }
    p.updated_by = ctx.user_id
    _audit(ctx, "telephony.provider.softphone_enabled", p)
    ctx.db.commit()
    return p


def _remove_softphone_remote(db: Session, p: TelephonyProvider) -> None:
    """Best effort: a provider outage must not block local removal of the credentials."""
    sp = p.config_public.get("softphone") or {}
    if not sp or p.secret_reference is None:
        return
    try:
        adapter = adapter_for(db, p)
    except AppError:
        return
    try:
        adapter.remove_softphone(api_key_sid=str(sp["api_key_sid"]), app_sid=str(sp["app_sid"]))
    except ProviderError as exc:
        logger.warning("softphone_remote_cleanup_failed", extra={"error": exc.code})
    finally:
        _close(adapter)


def disable_softphone(ctx: TenantContext, provider_id: uuid.UUID) -> TelephonyProvider:
    p = get_provider(ctx, provider_id)
    if not p.config_public.get("softphone"):
        return p
    _remove_softphone_remote(ctx.db, p)
    vault.delete_secret(ctx.db, ctx.tenant_id, p.softphone_secret_reference)
    p.softphone_secret_reference = None
    p.config_public = {k: v for k, v in p.config_public.items() if k != "softphone"}
    p.updated_by = ctx.user_id
    _audit(ctx, "telephony.provider.softphone_disabled", p)
    ctx.db.commit()
    return p


def softphone_token(
    ctx: TenantContext, provider_id: uuid.UUID, *, incoming: bool = False
) -> dict[str, Any]:
    """Short-lived voice token for the signed-in user (outgoing; `incoming` for agents)."""
    from app.services.telephony.adapters.twilio import access_token

    p = get_provider(ctx, provider_id)
    sp = p.config_public.get("softphone")
    if not p.enabled or p.status not in ("connected", "degraded") or not sp:
        raise AppError(
            "The browser softphone is not available for this provider.",
            code="softphone_not_configured",
        )
    secret = vault.load_secret(ctx.db, ctx.tenant_id, p.softphone_secret_reference)
    identity = softphone_identity(ctx.user_id)
    issued = int(time.time())
    token = access_token(
        account_sid=str(p.config_public.get("account_sid")),
        api_key_sid=str(sp["api_key_sid"]),
        api_key_secret=str(secret["api_key_secret"]),
        app_sid=str(sp["app_sid"]),
        identity=identity,
        ttl_s=SOFTPHONE_TOKEN_TTL_S,
        now=issued,
        incoming=incoming,
    )
    return {
        "token": token,
        "identity": identity,
        "provider_id": p.id,
        "expires_at": datetime.fromtimestamp(issued + SOFTPHONE_TOKEN_TTL_S, UTC),
    }


def voice_webhook(
    db: Session,
    *,
    provider_key: str,
    provider_id: uuid.UUID,
    params: dict[str, str],
    headers: dict[str, str],
) -> str:
    """Twilio asks what to do with a browser call. Only a call the API authorised for this
    user (all policy checks done in initiate_call) is connected; anything else is refused."""
    from app.services.telephony.adapters.twilio import dial_twiml, reject_twiml

    tenant_id = db.scalar(text("SELECT kvl_telephony_provider_tenant(:p)"), {"p": provider_id})
    if tenant_id is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    set_rls_context(db, tenant_id=str(tenant_id))
    p = db.get(TelephonyProvider, provider_id)
    if p is None or p.provider_key != provider_key or p.secret_reference is None:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    adapter = adapter_for(db, p)
    try:
        url = registry.voice_url(provider_key, provider_id)
        if not adapter.verify_webhook(url, params, headers):
            logger.warning("voice_signature_invalid", extra={"provider_id": str(provider_id)})
            raise ForbiddenError("Invalid webhook signature.", code="invalid_signature")
    finally:
        _close(adapter)

    refuse = reject_twiml("This call could not be authorised. Goodbye.")
    try:
        call_id = uuid.UUID(params.get("call_id", ""))
    except ValueError:
        return refuse
    call = db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.id == call_id,
            TelephonyCall.tenant_id == tenant_id,
            TelephonyCall.provider_id == p.id,
            TelephonyCall.channel == "softphone",
        )
    )
    caller = params.get("From", "")
    if (
        call is None
        or call.provider_call_id is not None
        or call.normalized_status != "created"
        or call.initiated_by_user_id is None
        or caller != f"client:{softphone_identity(call.initiated_by_user_id)}"
        or now() - (call.start_requested_at or call.created_at) > SOFTPHONE_CONNECT_WINDOW
        or not p.enabled
        or not params.get("CallSid")
    ):
        logger.warning("voice_call_refused", extra={"provider_id": str(provider_id)})
        return refuse
    call.provider_call_id = params["CallSid"]
    _apply_agent_leg(db, call, "in_progress", params.get("CallStatus"), None, source="voice")
    _apply(db, call, "initiating", None, None, source="voice")
    p.last_event_at = now()
    db.commit()
    return dial_twiml(
        caller_id=call.from_e164 or "",
        to_e164=call.destination,
        status_callback_url=registry.webhook_url(provider_key, provider_id),
    )


# ------------------------------------------------------------------ Phase 14: system calls


def _system_audit(
    db: Session, tenant_id: uuid.UUID, event: str, actor: uuid.UUID | None, **details: Any
) -> None:
    record_tenant_event(
        db, tenant_id, event, actor_user_id=actor, resource_type="telephony", details=details
    )


def place_system_call(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    provider: TelephonyProvider,
    number: TelephonyNumber,
    destination: str,
    lead_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    idempotency_key: str,
    source_reference: str,
    twiml_factory: Callable[[TelephonyCall], str],
) -> tuple[TelephonyCall, bool]:
    """Auto-dialer (Phase 14) AI call, placed by the worker on behalf of the user who
    started the run. The caller (execution engine) has already revalidated consent,
    suppression, contact window and limits; this re-checks the provider/number state and
    reuses the Phase 6 lifecycle: the call row is persisted BEFORE the provider is
    contacted, an ambiguous provider result becomes `unknown` (never retried blindly).
    Returns (call, created)."""
    existing = db.scalar(
        select(TelephonyCall).where(
            TelephonyCall.tenant_id == tenant_id, TelephonyCall.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return existing, False
    if not provider.enabled or provider.status not in ("connected", "degraded"):
        raise CallBlockedError("The provider is not active.", code="provider_not_active")
    caps = provider.capabilities
    if not caps.get("outbound_calls") or not caps.get("media_streams"):
        raise CallBlockedError(
            "The provider does not support outbound AI calls.", code="capability_unsupported"
        )
    if not number.enabled or number.status != "active" or not number.capabilities.get("outbound"):
        raise CallBlockedError("The caller number is not usable.", code="caller_not_authorized")
    if destination == number.number_e164:
        raise CallBlockedError("A number cannot call itself.", code="invalid_destination")
    if circuit.is_open(provider.id):
        raise CallBlockedError("The provider is failing right now.", code="provider_unavailable")
    from app.core.errors import PaymentRequiredError
    from app.services.billing import entitlements as billing

    try:
        billing.require_meter(db, tenant_id, "call_minutes")
    except PaymentRequiredError as exc:
        raise CallBlockedError(exc.message, code="plan_limit") from None
    call = TelephonyCall(
        tenant_id=tenant_id,
        provider_id=provider.id,
        caller_resource_id=number.id,
        direction="outbound",
        from_e164=number.number_e164,
        destination=destination,
        contact_id=lead_id,
        initiated_by_user_id=actor_id,
        source_type="system",
        source_reference=source_reference[:64],
        normalized_status="created",
        start_requested_at=now(),
        idempotency_key=idempotency_key,
        channel="ai_voice",
    )
    db.add(call)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        dup = db.scalar(
            select(TelephonyCall).where(
                TelephonyCall.tenant_id == tenant_id,
                TelephonyCall.idempotency_key == idempotency_key,
            )
        )
        if dup is None:
            raise
        return dup, False
    _event(
        db, call, "call.created", "created", None, None, {"source": "system", "channel": "ai_voice"}
    )
    lead = db.get(Lead, lead_id) if lead_id else None
    if lead is not None:
        _lead_activity(db, call, "call.placed", actor_id, channel="ai_voice", source="campaign")
    twiml = twiml_factory(call)  # creates the voice session (committed) + stream token
    adapter = adapter_for(db, provider)
    try:
        info = adapter.initiate_call(
            CallRequest(
                from_e164=number.number_e164 or "",
                to_e164=destination,
                status_callback_url=registry.webhook_url(provider.provider_key, provider.id),
                twiml=twiml,
            )
        )
        circuit.record_success(provider.id)
        call.provider_call_id = info.provider_call_id
        _apply(db, call, info.normalized_status, info.provider_status, None, source="initiate")
        outcome = "accepted"
    except ProviderError as exc:
        if exc.ambiguous:
            circuit.record_failure(provider.id)
            call.normalized_status, call.provider_status = "unknown", "request_ambiguous"
            call.provider_error_code = exc.code
            call.safe_error_message = (
                "The provider did not confirm the request. It will be reconciled, not retried."
            )
            outcome = "ambiguous"
        else:
            call.normalized_status, call.provider_status = "failed", exc.provider_code or exc.code
            call.provider_error_code, call.safe_error_message = exc.code, exc.message
            call.ended_at = now()
            outcome = "failed"
        _event(
            db,
            call,
            EVENT_FOR_STATUS[call.normalized_status],
            call.normalized_status,
            call.provider_status,
            None,
            {"error": exc.code},
        )
    finally:
        _close(adapter)
    _system_audit(
        db,
        tenant_id,
        f"telephony.call.{outcome}",
        actor_id,
        call_id=str(call.id),
        provider_id=str(provider.id),
        channel="ai_voice",
        source=source_reference[:64],
        destination=mask_e164(destination),
    )
    db.commit()
    return call, True


def system_hangup(
    db: Session, call: TelephonyCall, *, actor_id: uuid.UUID | None, reason: str
) -> str:
    """End an AI call from the engine (operator terminate, cancel/emergency policy,
    runtime safety). Returns ok | not_active | unsupported | provider_error."""
    if is_terminal(call.normalized_status):
        return "not_active"
    if not call.provider_call_id:
        if call.normalized_status == "created":
            _apply(db, call, "cancelled", "not_sent", None, source="hangup")
            return "ok"
        return "not_active"
    p = db.get(TelephonyProvider, call.provider_id)
    if p is None or not p.capabilities.get("hangup"):
        return "unsupported"
    adapter = adapter_for(db, p)
    try:
        info = adapter.hangup_call(call.provider_call_id, call.normalized_status)
        _apply(db, call, info.normalized_status, info.provider_status, None, source="hangup")
    except ProviderError as exc:
        logger.warning("system_hangup_failed", extra={"call_id": str(call.id), "code": exc.code})
        return "provider_error"
    finally:
        _close(adapter)
    _system_audit(
        db, call.tenant_id, "telephony.call.hangup", actor_id, call_id=str(call.id), reason=reason
    )
    return "ok"


def system_reconcile(db: Session, call: TelephonyCall) -> str:
    """Ask the provider for the truth about a direct (AI) call: missing callbacks or an
    ambiguous initiation. Returns updated | unchanged | linked | not_placed | error."""
    p = db.get(TelephonyProvider, call.provider_id)
    if p is None or p.deleted_at is not None:
        return "error"
    adapter = adapter_for(db, p)
    result = "unchanged"
    try:
        info: CallInfo | None = None
        if call.provider_call_id:
            info = adapter.get_call_status(call.provider_call_id)
        else:
            after = (call.start_requested_at or call.created_at) - timedelta(seconds=60)
            matches = adapter.find_calls(
                to_e164=call.destination, from_e164=call.from_e164 or "", after=after
            )
            if len(matches) == 1:
                info = matches[0]
                call.provider_call_id = info.provider_call_id
                result = "linked"
            elif (
                not matches
                and now() - (call.start_requested_at or call.created_at) > AMBIGUOUS_GRACE
                and can_transition(call.normalized_status, "failed")
            ):
                _apply(db, call, "failed", "not_found_at_provider", None, source="reconcile")
                call.safe_error_message = (
                    "The provider has no record of this call; it was not placed."
                )
                result = "not_placed"
        if info is not None:
            applied = _apply(
                db, call, info.normalized_status, info.provider_status, info.ended_at,
                duration=info.duration_s, source="reconcile",
            )  # fmt: skip
            result = result if result == "linked" else ("updated" if applied else "unchanged")
    except ProviderError as exc:
        logger.warning("system_reconcile_failed", extra={"call_id": str(call.id), "code": exc.code})
        return "error"
    finally:
        _close(adapter)
    return result
