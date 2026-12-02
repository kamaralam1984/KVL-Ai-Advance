"""/api/v1/tenants/{tenant_id}/telephony/* and the public webhook receiver (Phase 6)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError, NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_telephony import TelephonyCall, TelephonyNumber, TelephonyProvider
from app.db.session import _session_factory, get_db
from app.services.telephony import registry
from app.services.telephony import service as svc
from app.services.telephony.adapters.twilio import mask_e164
from app.services.telephony.lifecycle import is_terminal

router = APIRouter(
    prefix="/tenants/{tenant_id}/telephony",
    tags=["telephony"],
    dependencies=[Depends(enforce_trusted_origin)],
)
webhooks = APIRouter(prefix="/webhooks/telephony", tags=["webhooks"])


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ schemas


class ProviderCreate(_Strict):
    provider_key: Literal["twilio"]
    display_name: Annotated[str, Field(min_length=1, max_length=80)]
    environment: Literal["sandbox", "production"]
    config: dict[str, str]


class ProviderPatch(_Strict):
    display_name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    environment: Literal["sandbox", "production"] | None = None


class CredentialsRequest(_Strict):
    config: dict[str, str]


class ProviderOut(BaseModel):
    id: uuid.UUID
    provider_key: str
    provider_name: str
    display_name: str
    environment: str
    status: str
    enabled: bool
    capabilities: dict[str, Any]
    config_public: dict[str, Any]
    credential_hint: str | None
    last_test_at: datetime | None
    last_test_result: str | None
    last_test_message: str | None
    last_event_at: datetime | None
    webhook_url: str
    created_at: datetime
    updated_at: datetime


class FieldSpecOut(BaseModel):
    key: str
    label: str
    secret: bool
    help: str
    pattern: str


class ProviderTypeOut(BaseModel):
    key: str
    name: str
    description: str
    docs_url: str
    fields: list[FieldSpecOut]


class NumberOut(BaseModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    provider_resource_id: str
    number: str | None
    masked: bool
    display_label: str | None
    country: str | None
    capabilities: dict[str, Any]
    purpose: str | None
    enabled: bool
    status: str
    last_verified_at: datetime | None


class NumberPatch(_Strict):
    display_label: Annotated[str, Field(max_length=80)] | None = None
    purpose: Annotated[str, Field(max_length=80)] | None = None
    enabled: bool | None = None


class CallCreate(_Strict):
    provider_id: uuid.UUID
    from_number_id: uuid.UUID
    to: Annotated[str, Field(max_length=32)] | None = None
    lead_id: uuid.UUID | None = None
    idempotency_key: Annotated[
        str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    ]


class CallOut(BaseModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    provider_call_id: str | None
    direction: str
    from_number: str | None
    destination: str
    lead_id: uuid.UUID | None
    source_type: str
    status: str
    provider_status: str | None
    terminal: bool
    start_requested_at: datetime | None
    ring_started_at: datetime | None
    answered_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    channel: str
    agent_leg_status: str | None
    initiated_by_user_id: uuid.UUID | None


class CallEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    status: str | None
    provider_status: str | None
    applied: bool
    event_timestamp: datetime | None
    received_at: datetime


class CallDetail(BaseModel):
    call: CallOut
    events: list[CallEventOut]


class CallList(BaseModel):
    items: list[CallOut]
    total: int
    page: int
    page_size: int


class WebhookEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    provider_event_id: str
    processing_status: str
    attempt_count: int
    last_error: str | None
    received_at: datetime
    provider_timestamp: datetime | None


# ------------------------------------------------------------------ serialisers


def provider_out(p: TelephonyProvider) -> ProviderOut:
    spec = registry.get_spec(p.provider_key)
    return ProviderOut(
        id=p.id,
        provider_key=p.provider_key,
        provider_name=spec.name,
        display_name=p.display_name,
        environment=p.environment,
        status=p.status,
        enabled=p.enabled,
        capabilities=p.capabilities,
        config_public=p.config_public,
        credential_hint=p.secret_hint,
        last_test_at=p.last_test_at,
        last_test_result=p.last_test_result,
        last_test_message=p.last_test_message,
        last_event_at=p.last_event_at,
        webhook_url=registry.webhook_url(p.provider_key, p.id),
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def number_out(ctx: TenantContext, n: TelephonyNumber) -> NumberOut:
    full = ctx.can("telephony.numbers.manage") or ctx.can("telephony.calls.initiate")
    return NumberOut(
        id=n.id,
        provider_id=n.provider_id,
        provider_resource_id=n.provider_resource_id,
        number=n.number_e164 if full else mask_e164(n.number_e164),
        masked=not full,
        display_label=n.display_label,
        country=n.country,
        capabilities=n.capabilities,
        purpose=n.purpose,
        enabled=n.enabled,
        status=n.status,
        last_verified_at=n.last_verified_at,
    )


def call_out(ctx: TenantContext, c: TelephonyCall) -> CallOut:
    full = ctx.can("telephony.calls.initiate")
    return CallOut(
        id=c.id,
        provider_id=c.provider_id,
        provider_call_id=c.provider_call_id,
        direction=c.direction,
        from_number=c.from_e164 if full else mask_e164(c.from_e164),
        destination=(c.destination if full else mask_e164(c.destination)) or "",
        lead_id=c.contact_id,
        source_type=c.source_type,
        status=c.normalized_status,
        provider_status=c.provider_status,
        terminal=is_terminal(c.normalized_status),
        start_requested_at=c.start_requested_at,
        ring_started_at=c.ring_started_at,
        answered_at=c.answered_at,
        ended_at=c.ended_at,
        duration_seconds=c.duration_seconds,
        error_code=c.provider_error_code,
        error_message=c.safe_error_message,
        created_at=c.created_at,
        channel=c.channel,
        agent_leg_status=c.agent_leg_status,
        initiated_by_user_id=c.initiated_by_user_id,
    )


# ------------------------------------------------------------------ providers


@router.get("/provider-types", response_model=list[ProviderTypeOut])
def provider_types(
    ctx: TenantContext = Depends(perm("telephony.providers.view")),
) -> list[ProviderTypeOut]:
    del ctx
    return [
        ProviderTypeOut(
            key=s.key,
            name=s.name,
            description=s.description,
            docs_url=s.docs_url,
            fields=[
                FieldSpecOut(
                    key=f.key, label=f.label, secret=f.secret, help=f.help, pattern=f.pattern
                )
                for f in s.fields
            ],
        )
        for s in registry.PROVIDERS.values()
    ]


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(
    ctx: TenantContext = Depends(perm("telephony.providers.view")),
) -> list[ProviderOut]:
    return [provider_out(p) for p in svc.list_providers(ctx)]


@router.post("/providers", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
def create_provider(
    body: ProviderCreate, ctx: TenantContext = Depends(perm("telephony.providers.manage", True))
) -> ProviderOut:
    return provider_out(
        svc.create_provider(
            ctx,
            provider_key=body.provider_key,
            display_name=body.display_name,
            environment=body.environment,
            config=body.config,
        )
    )


@router.get("/providers/{provider_id}", response_model=ProviderOut)
def get_provider(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.view"))
) -> ProviderOut:
    return provider_out(svc.get_provider(ctx, provider_id))


@router.patch("/providers/{provider_id}", response_model=ProviderOut)
def update_provider(
    provider_id: uuid.UUID,
    body: ProviderPatch,
    ctx: TenantContext = Depends(perm("telephony.providers.manage", True)),
) -> ProviderOut:
    return provider_out(
        svc.update_provider(
            ctx, provider_id, display_name=body.display_name, environment=body.environment
        )
    )


@router.post("/providers/{provider_id}/test", response_model=ProviderOut)
def test_provider(
    provider_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("telephony.providers.test", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> ProviderOut:
    limiter.hit("telephony_test_user", str(ctx.user_id))
    return provider_out(svc.test_provider(ctx, provider_id))


@router.post("/providers/{provider_id}/activate", response_model=ProviderOut)
def activate_provider(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.activate", True))
) -> ProviderOut:
    return provider_out(svc.activate_provider(ctx, provider_id))


@router.post("/providers/{provider_id}/disable", response_model=ProviderOut)
def disable_provider(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.disable", True))
) -> ProviderOut:
    return provider_out(svc.disable_provider(ctx, provider_id))


@router.post("/providers/{provider_id}/rotate-credentials", response_model=ProviderOut)
def rotate(
    provider_id: uuid.UUID,
    body: CredentialsRequest,
    ctx: TenantContext = Depends(perm("telephony.providers.manage", True)),
) -> ProviderOut:
    return provider_out(svc.rotate_credentials(ctx, provider_id, body.config))


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.manage", True))
) -> Response:
    svc.delete_provider(ctx, provider_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/providers/{provider_id}/capabilities", response_model=dict[str, Any])
def capabilities(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.view"))
) -> dict[str, Any]:
    p = svc.get_provider(ctx, provider_id)
    return {"verified": p.last_test_result == "passed", "capabilities": p.capabilities}


@router.get("/providers/{provider_id}/diagnostics", response_model=dict[str, Any])
def diagnostics(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.diagnostics.view"))
) -> dict[str, Any]:
    return svc.diagnostics(ctx, provider_id)


@router.get("/providers/{provider_id}/events", response_model=list[WebhookEventOut])
def provider_events(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.diagnostics.view"))
) -> list[WebhookEventOut]:
    return [
        WebhookEventOut(
            id=e.id,
            event_type=e.event_type,
            provider_event_id=e.provider_event_id,
            processing_status=e.processing_status,
            attempt_count=e.attempt_count,
            last_error=e.last_error_safe,
            received_at=e.received_at,
            provider_timestamp=e.provider_timestamp,
        )
        for e in svc.provider_events(ctx, provider_id)
    ]


class AuditEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    event_type: str
    actor_name: str | None
    details: dict[str, Any]


@router.get("/providers/{provider_id}/audit", response_model=list[AuditEventOut])
def provider_audit(
    provider_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("telephony.diagnostics.view")),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AuditEventOut]:
    return [
        AuditEventOut(
            id=e.id,
            created_at=e.created_at,
            event_type=e.event_type,
            actor_name=name,
            details=e.details,
        )
        for e, name in svc.provider_audit(ctx, provider_id, limit)
    ]


@router.post("/webhook-events/{event_id}/replay", response_model=dict[str, str])
def replay(
    event_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.webhooks.replay", True))
) -> dict[str, str]:
    return {"status": svc.replay(ctx, event_id)}


# ------------------------------------------------------------------ numbers


@router.get("/numbers", response_model=list[NumberOut])
def list_numbers(
    ctx: TenantContext = Depends(perm("telephony.numbers.view")),
    provider_id: uuid.UUID | None = None,
) -> list[NumberOut]:
    return [number_out(ctx, n) for n in svc.list_numbers(ctx, provider_id)]


@router.post("/providers/{provider_id}/numbers/sync", response_model=dict[str, int])
def sync_numbers(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.numbers.manage", True))
) -> dict[str, int]:
    found, added, released = svc.sync_numbers(ctx, provider_id)
    return {"found": found, "added": added, "released": released}


@router.get("/numbers/{number_id}", response_model=NumberOut)
def get_number(
    number_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.numbers.view"))
) -> NumberOut:
    return number_out(ctx, svc.get_number(ctx, number_id))


@router.patch("/numbers/{number_id}", response_model=NumberOut)
def update_number(
    number_id: uuid.UUID,
    body: NumberPatch,
    ctx: TenantContext = Depends(perm("telephony.numbers.manage", True)),
) -> NumberOut:
    return number_out(
        ctx,
        svc.update_number(
            ctx, number_id, label=body.display_label, purpose=body.purpose, enabled=body.enabled
        ),
    )


# ------------------------------------------------------------------ calls


@router.post("/calls", response_model=CallOut, status_code=status.HTTP_201_CREATED)
def create_call(
    body: CallCreate,
    response: Response,
    ctx: TenantContext = Depends(perm("telephony.calls.initiate", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> CallOut:
    call, created = svc.initiate_call(
        ctx,
        limiter,
        provider_id=body.provider_id,
        from_number_id=body.from_number_id,
        to=body.to,
        lead_id=body.lead_id,
        idempotency_key=body.idempotency_key,
    )
    if not created:
        response.status_code = status.HTTP_200_OK  # idempotent replay of the same request
    return call_out(ctx, call)


@router.get("/calls", response_model=CallList)
def list_calls(
    ctx: TenantContext = Depends(perm("telephony.calls.view")),
    status_: Annotated[str | None, Query(alias="status")] = None,
    provider_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CallList:
    from app.db.models_telephony import CALL_STATUSES

    if status_ not in (None, "active", *CALL_STATUSES):
        raise AppError("Invalid status filter.", code="invalid_filter")
    rows, total = svc.list_calls(
        ctx,
        status=status_,
        provider_id=provider_id,
        lead_id=lead_id,
        page=page,
        page_size=page_size,
    )
    return CallList(
        items=[call_out(ctx, c) for c in rows], total=total, page=page, page_size=page_size
    )


@router.get("/calls/{call_id}", response_model=CallDetail)
def get_call(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.calls.view"))
) -> CallDetail:
    call = svc.get_call(ctx, call_id)
    return CallDetail(
        call=call_out(ctx, call),
        events=[
            CallEventOut(
                id=e.id,
                event_type=e.event_type,
                status=e.normalized_status,
                provider_status=e.provider_status,
                applied=e.applied,
                event_timestamp=e.event_timestamp,
                received_at=e.received_at,
            )
            for e in svc.call_events(ctx, call_id)
        ],
    )


@router.post("/calls/{call_id}/hangup", response_model=CallOut)
def hangup(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.calls.hangup", True))
) -> CallOut:
    from app.services.dialer import visible_call

    visible_call(ctx, call_id)  # agents may only end their own calls (Phase 7)
    return call_out(ctx, svc.hangup(ctx, call_id))


@router.post("/calls/{call_id}/reconcile", response_model=CallOut)
def reconcile(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.calls.initiate", True))
) -> CallOut:
    from app.services.dialer import visible_call

    visible_call(ctx, call_id)
    return call_out(ctx, svc.reconcile(ctx, call_id))


# ------------------------------------------------------------------ softphone (Phase 7)


@router.post("/providers/{provider_id}/softphone/enable", response_model=ProviderOut)
def enable_softphone(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.manage", True))
) -> ProviderOut:
    return provider_out(svc.enable_softphone(ctx, provider_id))


@router.post("/providers/{provider_id}/softphone/disable", response_model=ProviderOut)
def disable_softphone(
    provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.providers.manage", True))
) -> ProviderOut:
    return provider_out(svc.disable_softphone(ctx, provider_id))


# ------------------------------------------------------------------ public webhook receiver

MAX_WEBHOOK_BYTES = 64 * 1024


async def _form(request: Request) -> dict[str, str]:
    from urllib.parse import parse_qsl

    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise AppError("Payload too large.", code="payload_too_large")
    if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        raise AppError("Unsupported content type.", code="unsupported_media_type")
    return dict(parse_qsl(body.decode("utf-8", errors="replace"), keep_blank_values=True))


@webhooks.post("/{provider_key}/{provider_id}/voice")
async def voice_webhook(
    provider_key: str,
    provider_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    """Softphone (Phase 7): Twilio asks how to route a browser call. Signed like status
    callbacks; only a call the API already authorised for that user is connected."""
    from fastapi.concurrency import run_in_threadpool

    if provider_key not in registry.PROVIDERS:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    params = await _form(request)
    limiter.hit("telephony_webhook_provider", str(provider_id))
    twiml = await run_in_threadpool(
        svc.voice_webhook,
        db,
        provider_key=provider_key,
        provider_id=provider_id,
        params=params,
        headers={k.lower(): v for k, v in request.headers.items()},
    )
    return Response(content=twiml, media_type="application/xml")


@webhooks.post("/{provider_key}/{provider_id}/inbound")
async def inbound_webhook(
    provider_key: str,
    provider_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    """Phase 15: a caller rang one of our numbers. Signed like status callbacks; the
    caller is queued (hold music) or told the queue is closed/full."""
    from fastapi.concurrency import run_in_threadpool

    from app.services.callcenter import routing

    if provider_key not in registry.PROVIDERS:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    params = await _form(request)
    limiter.hit("telephony_webhook_provider", str(provider_id))
    twiml = await run_in_threadpool(
        routing.inbound,
        db,
        provider_key=provider_key,
        provider_id=provider_id,
        params=params,
        headers={k.lower(): v for k, v in request.headers.items()},
    )
    return Response(content=twiml, media_type="application/xml")


def _cc_hook(kind: str):  # type: ignore[no-untyped-def]
    async def handler(
        provider_key: str,
        provider_id: uuid.UUID,
        request: Request,
        db: Session = Depends(get_db),
        limiter: RateLimiter = Depends(get_limiter),
    ) -> Response:
        from fastapi.concurrency import run_in_threadpool

        from app.services.callcenter import conference

        if provider_key not in registry.PROVIDERS:
            raise NotFoundError("Unknown webhook endpoint.", code="not_found")
        params = await _form(request)
        limiter.hit("telephony_webhook_provider", str(provider_id))
        fn = conference.conference_event if kind == "conference" else conference.recording_event
        await run_in_threadpool(
            fn,
            db,
            provider_key=provider_key,
            provider_id=provider_id,
            params=params,
            headers={k.lower(): v for k, v in request.headers.items()},
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    handler.__name__ = f"callcenter_{kind}_webhook"
    return handler


# Phase 15: conference room and recording callbacks (Twilio-signed like status callbacks).
webhooks.post("/{provider_key}/{provider_id}/conference", status_code=status.HTTP_204_NO_CONTENT)(
    _cc_hook("conference")
)
webhooks.post("/{provider_key}/{provider_id}/recording", status_code=status.HTTP_204_NO_CONTENT)(
    _cc_hook("recording")
)


@webhooks.post("/{provider_key}/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def receive_webhook(
    provider_key: str,
    provider_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
) -> Response:
    """No session/CSRF (providers are not browsers); authenticity = provider signature."""
    from fastapi.concurrency import run_in_threadpool

    if provider_key not in registry.PROVIDERS:
        raise NotFoundError("Unknown webhook endpoint.", code="not_found")
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise AppError("Payload too large.", code="payload_too_large")
    if not request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
        raise AppError("Unsupported content type.", code="unsupported_media_type")
    from urllib.parse import parse_qsl

    params = dict(parse_qsl(body.decode("utf-8", errors="replace"), keep_blank_values=True))
    limiter.hit("telephony_webhook_provider", str(provider_id))
    result = await run_in_threadpool(
        svc.ingest_webhook,
        db,
        provider_key=provider_key,
        provider_id=provider_id,
        params=params,
        headers={k.lower(): v for k, v in request.headers.items()},
    )
    if result.event_id is not None:
        background.add_task(
            svc.process_in_background, _session_factory(), result.tenant_id, result.event_id
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
