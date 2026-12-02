"""Workspace invitations (spec §5.6): hashed single-use tokens, expiry, revocation,
rate limits, email delivery and membership validation on acceptance.

RLS: an invitation is visible either inside its tenant's context, or to the
holder of its token (the token hash is placed in the transaction context).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.client_info import ClientInfo
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.permissions import TENANT_OWNER_ROLE, TENANT_ROLE_RANK
from app.core.rate_limit import RateLimiter
from app.core.security import hash_token, new_token
from app.core.tenancy import TenantContext
from app.db.models import Tenant, TenantInvitation, TenantMembership, TenantRole, User
from app.db.session import set_rls_context
from app.services import email_templates as tpl
from app.services.auth_service import Outbox, normalize_email
from app.services.membership_service import system_role
from app.services.tenant_audit import mask_email, record_tenant_event

INVALID_INVITATION = "This invitation is invalid, expired or has already been used."


class InvitationError(AppError):
    code = "invitation_invalid"


@dataclass(frozen=True)
class InvitationRow:
    invitation: TenantInvitation
    role: TenantRole
    inviter: User | None


def _utcnow() -> datetime:
    return datetime.now(UTC)


def list_invitations(ctx: TenantContext) -> list[InvitationRow]:
    rows = ctx.db.execute(
        select(TenantInvitation, TenantRole, User)
        .join(TenantRole, TenantRole.id == TenantInvitation.role_id)
        .outerjoin(User, User.id == TenantInvitation.invited_by_user_id)
        .where(TenantInvitation.tenant_id == ctx.tenant_id, TenantInvitation.status == "pending")
        .order_by(TenantInvitation.created_at.desc())
    ).all()
    return [InvitationRow(i, r, u) for i, r, u in rows]


def create_invitation(
    ctx: TenantContext, limiter: RateLimiter, *, email: str, role_key: str
) -> tuple[TenantInvitation, Outbox]:
    limiter.hit("invite_tenant", str(ctx.tenant_id))
    limiter.hit("invite_actor", str(ctx.user_id))
    email = normalize_email(email)
    from app.services.billing import entitlements as billing
    from app.services.billing.service import quota_usage

    billing.require_quota(
        ctx.db, ctx.tenant_id, "seats", quota_usage(ctx.db, ctx.tenant_id)["seats"]
    )
    role = system_role(ctx.db, role_key)
    if role.key == TENANT_OWNER_ROLE:
        raise AppError(
            "Invite as admin, then transfer ownership if needed.", code="owner_invite_not_allowed"
        )
    if (
        ctx.role.key != TENANT_OWNER_ROLE
        and TENANT_ROLE_RANK[role.key] >= TENANT_ROLE_RANK[ctx.role.key]
    ):
        raise ForbiddenError(
            "You cannot invite someone with a role equal to or above your own.",
            code="privilege_escalation",
        )

    existing_member = ctx.db.scalar(
        select(TenantMembership)
        .join(User, User.id == TenantMembership.user_id)
        .where(
            TenantMembership.tenant_id == ctx.tenant_id,
            User.email == email,
            TenantMembership.status == "active",
        )
    )
    if existing_member is not None:
        raise AppError("This person is already a member of the workspace.", code="already_member")

    now = _utcnow()
    # Re-inviting supersedes any earlier pending invitation for the same address.
    ctx.db.execute(
        update(TenantInvitation)
        .where(
            TenantInvitation.tenant_id == ctx.tenant_id,
            TenantInvitation.email == email,
            TenantInvitation.status == "pending",
        )
        .values(status="revoked", responded_at=now)
    )
    raw = new_token()
    ttl = get_settings().invitation_ttl_hours
    invitation = TenantInvitation(
        tenant_id=ctx.tenant_id,
        email=email,
        role_id=role.id,
        token_hash=hash_token(raw),
        expires_at=now + timedelta(hours=ttl),
        invited_by_user_id=ctx.user_id,
    )
    ctx.db.add(invitation)
    ctx.db.flush()
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "member.invited",
        actor_user_id=ctx.user_id,
        resource_type="invitation",
        resource_id=invitation.id,
        details={"email": mask_email(email), "role": role.key},
    )
    ctx.db.commit()
    outbox = Outbox()
    outbox.add(
        tpl.invitation_email(
            email,
            ctx.principal.user.full_name,
            ctx.tenant.name,
            role.name,
            f"{get_settings().web_base_url}/invitations/accept#token={raw}",
            max(1, ttl // 24),
        ),
        ctx.user_id,
    )
    return invitation, outbox


def revoke_invitation(ctx: TenantContext, invitation_id: uuid.UUID) -> None:
    invitation = ctx.db.scalar(
        select(TenantInvitation).where(
            TenantInvitation.id == invitation_id, TenantInvitation.tenant_id == ctx.tenant_id
        )
    )
    if invitation is None or invitation.status != "pending":
        raise NotFoundError("Invitation not found.", code="invitation_not_found")
    invitation.status = "revoked"
    invitation.responded_at = _utcnow()
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "invitation.revoked",
        actor_user_id=ctx.user_id,
        resource_type="invitation",
        resource_id=invitation.id,
        details={"email": mask_email(invitation.email)},
    )
    ctx.db.commit()


@dataclass(frozen=True)
class InvitationPreview:
    invitation: TenantInvitation
    tenant: Tenant
    role: TenantRole
    inviter_name: str | None


def _load_by_token(db: Session, token: str) -> InvitationPreview:
    set_rls_context(db, invite_token_hash=hash_token(token))
    row = db.execute(
        select(TenantInvitation, Tenant, TenantRole)
        .join(Tenant, Tenant.id == TenantInvitation.tenant_id)
        .join(TenantRole, TenantRole.id == TenantInvitation.role_id)
        .where(TenantInvitation.token_hash == hash_token(token))
    ).first()
    if row is None:
        raise InvitationError(INVALID_INVITATION)
    invitation, tenant, role = row[0], row[1], row[2]
    if (
        invitation.status != "pending"
        or invitation.expires_at <= _utcnow()
        or tenant.status != "active"
    ):
        raise InvitationError(INVALID_INVITATION)
    inviter = db.get(User, invitation.invited_by_user_id) if invitation.invited_by_user_id else None
    return InvitationPreview(invitation, tenant, role, inviter.full_name if inviter else None)


def preview_invitation(
    db: Session, limiter: RateLimiter, token: str, client: ClientInfo
) -> InvitationPreview:
    limiter.hit("invitation_redeem_ip", client.ip)
    return _load_by_token(db, token)


def accept_invitation(
    db: Session, limiter: RateLimiter, principal: Principal, token: str, client: ClientInfo
) -> Tenant:
    limiter.hit("invitation_redeem_ip", client.ip)
    found = _load_by_token(db, token)
    invitation, tenant, role = found.invitation, found.tenant, found.role
    if principal.user.email != invitation.email:
        raise ForbiddenError(
            "This invitation was sent to a different email address. Sign in with that address.",
            code="invitation_email_mismatch",
        )
    now = _utcnow()
    set_rls_context(db, tenant_id=str(tenant.id))
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant.id, TenantMembership.user_id == principal.user.id
        )
    )
    if membership is not None and membership.status == "suspended":
        raise ForbiddenError(
            "Your membership in this workspace is suspended. Contact a workspace admin.",
            code="membership_suspended",
        )
    if membership is None:
        membership = TenantMembership(
            tenant_id=tenant.id, user_id=principal.user.id, role_id=role.id, joined_at=now
        )
        db.add(membership)
    elif membership.status == "removed":
        membership.status, membership.role_id, membership.joined_at = "active", role.id, now
    # An already-active member keeps their current role; the invitation is just consumed.
    invitation.status = "accepted"
    invitation.accepted_by_user_id = principal.user.id
    invitation.responded_at = now
    db.flush()
    record_tenant_event(
        db,
        tenant.id,
        "invitation.accepted",
        actor_user_id=principal.user.id,
        resource_type="invitation",
        resource_id=invitation.id,
        details={"role": role.key},
    )
    principal.session.active_tenant_id = tenant.id
    db.commit()
    return tenant
