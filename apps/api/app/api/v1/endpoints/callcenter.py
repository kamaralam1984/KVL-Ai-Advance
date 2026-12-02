# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""/api/v1/tenants/{tenant_id}/call-center/* — Phase 15 Human Call Center (ADR-1501).

Agent workspace (presence with a heartbeat lease, offers, accept/decline, outbound,
hangup, blind transfer, wrap-up, follow-ups, AI assist), supervisor dashboard (presence
override with a reason, queue pause/resume), configuration (settings, teams, queues,
disposition codes) and a cursor-based event feed for near-real-time updates. The inbound
provider webhook is `/api/v1/webhooks/telephony/{provider_key}/{provider_id}/inbound`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import enforce_trusted_origin
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.models_callcenter import DISPOSITION_CATEGORIES, MEMBER_ROLES, STRATEGIES
from app.services.callcenter import events, routing
from app.services.callcenter import presence as pres
from app.services.callcenter import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}/call-center",
    tags=["call-center"],
    dependencies=[Depends(enforce_trusted_origin)],
)
SessionId = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
Text = Annotated[str, Field(max_length=600)]
Skills = Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], Field(max_length=20)]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ workspace + presence


class HeartbeatIn(_Strict):
    session_id: SessionId


class PresenceIn(_Strict):
    session_id: SessionId
    status: Literal[pres.MANUAL]  # type: ignore[valid-type]
    reason: Annotated[str, Field(max_length=200)] | None = None
    version: int | None = None


