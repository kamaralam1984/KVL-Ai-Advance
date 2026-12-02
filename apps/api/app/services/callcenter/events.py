# ruff: noqa: E501
"""Realtime event feed (Phase 15.4/16): append-only rows read by cursor polling.

Payloads carry ids and states only (no names, numbers or notes). `audience` is "all",
"supervisors" or a user id; readers only receive what they may see."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models_callcenter import CallCenterEvent

EVENT_VERSION = 1


def publish(
    db: Session, tenant_id: uuid.UUID, event_type: str, audience: str = "all", **payload: Any
) -> None:
    db.add(CallCenterEvent(tenant_id=tenant_id, event_type=event_type, audience=audience,
                           payload={"v": EVENT_VERSION, **payload}))  # fmt: skip


def since(
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    cursor: int,
    *,
    supervisor: bool,
    limit: int = 200,
) -> list[CallCenterEvent]:
    audiences = ["all", str(user_id)] + (["supervisors"] if supervisor else [])
    return list(db.scalars(select(CallCenterEvent).where(
        CallCenterEvent.tenant_id == tenant_id, CallCenterEvent.id > cursor, or_(*(CallCenterEvent.audience == a for a in audiences))
    ).order_by(CallCenterEvent.id).limit(limit)))  # fmt: skip


def latest_id(db: Session, tenant_id: uuid.UUID) -> int:
    from sqlalchemy import func

    return int(
        db.scalar(
            select(func.coalesce(func.max(CallCenterEvent.id), 0)).where(
                CallCenterEvent.tenant_id == tenant_id
            )
        )
        or 0
    )
