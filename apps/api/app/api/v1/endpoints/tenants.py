"""/api/v1/tenants, /api/v1/invitations and /api/v1/platform/tenants.

Tenant-scoped routes carry the tenant ID in the path; it is untrusted until
`resolve_tenant_context` validates an active membership (ADR-302).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import _dispatch, get_limiter
from app.core.auth import (
    Principal,
    enforce_trusted_origin,
    get_principal,
    require_csrf,
    require_permission,
)
from app.core.client_info import ClientInfo, get_client_info
from app.core.permissions import TENANT_ROLE_RANK
from app.core.rate_limit import RateLimiter
from app.core.tenancy import (
    TenantContext,
    require_tenant_permission,
    resolve_tenant_context,
    tenant_role_permissions,
)
from app.db.models import TenantRole, User
from app.db.session import get_db
from app.schemas.tenant import (
    ActiveTenantRequest,
    ArchiveRequest,
    InvitationCreateRequest,
    InvitationListResponse,
    InvitationOut,
    InvitationPreviewOut,
    InvitationTokenRequest,
    MemberListResponse,
    MemberOut,
    MemberUpdateRequest,
    PlatformTenantListResponse,
    PlatformTenantOut,
    SlugCheckResponse,
    StatusReasonRequest,
    TenantAuditEventOut,
    TenantAuditListResponse,
    TenantCreateRequest,
    TenantDetailOut,
    TenantListResponse,
    TenantRoleListResponse,
    TenantRoleOut,
    TenantSettingsOut,
    TenantSummaryOut,
    TenantUpdateRequest,
    TransferOwnershipRequest,
)
from app.services import invitation_service, membership_service, tenant_service
from app.services.tenant_audit import list_tenant_events, mask_email

router = APIRouter(dependencies=[Depends(enforce_trusted_origin)])


def detail_out(ctx: TenantContext) -> TenantDetailOut:
    t = ctx.tenant
    return TenantDetailOut(
        id=t.id,
        name=t.name,
        slug=t.slug,
        status=t.status,
        created_at=t.created_at,
        role=ctx.role.key,
        role_name=ctx.role.name,
        permissions=sorted(ctx.permissions),
        settings=TenantSettingsOut(
            **{k: t.settings.get(k) for k in ("timezone", "locale", "business_type")}
        )
        if ctx.can("tenant.settings.read")
        else None,
    )


# ------------------------------------------------------------------ my workspaces


@router.get("/tenants", response_model=TenantListResponse, tags=["tenants"])
def list_my_tenants(principal: Principal = Depends(get_principal)) -> TenantListResponse:
    active = principal.session.active_tenant_id
    return TenantListResponse(
        tenants=[
            TenantSummaryOut(
                id=w.tenant.id,
                name=w.tenant.name,
                slug=w.tenant.slug,
                status=w.tenant.status,
                role=w.role.key,
                role_name=w.role.name,
                active=w.tenant.id == active,
            )
            for w in tenant_service.list_workspaces(principal.db, principal.user.id)
        ]
    )


@router.post(
    "/tenants",
    response_model=TenantDetailOut,
    status_code=status.HTTP_201_CREATED,
    tags=["tenants"],
)
def create_tenant(
    body: TenantCreateRequest,
    principal: Principal = Depends(require_csrf),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> TenantDetailOut:
    tenant = tenant_service.create_tenant(
        principal.db,
        limiter,
        principal,
        name=body.name,
        slug=body.slug,
        settings=body.settings(),
        client=client,
    )
    return detail_out(resolve_tenant_context(principal, tenant.id))


@router.get("/tenants/slug-check", response_model=SlugCheckResponse, tags=["tenants"])
def slug_check(
    principal: Principal = Depends(get_principal),
    limiter: RateLimiter = Depends(get_limiter),
    slug: Annotated[str | None, Query(max_length=60)] = None,
    name: Annotated[str | None, Query(max_length=80)] = None,
) -> SlugCheckResponse:
    """Validate a proposed slug, or suggest one from a name. Returns only availability."""
    limiter.hit("slug_check_user", str(principal.user.id))
    if slug is None:
        return SlugCheckResponse(
            slug=tenant_service.suggest_slug(principal.db, name or ""), available=True
        )
    candidate = slug.strip().lower()
    problem = tenant_service.slug_problem(candidate)
    if problem:
        return SlugCheckResponse(slug=candidate, available=False, reason=problem)
    available = tenant_service.slug_available(principal.db, candidate)
    return SlugCheckResponse(
        slug=candidate,
        available=available,
        reason=None if available else "This address is already taken.",
    )


@router.post("/tenants/active", response_model=TenantDetailOut, tags=["tenants"])
def switch_active_tenant(
    body: ActiveTenantRequest, principal: Principal = Depends(require_csrf)
) -> TenantDetailOut:
    return detail_out(tenant_service.set_active_tenant(principal, body.tenant_id))


# ------------------------------------------------------------------ one workspace


@router.get("/tenants/{tenant_id}", response_model=TenantDetailOut, tags=["tenants"])
def get_tenant(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.read")),
) -> TenantDetailOut:
    return detail_out(ctx)


@router.patch("/tenants/{tenant_id}", response_model=TenantDetailOut, tags=["tenants"])
def update_tenant(
    body: TenantUpdateRequest,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.settings.manage", write=True)),
) -> TenantDetailOut:
    tenant_service.update_tenant(ctx, body.model_dump(exclude_unset=True))
    return detail_out(ctx)


@router.post(
    "/tenants/{tenant_id}/archive", status_code=status.HTTP_204_NO_CONTENT, tags=["tenants"]
)
def archive_tenant(
    body: ArchiveRequest,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.delete", write=True)),
) -> Response:
    tenant_service.archive_tenant(ctx, body.confirm_slug)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tenants/{tenant_id}/roles", response_model=TenantRoleListResponse, tags=["tenants"])
def list_roles(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.roles.read")),
) -> TenantRoleListResponse:
    roles = ctx.db.scalars(select(TenantRole).where(TenantRole.tenant_id.is_(None))).all()
    ordered = sorted(roles, key=lambda r: -TENANT_ROLE_RANK.get(r.key, 0))
    return TenantRoleListResponse(
        roles=[
            TenantRoleOut(
                key=r.key,
                name=r.name,
                description=r.description,
                permissions=sorted(tenant_role_permissions(ctx.db, r.id)),
            )
            for r in ordered
        ]
    )


# ------------------------------------------------------------------ members


@router.get("/tenants/{tenant_id}/members", response_model=MemberListResponse, tags=["tenants"])
def list_members(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.read")),
) -> MemberListResponse:
    return MemberListResponse(
        members=[
            MemberOut(
                id=m.membership.id,
                user_id=m.user.id,
                full_name=m.user.full_name,
                email=m.user.email,
                role=m.role.key,
                role_name=m.role.name,
                status=m.membership.status,
                joined_at=m.membership.joined_at,
                is_you=m.user.id == ctx.user_id,
            )
            for m in membership_service.list_members(ctx)
        ]
    )


@router.patch(
    "/tenants/{tenant_id}/members/{membership_id}",
    response_model=MemberListResponse,
    tags=["tenants"],
)
def update_member(
    membership_id: uuid.UUID,
    body: MemberUpdateRequest,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.manage", write=True)),
) -> MemberListResponse:
    if body.role is not None:
        membership_service.change_role(ctx, membership_id, body.role)
    if body.status is not None:
        membership_service.set_status(ctx, membership_id, body.status)
    return list_members(ctx)


@router.delete(
    "/tenants/{tenant_id}/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["tenants"],
)
def remove_member(
    membership_id: uuid.UUID,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.manage", write=True)),
) -> Response:
    membership_service.remove_member(ctx, membership_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tenants/{tenant_id}/leave", status_code=status.HTTP_204_NO_CONTENT, tags=["tenants"])
def leave_tenant(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.read", write=True)),
) -> Response:
    membership_service.leave(ctx)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/tenants/{tenant_id}/transfer-ownership", response_model=MemberListResponse, tags=["tenants"]
)
def transfer_ownership(
    body: TransferOwnershipRequest,
    ctx: TenantContext = Depends(
        require_tenant_permission("tenant.transfer_ownership", write=True)
    ),
) -> MemberListResponse:
    membership_service.transfer_ownership(ctx, body.membership_id)
    # The actor is now an admin; re-resolve so the response reflects their new rights.
    fresh = resolve_tenant_context(ctx.principal, ctx.tenant_id)
    return list_members(fresh)


# ------------------------------------------------------------------ invitations


def _invitation_out(row: invitation_service.InvitationRow, now: datetime) -> InvitationOut:
    i = row.invitation
    return InvitationOut(
        id=i.id,
        email=i.email,
        role=row.role.key,
        role_name=row.role.name,
        status=i.status,
        expires_at=i.expires_at,
        expired=i.expires_at <= now,
        invited_by=row.inviter.full_name if row.inviter else None,
        created_at=i.created_at,
    )


@router.get(
    "/tenants/{tenant_id}/invitations", response_model=InvitationListResponse, tags=["tenants"]
)
def list_invitations(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.invite")),
) -> InvitationListResponse:
    now = invitation_service._utcnow()
    return InvitationListResponse(
        invitations=[_invitation_out(r, now) for r in invitation_service.list_invitations(ctx)]
    )


@router.post(
    "/tenants/{tenant_id}/invitations",
    response_model=InvitationListResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["tenants"],
)
def create_invitation(
    body: InvitationCreateRequest,
    background: BackgroundTasks,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.invite", write=True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> InvitationListResponse:
    _, outbox = invitation_service.create_invitation(
        ctx, limiter, email=body.email, role_key=body.role
    )
    _dispatch(background, outbox)
    return list_invitations(ctx)


@router.delete(
    "/tenants/{tenant_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["tenants"],
)
def revoke_invitation(
    invitation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_tenant_permission("tenant.members.invite", write=True)),
) -> Response:
    invitation_service.revoke_invitation(ctx, invitation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invitations/preview", response_model=InvitationPreviewOut, tags=["invitations"])
def preview_invitation(
    body: InvitationTokenRequest,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> InvitationPreviewOut:
    p = invitation_service.preview_invitation(db, limiter, body.token, client)
    return InvitationPreviewOut(
        workspace_name=p.tenant.name,
        role_name=p.role.name,
        invited_by=p.inviter_name,
        email_hint=mask_email(p.invitation.email),
        expires_at=p.invitation.expires_at,
    )


@router.post("/invitations/accept", response_model=TenantDetailOut, tags=["invitations"])
def accept_invitation(
    body: InvitationTokenRequest,
    principal: Principal = Depends(require_csrf),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> TenantDetailOut:
    tenant = invitation_service.accept_invitation(
        principal.db, limiter, principal, body.token, client
    )
    return detail_out(resolve_tenant_context(principal, tenant.id))


# ------------------------------------------------------------------ audit


@router.get(
    "/tenants/{tenant_id}/audit-events", response_model=TenantAuditListResponse, tags=["tenants"]
)
def tenant_audit_events(
    ctx: TenantContext = Depends(require_tenant_permission("tenant.audit.read")),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: datetime | None = None,
) -> TenantAuditListResponse:
    events, next_before = list_tenant_events(ctx.db, ctx.tenant_id, limit=limit, before=before)
    actor_ids = {e.actor_user_id for e in events if e.actor_user_id}
    names: dict[uuid.UUID, str] = {}
    if actor_ids:
        rows = ctx.db.execute(select(User.id, User.full_name).where(User.id.in_(actor_ids))).all()
        names = {row[0]: row[1] for row in rows}
    return TenantAuditListResponse(
        events=[
            TenantAuditEventOut(
                id=e.id,
                created_at=e.created_at,
                event_type=e.event_type,
                actor_user_id=e.actor_user_id,
                actor_name=names.get(e.actor_user_id) if e.actor_user_id else None,
                resource_type=e.resource_type,
                resource_id=e.resource_id,
                details=e.details,
            )
            for e in events
        ],
        next_before=next_before,
    )


# ------------------------------------------------------------------ platform operators


@router.get("/platform/tenants", response_model=PlatformTenantListResponse, tags=["platform"])
def platform_tenants(
    principal: Principal = Depends(require_permission("tenants.read")),
) -> PlatformTenantListResponse:
    return PlatformTenantListResponse(
        tenants=[
            PlatformTenantOut(
                id=t.id,
                name=t.name,
                slug=t.slug,
                status=t.status,
                status_reason=t.status_reason,
                member_count=count,
                created_at=t.created_at,
            )
            for t, count in tenant_service.platform_list_tenants(principal.db)
        ]
    )


def _platform_status(new_status: str):  # type: ignore[no-untyped-def]
    def endpoint(
        tenant_id: uuid.UUID,
        body: StatusReasonRequest,
        principal: Principal = Depends(require_permission("tenants.manage", write=True)),
        client: ClientInfo = Depends(get_client_info),
    ) -> PlatformTenantOut:
        t = tenant_service.platform_set_status(
            principal.db,
            tenant_id=tenant_id,
            status=new_status,
            reason=body.reason,
            actor_user_id=principal.user.id,
            client=client,
        )
        return PlatformTenantOut(
            id=t.id,
            name=t.name,
            slug=t.slug,
            status=t.status,
            status_reason=t.status_reason,
            member_count=0,
            created_at=t.created_at,
        )

    return endpoint


router.add_api_route(
    "/platform/tenants/{tenant_id}/suspend",
    _platform_status("suspended"),
    methods=["POST"],
    response_model=PlatformTenantOut,
    tags=["platform"],
)
router.add_api_route(
    "/platform/tenants/{tenant_id}/reactivate",
    _platform_status("active"),
    methods=["POST"],
    response_model=PlatformTenantOut,
    tags=["platform"],
)