@router.get("/workspace")
def workspace(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    return svc.workspace(ctx)


@router.post("/presence/heartbeat")
def heartbeat(body: HeartbeatIn, ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
              limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_heartbeat_user", str(ctx.user_id))
    p = pres.heartbeat(ctx.db, ctx.tenant_id, ctx.user_id, body.session_id)
    ctx.db.commit()
    return svc.presence_dict(p, pres.now())


@router.put("/presence")
def set_presence(body: PresenceIn, ctx: TenantContext = Depends(perm("callcenter.presence.manage", True)),
                 limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    p = pres.set_manual(ctx.db, ctx.tenant_id, ctx.user_id, body.status, reason=body.reason, session_id=body.session_id,
                        expected_version=body.version)  # fmt: skip
    ctx.db.commit()
    return svc.presence_dict(p, pres.now())


@router.get("/events")
def poll_events(cursor: Annotated[int, Query(ge=0)] = 0, ctx: TenantContext = Depends(perm("callcenter.workspace.view")),
                limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_events_user", str(ctx.user_id))
    rows = events.since(
        ctx.db, ctx.tenant_id, ctx.user_id, cursor, supervisor=ctx.can("callcenter.team.view")
    )
    latest = rows[-1].id if rows else max(cursor, 0)
    return {
        "cursor": latest,
        "events": [
            {"id": e.id, "type": e.event_type, "at": e.created_at, "payload": e.payload}
            for e in rows
        ],
    }


@router.post("/offers/{entry_id}/accept")
def accept(entry_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.call.inbound.handle", True)),
           limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    e = routing.accept(ctx, entry_id)
    return {"entry_id": e.id, "call_id": e.call_id, "status": e.status}


@router.post("/offers/{entry_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
def decline(entry_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.call.inbound.handle", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> None:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    routing.decline(ctx, entry_id)


class CallOutIn(_Strict):
    channel: Literal["phone_bridge", "softphone"]
    provider_id: uuid.UUID
    from_number_id: uuid.UUID
    to: Annotated[str, Field(max_length=40)] | None = None
    lead_id: uuid.UUID | None = None
    idempotency_key: Annotated[
        str, Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    ]


@router.post("/softphone/token")
def softphone_token(provider_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.call.inbound.handle", True)),
                    limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    """Voice token that may also RECEIVE calls: the browser rings for queue calls this agent accepted."""
    from app.services.telephony import service as tel

    limiter.hit("dialer_token_user", str(ctx.user_id))
    return tel.softphone_token(ctx, provider_id, incoming=True)


@router.post("/calls", status_code=status.HTTP_201_CREATED)
def call_out(body: CallOutIn, ctx: TenantContext = Depends(perm("callcenter.call.outbound.initiate", True)),
             limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    call = svc.call_out(ctx, limiter, channel=body.channel, provider_id=body.provider_id, from_number_id=body.from_number_id, to=body.to,
                        lead_id=body.lead_id, idempotency_key=body.idempotency_key)  # fmt: skip
    return {"call_id": call.id, "status": call.normalized_status, "channel": call.channel}


@router.post("/calls/{call_id}/hangup")
def hangup(call_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
           limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    call = svc.hangup(ctx, call_id)
    return {"call_id": call.id, "status": call.normalized_status}


class TransferIn(_Strict):
    target_type: Literal["agent", "queue", "number"]
    target_ref: Annotated[str, Field(min_length=1, max_length=80)]


@router.post("/calls/{call_id}/transfer")
def transfer(call_id: uuid.UUID, body: TransferIn, ctx: TenantContext = Depends(perm("callcenter.call.transfer", True)),
             limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    t = svc.transfer(ctx, call_id, target_type=body.target_type, target_ref=body.target_ref)
    return {"id": t.id, "status": t.status, "target_type": t.target_type}


class WrapUpIn(_Strict):
    disposition_code_id: uuid.UUID
    notes: Annotated[str, Field(max_length=svc.NOTES_MAX)] | None = None
    follow_up_at: datetime | None = None
    follow_up_timezone: Annotated[str, Field(max_length=64)] | None = None
    follow_up_note: Annotated[str, Field(max_length=500)] | None = None
    follow_up_assignee: uuid.UUID | None = None


@router.post("/calls/{call_id}/wrap-up")
def wrap_up(call_id: uuid.UUID, body: WrapUpIn, ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    w = svc.wrap_up(ctx, call_id, body.model_dump())
    return {
        "call_id": w.call_id,
        "disposition_code_id": w.disposition_code_id,
        "completed_at": w.completed_at,
    }


class AssistIn(_Strict):
    question: Annotated[str, Field(min_length=2, max_length=300)]


@router.post("/calls/{call_id}/assist")
def assist(call_id: uuid.UUID, body: AssistIn, ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
           limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_assist_user", str(ctx.user_id))
    return svc.assist(ctx, call_id, body.question)


@router.get("/history")
def history(limit: Annotated[int, Query(ge=1, le=100)] = 50, before: datetime | None = None,
            ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:  # fmt: skip
    return {"items": svc.history(ctx, limit=limit, before=before)}


@router.get("/follow-ups")
def follow_ups(
    include_done: bool = False, ctx: TenantContext = Depends(perm("callcenter.workspace.view"))
) -> dict[str, Any]:
    return {"items": svc.my_follow_ups(ctx, include_done=include_done)}


class FollowUpStatusIn(_Strict):
    status: Literal["pending", "done", "cancelled"]


@router.patch("/follow-ups/{follow_up_id}", status_code=status.HTTP_204_NO_CONTENT)
def follow_up_status(
    follow_up_id: uuid.UUID,
    body: FollowUpStatusIn,
    ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
) -> None:
    svc.set_follow_up_status(ctx, follow_up_id, body.status)


# ------------------------------------------------------------------ supervisor


@router.get("/supervisor")
def supervisor(ctx: TenantContext = Depends(perm("callcenter.team.view"))) -> dict[str, Any]:
    return svc.supervisor(ctx)


class OverrideIn(_Strict):
    status: Literal[pres.MANUAL]  # type: ignore[valid-type]
    reason: Annotated[str, Field(min_length=3, max_length=180)]


@router.put("/agents/{user_id}/presence")
def override(user_id: uuid.UUID, body: OverrideIn, ctx: TenantContext = Depends(perm("callcenter.team.manage", True)),
             limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    p = pres.override(
        ctx.db, ctx.tenant_id, user_id, body.status, reason=body.reason, actor=ctx.user_id
    )
    svc._audit(ctx, "callcenter.presence.override", user_id=str(user_id), to=body.status)
    ctx.db.commit()
    return svc.presence_dict(p, pres.now())


class PauseIn(_Strict):
    paused: bool


@router.put("/queues/{queue_id}/paused")
def pause(queue_id: uuid.UUID, body: PauseIn, ctx: TenantContext = Depends(perm("callcenter.queue.manage", True)),
          limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    return svc.queue_dict(svc.pause_queue(ctx, queue_id, body.paused))


# ------------------------------------------------------------------ configuration


class SettingsIn(_Strict):
    version: int
    wrap_up_s: Annotated[int, Field(ge=0, le=900)] | None = None
    auto_available_after_wrap_up: bool | None = None
    offer_timeout_s: Annotated[int, Field(ge=10, le=120)] | None = None
    recording_policy: Literal["off", "all"] | None = None
    recording_disclosure: Annotated[str, Field(max_length=300)] | None = None
    recording_retention_days: Annotated[int, Field(ge=1, le=3650)] | None = None
    monitoring_enabled: bool | None = None


def _settings_out(s: Any) -> dict[str, Any]:
    return {
        k: getattr(s, k)
        for k in (
            "wrap_up_s",
            "auto_available_after_wrap_up",
            "offer_timeout_s",
            "recording_policy",
            "recording_disclosure",
            "recording_retention_days",
            "monitoring_enabled",
            "version",
        )
    }


@router.get("/settings")
def get_settings(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    return _settings_out(svc.get_settings(ctx))


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: TenantContext = Depends(perm("callcenter.settings.manage", True)),
                 limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    return _settings_out(
        svc.update_settings(
            ctx, body.model_dump(exclude={"version"}, exclude_none=True), body.version
        )
    )


class TeamIn(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    description: Annotated[str, Field(max_length=300)] | None = None
    enabled: bool = True


class MemberIn(_Strict):
    user_id: uuid.UUID
    role: Literal[MEMBER_ROLES] = "agent"  # type: ignore[valid-type]
    skills: Skills = []
    enabled: bool = True


@router.get("/teams")
def teams(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    return {"items": svc.list_teams(ctx)}


@router.post("/teams", status_code=status.HTTP_201_CREATED)
def create_team(body: TeamIn, ctx: TenantContext = Depends(perm("callcenter.team.manage", True)),
                limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    t = svc.save_team(ctx, None, body.model_dump())
    return {"id": t.id, "name": t.name}


@router.put("/teams/{team_id}")
def update_team(team_id: uuid.UUID, body: TeamIn, ctx: TenantContext = Depends(perm("callcenter.team.manage", True)),
                limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    t = svc.save_team(ctx, team_id, body.model_dump())
    return {"id": t.id, "name": t.name}


@router.put("/teams/{team_id}/members")
def put_member(team_id: uuid.UUID, body: MemberIn, ctx: TenantContext = Depends(perm("callcenter.team.manage", True)),
               limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    m = svc.save_member(ctx, team_id, body.model_dump())
    return {
        "id": m.id,
        "user_id": m.user_id,
        "role": m.role,
        "skills": m.skills,
        "enabled": m.enabled,
    }


@router.delete("/teams/{team_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_member(
    team_id: uuid.UUID,
    member_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("callcenter.team.manage", True)),
) -> None:
    svc.remove_member(ctx, team_id, member_id)


class HoursIn(_Strict):
    timezone: Annotated[str, Field(max_length=64)]
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]]
    start: Annotated[str, Field(pattern=r"^\d\d:\d\d$")]
    end: Annotated[str, Field(pattern=r"^\d\d:\d\d$")]


class QueueIn(_Strict):
    team_id: uuid.UUID
    name: Annotated[str, Field(min_length=1, max_length=80)]
    strategy: Literal[STRATEGIES]  # type: ignore[valid-type]
    skills: Skills = []
    direct_user_id: uuid.UUID | None = None
    priority: Annotated[int, Field(ge=1, le=10)] = 5
    max_wait_s: Annotated[int, Field(ge=30, le=3600)] = 300
    max_size: Annotated[int, Field(ge=1, le=500)] = 20
    overflow_queue_id: uuid.UUID | None = None
    business_hours: HoursIn | None = None
    greeting: Text
    closed_message: Text
    script: Annotated[str, Field(max_length=4000)] = ""
    number_ids: Annotated[list[uuid.UUID], Field(max_length=20)] = []
    recording: Literal["inherit", "off", "all"] = "inherit"
    enabled: bool = True


@router.get("/queues")
def queues(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    return {"items": svc.list_queues(ctx)}


def _queue_save(ctx: TenantContext, queue_id: uuid.UUID | None, body: QueueIn) -> dict[str, Any]:
    data = body.model_dump()
    data["business_hours"] = data["business_hours"] or {}
    q, problems = svc.save_queue(ctx, queue_id, data)
    return {"queue": svc.queue_dict(q), "number_problems": problems}


@router.post("/queues", status_code=status.HTTP_201_CREATED)
def create_queue(body: QueueIn, ctx: TenantContext = Depends(perm("callcenter.queue.manage", True)),
                 limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    return _queue_save(ctx, None, body)


@router.put("/queues/{queue_id}")
def update_queue(queue_id: uuid.UUID, body: QueueIn, ctx: TenantContext = Depends(perm("callcenter.queue.manage", True)),
                 limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    return _queue_save(ctx, queue_id, body)


class DispositionIn(_Strict):
    code: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    category: Literal[DISPOSITION_CATEGORIES]  # type: ignore[valid-type]
    requires_note: bool = False
    requires_follow_up: bool = False
    terminal_for_campaign: bool = False
    enabled: bool = True
    position: Annotated[int, Field(ge=0, le=999)] = 100


def _code_out(c: Any) -> dict[str, Any]:
    return {k: getattr(c, k) for k in ("id", "code", "label", "category", "requires_note", "requires_follow_up", "terminal_for_campaign",
                                       "enabled", "position")}  # fmt: skip


@router.get("/dispositions")
def dispositions(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    return {"items": [_code_out(c) for c in svc.disposition_codes(ctx)]}


@router.post("/dispositions", status_code=status.HTTP_201_CREATED)
def create_disposition(
    body: DispositionIn, ctx: TenantContext = Depends(perm("callcenter.disposition.manage", True))
) -> dict[str, Any]:
    return _code_out(svc.save_disposition_code(ctx, None, body.model_dump()))


@router.put("/dispositions/{code_id}")
def update_disposition(
    code_id: uuid.UUID,
    body: DispositionIn,
    ctx: TenantContext = Depends(perm("callcenter.disposition.manage", True)),
) -> dict[str, Any]:
    return _code_out(svc.save_disposition_code(ctx, code_id, body.model_dump()))


@router.get("/capabilities")
def capabilities(ctx: TenantContext = Depends(perm("callcenter.workspace.view"))) -> dict[str, Any]:
    from sqlalchemy import select

    from app.db.models_telephony import TelephonyProvider

    p = ctx.db.scalar(select(TelephonyProvider).where(TelephonyProvider.tenant_id == ctx.tenant_id, TelephonyProvider.enabled.is_(True),
                                                      TelephonyProvider.deleted_at.is_(None)).limit(1))  # fmt: skip
    return {"items": svc.capabilities(p, db=ctx.db, tenant_id=ctx.tenant_id)}


# ------------------------------------------------------------------ in-call controls (conference room)


class OnIn(_Strict):
    on: bool


@router.post("/calls/{call_id}/hold")
def hold(call_id: uuid.UUID, body: OnIn, ctx: TenantContext = Depends(perm("callcenter.call.hold", True)),
         limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    return svc.hold(ctx, call_id, body.on)


@router.post("/calls/{call_id}/mute")
def mute(call_id: uuid.UUID, body: OnIn, ctx: TenantContext = Depends(perm("callcenter.workspace.view", True)),
         limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    return svc.mute(ctx, call_id, body.on)


class ConsultIn(_Strict):
    action: Literal["start", "three_way", "complete", "cancel"]
    target_type: Literal["agent", "number"] | None = None
    target_ref: Annotated[str, Field(max_length=80)] | None = None


@router.post("/calls/{call_id}/consult")
def consult(call_id: uuid.UUID, body: ConsultIn, ctx: TenantContext = Depends(perm("callcenter.call.transfer", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_action_user", str(ctx.user_id))
    return svc.consult(ctx, call_id, body.action, body.target_type, body.target_ref)


class MonitorIn(_Strict):
    mode: Literal["listen", "whisper", "barge"] | None


@router.put("/calls/{call_id}/monitor")
def monitor(call_id: uuid.UUID, body: MonitorIn, ctx: TenantContext = Depends(perm("callcenter.team.view", True)),
            limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("callcenter_admin_user", str(ctx.user_id))
    return svc.monitor(ctx, call_id, body.mode)


# ------------------------------------------------------------------ recordings


@router.get("/calls/{call_id}/recordings")
def recordings(
    call_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.call.recording.view"))
) -> dict[str, Any]:
    return {"items": svc.recordings(ctx, call_id)}


@router.post("/recordings/{recording_id}/link")
def recording_link(recording_id: uuid.UUID, download: bool = False, ctx: TenantContext = Depends(perm("callcenter.call.recording.view", True)),
                   limiter: RateLimiter = Depends(get_limiter)) -> dict[str, Any]:  # fmt: skip
    from app.services.callcenter import conference

    limiter.hit("callcenter_action_user", str(ctx.user_id))
    return conference.recording_link(ctx, recording_id, download)


@router.get("/recordings/{recording_id}/audio")
def recording_audio(recording_id: uuid.UUID, exp: int, sig: Annotated[str, Query(max_length=100)], dl: int = 0,
                    ctx: TenantContext = Depends(perm("callcenter.call.recording.view"))) -> Response:  # fmt: skip
    from app.services.callcenter import conference

    audio = conference.recording_audio(ctx, recording_id, exp=exp, dl=bool(dl), sig=sig)
    headers = {"Cache-Control": "no-store"}
    if dl:
        headers["Content-Disposition"] = f'attachment; filename="call-recording-{recording_id}.mp3"'
    return Response(content=audio, media_type="audio/mpeg", headers=headers)


@router.delete("/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recording(
    recording_id: uuid.UUID, ctx: TenantContext = Depends(perm("callcenter.settings.manage", True))
) -> None:
    svc.remove_recording(ctx, recording_id)
