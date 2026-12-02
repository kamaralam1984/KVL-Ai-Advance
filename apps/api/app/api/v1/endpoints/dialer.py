"""/api/v1/tenants/{tenant_id}/dialer/* — Phase 7 manual dialer.

Calls are placed through the Phase 6 telephony service (all policy checks there);
these endpoints add the dialer workspace: config, destination validation, contact
lookup, notes, outcomes, follow-ups, favorites and the softphone token.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.api.v1.endpoints.telephony import CallEventOut, CallOut, call_out
from app.core.auth import enforce_trusted_origin
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_dialer import (
    DISPOSITION_CODES,
    CallDisposition,
    CallFollowUp,
    CallNote,
    DialerFavorite,
)
from app.db.models_telephony import (
    CALL_STATUSES,
    TelephonyCall,
    TelephonyNumber,
    TelephonyProvider,
)
from app.services import dialer as svc
from app.services.crm import leads as crm
from app.services.telephony import service as tel

router = APIRouter(
    prefix="/tenants/{tenant_id}/dialer",
    tags=["dialer"],
    dependencies=[Depends(enforce_trusted_origin)],
)


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Channel = Literal["phone_bridge", "softphone"]

# ------------------------------------------------------------------ schemas


class NumberChoice(BaseModel):
    id: uuid.UUID
    number: str | None
    label: str | None
    country: str | None
    usable: bool
    reason: str | None


class ProviderChoice(BaseModel):
    id: uuid.UUID
    display_name: str
    provider_key: str
    environment: str
    status: str
    usable: bool
    reason: str | None
    phone_bridge: bool
    softphone: bool
    hangup: bool
    numbers: list[NumberChoice]


class ChannelState(BaseModel):
    available: bool
    reason: str | None


class SettingsOut(BaseModel):
    bridge_phone: str | None
    preferred_channel: Channel | None
    default_provider_id: uuid.UUID | None
    default_number_id: uuid.UUID | None


class ConfigOut(BaseModel):
    providers: list[ProviderChoice]
    channels: dict[str, ChannelState]
    default_channel: Channel | None
    default_provider_id: uuid.UUID | None
    default_number_id: uuid.UUID | None
    settings: SettingsOut
    default_region: str | None
    timezone: str


class SettingsPatch(_Strict):
    bridge_phone: Annotated[str, Field(max_length=40)] | None = None
    preferred_channel: Channel | None = None
    default_provider_id: uuid.UUID | None = None
    default_number_id: uuid.UUID | None = None


class ValidateRequest(_Strict):
    destination: Annotated[str, Field(max_length=40)]
    region: Annotated[str, Field(pattern=r"^[A-Za-z]{2}$")] | None = None


class LeadSummary(BaseModel):
    id: uuid.UUID
    name: str
    company: str | None
    phone: str | None
    phone_masked: bool
    status: str
    eligibility: str
    do_not_contact: bool
    consent_status: str


class ValidateOut(BaseModel):
    input: str
    valid: bool
    e164: str | None
    international: str | None
    national: str | None
    region: str | None
    number_type: str | None
    reason: str | None
    lead: LeadSummary | None


class TagOut(BaseModel):
    name: str
    color: str


class ContactOut(LeadSummary):
    assigned_to: str | None
    tags: list[TagOut]


class ContactCall(BaseModel):
    id: uuid.UUID
    status: str
    created_at: datetime
    duration_seconds: int | None
    disposition: str | None


class ContactActivity(BaseModel):
    event_type: str
    created_at: datetime


class ContactContextOut(ContactOut):
    priority: str | None
    next_action_at: datetime | None
    next_action_note: str | None
    last_activity_at: datetime | None
    recent_calls: list[ContactCall]
    recent_activity: list[ContactActivity]


class PlaceCall(_Strict):
    channel: Channel
    provider_id: uuid.UUID
    from_number_id: uuid.UUID
    to: Annotated[str, Field(max_length=40)] | None = None
    lead_id: uuid.UUID | None = None
    idempotency_key: Annotated[
        str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    ]


class DialerCallOut(CallOut):
    lead_name: str | None
    owner_name: str | None
    disposition: str | None
    note_count: int


class DialerCallList(BaseModel):
    items: list[DialerCallOut]
    total: int
    page: int
    page_size: int


class NoteOut(BaseModel):
    id: uuid.UUID
    body: str
    author_id: uuid.UUID | None
    author_name: str | None
    created_at: datetime
    edited_at: datetime | None
    can_edit: bool


class DispositionOut(BaseModel):
    code: str
    note: str | None
    user_name: str | None
    updated_at: datetime


class FollowUpOut(BaseModel):
    id: uuid.UUID
    follow_up_at: datetime
    timezone: str
    note: str | None
    status: str
    created_by_name: str | None
    created_at: datetime


class CallDetailOut(BaseModel):
    call: DialerCallOut
    events: list[CallEventOut]
    notes: list[NoteOut]
    disposition: DispositionOut | None
    follow_ups: list[FollowUpOut]
    lead: LeadSummary | None
    provider_name: str | None
    caller_label: str | None
    can_hangup: bool
    disposition_codes: list[str]


class NoteBody(_Strict):
    body: Annotated[str, Field(min_length=1, max_length=svc.NOTE_MAX)]


class DispositionBody(_Strict):
    code: Literal[DISPOSITION_CODES]  # type: ignore[valid-type]
    note: Annotated[str, Field(max_length=500)] | None = None


class FollowUpBody(_Strict):
    follow_up_at: datetime
    timezone: Annotated[str, Field(min_length=1, max_length=64)]
    note: Annotated[str, Field(max_length=500)] | None = None


class FollowUpPatch(_Strict):
    follow_up_at: datetime | None = None
    timezone: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    note: Annotated[str, Field(max_length=500)] | None = None
    status: Literal["pending", "done", "cancelled"] | None = None


class LeadLink(_Strict):
    lead_id: uuid.UUID | None


class FavoriteOut(BaseModel):
    id: uuid.UUID
    display_name: str
    destination: str
    lead_id: uuid.UUID | None
    lead_name: str | None
    sort_order: int


class FavoriteCreate(_Strict):
    display_name: Annotated[str, Field(max_length=80)] = ""
    destination: Annotated[str, Field(max_length=40)] | None = None
    lead_id: uuid.UUID | None = None


class FavoritePatch(_Strict):
    display_name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    sort_order: Annotated[int, Field(ge=0, le=10_000)] | None = None


class SoftphoneTokenOut(BaseModel):
    token: str
    identity: str
    provider_id: uuid.UUID
    expires_at: datetime


# ------------------------------------------------------------------ serialisers


def _call(ctx: TenantContext, c: TelephonyCall, extra: dict[str, Any]) -> DialerCallOut:
    base = call_out(ctx, c).model_dump()
    return DialerCallOut(
        **base,
        lead_name=extra["leads"].get(c.contact_id) if c.contact_id else None,
        owner_name=extra["owners"].get(c.initiated_by_user_id) if c.initiated_by_user_id else None,
        disposition=extra["dispositions"].get(c.id),
        note_count=extra["notes"].get(c.id, 0),
    )


def _note(ctx: TenantContext, n: CallNote, names: dict[uuid.UUID, str]) -> NoteOut:
    return NoteOut(
        id=n.id,
        body=n.body,
        author_id=n.author_user_id,
        author_name=names.get(n.author_user_id) if n.author_user_id else None,
        created_at=n.created_at,
        edited_at=n.edited_at,
        can_edit=svc.can_edit_note(ctx, n),
    )


def _follow_up(f: CallFollowUp, names: dict[uuid.UUID, str]) -> FollowUpOut:
    return FollowUpOut(
        id=f.id,
        follow_up_at=f.follow_up_at,
        timezone=f.timezone,
        note=f.note,
        status=f.status,
        created_by_name=names.get(f.created_by) if f.created_by else None,
        created_at=f.created_at,
    )


def _disposition(d: CallDisposition, names: dict[uuid.UUID, str]) -> DispositionOut:
    return DispositionOut(
        code=d.code,
        note=d.note,
        user_name=names.get(d.user_id) if d.user_id else None,
        updated_at=d.updated_at,
    )


def _detail(ctx: TenantContext, call: TelephonyCall) -> CallDetailOut:
    notes = svc.list_notes(ctx, call)
    disp = svc.get_disposition(ctx, call)
    fus = svc.list_follow_ups(ctx, call)
    names = crm.user_names(
        ctx.db,
        {n.author_user_id for n in notes}
        | {f.created_by for f in fus}
        | ({disp.user_id} if disp else set()),
    )
    lead = None
    if call.contact_id and ctx.can("crm.leads.read"):
        from app.db.models_crm import Lead

        row = ctx.db.get(Lead, call.contact_id)
        if row is not None and row.tenant_id == ctx.tenant_id:
            lead = LeadSummary(**svc.lead_summary(ctx, row))
    provider = ctx.db.get(TelephonyProvider, call.provider_id)
    number = (
        ctx.db.get(TelephonyNumber, call.caller_resource_id) if call.caller_resource_id else None
    )
    return CallDetailOut(
        call=_call(ctx, call, svc.list_annotations(ctx, [call])),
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
            for e in tel.call_events(ctx, call.id)
        ],
        notes=[_note(ctx, n, names) for n in notes],
        disposition=_disposition(disp, names) if disp else None,
        follow_ups=[_follow_up(f, names) for f in fus],
        lead=lead,
        provider_name=provider.display_name if provider else None,
        caller_label=number.display_label if number else None,
        can_hangup=bool(
            ctx.can("telephony.calls.hangup")
            and svc.is_active(call)
            and provider is not None
            and provider.capabilities.get("hangup")
        ),
        disposition_codes=list(DISPOSITION_CODES),
    )


def _favorite(f: DialerFavorite, names: dict[uuid.UUID, str]) -> FavoriteOut:
    return FavoriteOut(
        id=f.id,
        display_name=f.display_name,
        destination=f.destination,
        lead_id=f.lead_id,
        lead_name=names.get(f.lead_id) if f.lead_id else None,
        sort_order=f.sort_order,
    )


# ------------------------------------------------------------------ config & settings


@router.get("/config", response_model=ConfigOut)
def get_config(ctx: TenantContext = Depends(perm("dialer.view"))) -> ConfigOut:
    return ConfigOut.model_validate(svc.config(ctx))


@router.put("/settings", response_model=ConfigOut)
def put_settings(
    body: SettingsPatch, ctx: TenantContext = Depends(perm("dialer.use", True))
) -> ConfigOut:
    svc.update_settings(ctx, body.model_dump(include=body.model_fields_set))
    return ConfigOut.model_validate(svc.config(ctx))


@router.post("/validate-destination", response_model=ValidateOut)
def validate_destination(
    body: ValidateRequest, ctx: TenantContext = Depends(perm("dialer.view", True))
) -> ValidateOut:
    return ValidateOut.model_validate(svc.validate_destination(ctx, body.destination, body.region))


# ------------------------------------------------------------------ contacts


@router.get("/contacts", response_model=list[ContactOut])
def search_contacts(
    ctx: TenantContext = Depends(perm("dialer.search_contacts")),
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> list[ContactOut]:
    ctx.require("crm.leads.read")
    return [ContactOut.model_validate(c) for c in svc.search_contacts(ctx, q, limit)]


@router.get("/contacts/{lead_id}", response_model=ContactContextOut)
def contact_context(
    lead_id: uuid.UUID, ctx: TenantContext = Depends(perm("dialer.search_contacts"))
) -> ContactContextOut:
    ctx.require("crm.leads.read")
    return ContactContextOut.model_validate(svc.contact_context(ctx, lead_id))


# ------------------------------------------------------------------ calls


@router.post("/calls", response_model=CallDetailOut, status_code=status.HTTP_201_CREATED)
def place_call(
    body: PlaceCall,
    response: Response,
    ctx: TenantContext = Depends(perm("dialer.use", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> CallDetailOut:
    call, created = svc.place_call(
        ctx,
        limiter,
        channel=body.channel,
        provider_id=body.provider_id,
        from_number_id=body.from_number_id,
        to=body.to,
        lead_id=body.lead_id,
        idempotency_key=body.idempotency_key,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return _detail(ctx, call)


@router.get("/active-call", response_model=CallDetailOut | None)
def active_call(ctx: TenantContext = Depends(perm("dialer.view"))) -> CallDetailOut | None:
    call = svc.active_call(ctx)
    return _detail(ctx, call) if call else None


@router.get("/calls", response_model=DialerCallList)
def recent_calls(
    ctx: TenantContext = Depends(perm("dialer.view_recent_calls")),
    status_: Annotated[str | None, Query(alias="status")] = None,
    direction: Literal["outbound", "inbound"] | None = None,
    lead_id: uuid.UUID | None = None,
    owner: Annotated[str | None, Query(max_length=40)] = None,
    provider_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> DialerCallList:
    if status_ not in (None, "active", *CALL_STATUSES):
        raise AppError("Invalid status filter.", code="invalid_filter")
    rows, total = svc.recent_calls(
        ctx,
        svc.CallFilters(
            status=status_,
            direction=direction,
            lead_id=lead_id,
            owner=owner,
            provider_id=provider_id,
            q=q,
            date_from=date_from,
            date_to=date_to,
        ),
        page,
        page_size,
    )
    extra = svc.list_annotations(ctx, rows)
    return DialerCallList(
        items=[_call(ctx, c, extra) for c in rows], total=total, page=page, page_size=page_size
    )


@router.get("/calls/{call_id}", response_model=CallDetailOut)
def call_detail(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("dialer.view"))
) -> CallDetailOut:
    return _detail(ctx, svc.visible_call(ctx, call_id))


@router.post("/calls/{call_id}/hangup", response_model=CallDetailOut)
def hangup(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("telephony.calls.hangup", True))
) -> CallDetailOut:
    svc.visible_call(ctx, call_id)
    return _detail(ctx, tel.hangup(ctx, call_id))


@router.post("/calls/{call_id}/reconcile", response_model=CallDetailOut)
def reconcile(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("dialer.use", True))
) -> CallDetailOut:
    svc.visible_call(ctx, call_id)
    return _detail(ctx, tel.reconcile(ctx, call_id))


@router.patch("/calls/{call_id}/lead", response_model=CallDetailOut)
def set_lead(
    call_id: uuid.UUID,
    body: LeadLink,
    ctx: TenantContext = Depends(perm("dialer.set_disposition", True)),
) -> CallDetailOut:
    return _detail(ctx, svc.set_call_lead(ctx, call_id, body.lead_id))


@router.post("/calls/{call_id}/notes", response_model=NoteOut, status_code=201)
def add_note(
    call_id: uuid.UUID,
    body: NoteBody,
    ctx: TenantContext = Depends(perm("dialer.add_call_notes", True)),
) -> NoteOut:
    n = svc.add_note(ctx, call_id, body.body)
    return _note(ctx, n, crm.user_names(ctx.db, {n.author_user_id}))


@router.patch("/calls/{call_id}/notes/{note_id}", response_model=NoteOut)
def update_note(
    call_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteBody,
    ctx: TenantContext = Depends(perm("dialer.add_call_notes", True)),
) -> NoteOut:
    n = svc.update_note(ctx, call_id, note_id, body.body)
    return _note(ctx, n, crm.user_names(ctx.db, {n.author_user_id}))


@router.put("/calls/{call_id}/disposition", response_model=DispositionOut)
def put_disposition(
    call_id: uuid.UUID,
    body: DispositionBody,
    ctx: TenantContext = Depends(perm("dialer.set_disposition", True)),
) -> DispositionOut:
    d = svc.save_disposition(ctx, call_id, body.code, body.note)
    return _disposition(d, crm.user_names(ctx.db, {d.user_id}))


@router.post("/calls/{call_id}/follow-ups", response_model=FollowUpOut, status_code=201)
def create_follow_up(
    call_id: uuid.UUID,
    body: FollowUpBody,
    ctx: TenantContext = Depends(perm("dialer.create_follow_up", True)),
) -> FollowUpOut:
    f = svc.create_follow_up(ctx, call_id, body.follow_up_at, body.timezone, body.note)
    return _follow_up(f, crm.user_names(ctx.db, {f.created_by}))


@router.patch("/calls/{call_id}/follow-ups/{follow_up_id}", response_model=FollowUpOut)
def update_follow_up(
    call_id: uuid.UUID,
    follow_up_id: uuid.UUID,
    body: FollowUpPatch,
    ctx: TenantContext = Depends(perm("dialer.create_follow_up", True)),
) -> FollowUpOut:
    f = svc.update_follow_up(
        ctx, call_id, follow_up_id, body.model_dump(include=body.model_fields_set)
    )
    return _follow_up(f, crm.user_names(ctx.db, {f.created_by}))


# ------------------------------------------------------------------ favorites


@router.get("/favorites", response_model=list[FavoriteOut])
def list_favorites(
    ctx: TenantContext = Depends(perm("dialer.manage_favorites")),
) -> list[FavoriteOut]:
    favs = svc.list_favorites(ctx)
    names = svc.favorite_lead_names(ctx, favs)
    return [_favorite(f, names) for f in favs]


@router.post("/favorites", response_model=FavoriteOut, status_code=201)
def create_favorite(
    body: FavoriteCreate, ctx: TenantContext = Depends(perm("dialer.manage_favorites", True))
) -> FavoriteOut:
    if body.lead_id is None and not body.destination:
        raise AppError("Enter a number or choose a lead.", code="invalid_destination")
    f = svc.create_favorite(ctx, body.display_name, body.destination, body.lead_id)
    return _favorite(f, svc.favorite_lead_names(ctx, [f]))


@router.patch("/favorites/{favorite_id}", response_model=FavoriteOut)
def update_favorite(
    favorite_id: uuid.UUID,
    body: FavoritePatch,
    ctx: TenantContext = Depends(perm("dialer.manage_favorites", True)),
) -> FavoriteOut:
    f = svc.update_favorite(ctx, favorite_id, body.model_dump(include=body.model_fields_set))
    return _favorite(f, svc.favorite_lead_names(ctx, [f]))


@router.delete("/favorites/{favorite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_favorite(
    favorite_id: uuid.UUID, ctx: TenantContext = Depends(perm("dialer.manage_favorites", True))
) -> Response:
    svc.delete_favorite(ctx, favorite_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ softphone


@router.post("/softphone/token", response_model=SoftphoneTokenOut)
def softphone_token(
    provider_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("dialer.use", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> SoftphoneTokenOut:
    ctx.require("telephony.calls.initiate")
    limiter.hit("dialer_token_user", str(ctx.user_id))
    return SoftphoneTokenOut.model_validate(tel.softphone_token(ctx, provider_id))
