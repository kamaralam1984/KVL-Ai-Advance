"""/api/v1/security and /api/v1/authz — permission-gated admin foundations.

There is no team-management UI in Phase 2; these endpoints establish and test
the server-side authorization mechanism that later phases build on.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.v1.endpoints.auth import to_event_out
from app.core.auth import Principal, enforce_trusted_origin, require_permission
from app.core.client_info import ClientInfo, get_client_info
from app.core.errors import NotFoundError
from app.db.models import SecurityEvent, User
from app.schemas.auth import (
    RevokeAllResponse,
    RoleAssignRequest,
    RoleListResponse,
    RoleOut,
    SecurityEventListResponse,
    UserRolesResponse,
)
from app.services import auth_service, authorization
from app.services.security_events import EVENT_TYPES, record_event

router = APIRouter(dependencies=[Depends(enforce_trusted_origin)])


@router.get("/security/events", response_model=SecurityEventListResponse, tags=["security"])
def list_security_events(
    principal: Principal = Depends(require_permission("security.events.read")),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: datetime | None = None,
    event_type: str | None = None,
    user_id: uuid.UUID | None = None,
) -> SecurityEventListResponse:
    stmt = select(SecurityEvent).order_by(SecurityEvent.created_at.desc()).limit(limit + 1)
    if before is not None:
        stmt = stmt.where(SecurityEvent.created_at < before)
    if event_type is not None:
        if event_type not in EVENT_TYPES:
            return SecurityEventListResponse(events=[], next_before=None)
        stmt = stmt.where(SecurityEvent.event_type == event_type)
    if user_id is not None:
        stmt = stmt.where(SecurityEvent.user_id == user_id)
    rows = list(principal.db.scalars(stmt))
    page, more = rows[:limit], len(rows) > limit
    return SecurityEventListResponse(
        events=[to_event_out(e) for e in page],
        next_before=page[-1].created_at if more and page else None,
    )


@router.get("/authz/roles", response_model=RoleListResponse, tags=["authz"])
def list_roles(
    principal: Principal = Depends(require_permission("users.read")),
) -> RoleListResponse:
    return RoleListResponse(
        roles=[
            RoleOut(name=r.name, description=r.description, permissions=sorted(perms))
            for r, perms in authorization.list_roles(principal.db)
        ]
    )


@router.post("/authz/users/{user_id}/roles", response_model=UserRolesResponse, tags=["authz"])
def assign_role(
    user_id: uuid.UUID,
    body: RoleAssignRequest,
    principal: Principal = Depends(require_permission("roles.manage", write=True)),
    client: ClientInfo = Depends(get_client_info),
) -> UserRolesResponse:
    changed = authorization.assign_role(
        principal.db,
        target_user_id=user_id,
        role_name=body.role,
        actor_id=principal.user.id,
        actor_perms=principal.permissions,
        client=client,
    )
    return UserRolesResponse(
        user_id=user_id, roles=authorization.user_role_names(principal.db, user_id), changed=changed
    )


@router.delete(
    "/authz/users/{user_id}/roles/{role}", response_model=UserRolesResponse, tags=["authz"]
)
def remove_role(
    user_id: uuid.UUID,
    role: str,
    principal: Principal = Depends(require_permission("roles.manage", write=True)),
    client: ClientInfo = Depends(get_client_info),
) -> UserRolesResponse:
    changed = authorization.remove_role(
        principal.db,
        target_user_id=user_id,
        role_name=role,
        actor_id=principal.user.id,
        actor_perms=principal.permissions,
        client=client,
    )
    return UserRolesResponse(
        user_id=user_id, roles=authorization.user_role_names(principal.db, user_id), changed=changed
    )


@router.post(
    "/authz/users/{user_id}/sessions/revoke-all", response_model=RevokeAllResponse, tags=["authz"]
)
def revoke_user_sessions(
    user_id: uuid.UUID,
    principal: Principal = Depends(require_permission("security.sessions.manage", write=True)),
    client: ClientInfo = Depends(get_client_info),
) -> RevokeAllResponse:
    db = principal.db
    if db.scalar(select(User.id).where(User.id == user_id)) is None:
        raise NotFoundError("User not found.")
    count = auth_service.revoke_user_sessions(db, user_id, "admin_revoked")
    record_event(
        db,
        "sessions_revoked_all",
        "success",
        user_id=user_id,
        actor_user_id=principal.user.id,
        client=client,
        details={"revoked": count, "scope": "admin"},
    )
    db.commit()
    return RevokeAllResponse(revoked=count)
