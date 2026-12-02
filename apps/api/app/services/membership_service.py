"""Workspace membership lifecycle and owner safeguards (ADR-303).

Rules (all server-side):
- Actors never change their own role/status (use "leave" or ownership transfer).
- Non-owners may only manage members ranked strictly below them, and only assign
  roles ranked strictly below their own. Owners may manage anyone.
- The last active owner cannot be demoted, suspended, removed or leave.
- Every change is a tenant audit event.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.permissions import TENANT_OWNER_ROLE, TENANT_ROLE_RANK
from app.core.tenancy import TenantContext
from app.db.models import TenantMembership, TenantRole, User
from app.services.tenant_audit import record_tenant_event


@dataclass(frozen=True)
class MemberRow:
    membership: TenantMembership
    user: User
    role: TenantRole


def list_members(ctx: TenantContext) -> list[MemberRow]:
    rows = ctx.db.execute(
        select(TenantMembership, User, TenantRole)
        .join(User, User.id == TenantMembership.user_id)
        .join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(TenantMembership.tenant_id == ctx.tenant_id, TenantMembership.status != "removed")
        .order_by(TenantRole.key != TENANT_OWNER_ROLE, func.lower(User.full_name))
    ).all()
    return [MemberRow(m, u, r) for m, u, r in rows]


def system_role(db: Session, key: str) -> TenantRole:
    role = db.scalar(
        select(TenantRole).where(TenantRole.key == key, TenantRole.tenant_id.is_(None))
    )
    if role is None:
        raise NotFoundError("Role not found.", code="role_not_found")
    return role


def _member(ctx: TenantContext, membership_id: uuid.UUID) -> tuple[TenantMembership, TenantRole]:
    # Explicit tenant filter in addition to RLS: an ID from another tenant is "not found".
    row = ctx.db.execute(
        select(TenantMembership, TenantRole)
        .join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(TenantMembership.id == membership_id, TenantMembership.tenant_id == ctx.tenant_id)
    ).first()
    if row is None or row[0].status == "removed":
        raise NotFoundError("Member not found.", code="member_not_found")
    return row[0], row[1]


def _active_owner_count(ctx: TenantContext) -> int:
    owner = system_role(ctx.db, TENANT_OWNER_ROLE)
    return int(
        ctx.db.scalar(
            select(func.count())
            .select_from(TenantMembership)
            .where(
                TenantMembership.tenant_id == ctx.tenant_id,
                TenantMembership.role_id == owner.id,
                TenantMembership.status == "active",
            )
        )
        or 0
    )


def _is_owner(ctx: TenantContext) -> bool:
    return ctx.role.key == TENANT_OWNER_ROLE


def _guard_target(ctx: TenantContext, target: TenantMembership, target_role: TenantRole) -> None:
    if target.user_id == ctx.user_id:
        raise ForbiddenError(
            "You cannot change your own membership here.", code="self_membership_change"
        )
    if not _is_owner(ctx) and TENANT_ROLE_RANK[target_role.key] >= TENANT_ROLE_RANK[ctx.role.key]:
        raise ForbiddenError(
            "You can only manage members with a lower role than yours.", code="insufficient_rank"
        )


def _guard_last_owner(ctx: TenantContext, target_role: TenantRole) -> None:
    if target_role.key == TENANT_OWNER_ROLE and _active_owner_count(ctx) <= 1:
        raise AppError(
            "A workspace must keep at least one owner. Transfer ownership first.", code="last_owner"
        )


def change_role(ctx: TenantContext, membership_id: uuid.UUID, role_key: str) -> TenantMembership:
    target, current = _member(ctx, membership_id)
    _guard_target(ctx, target, current)
    new_role = system_role(ctx.db, role_key)
    if new_role.id == current.id:
        return target
    if not _is_owner(ctx) and TENANT_ROLE_RANK[new_role.key] >= TENANT_ROLE_RANK[ctx.role.key]:
        raise ForbiddenError(
            "You cannot assign a role equal to or above your own.", code="privilege_escalation"
        )
    if current.key == TENANT_OWNER_ROLE:
        _guard_last_owner(ctx, current)
    target.role_id = new_role.id
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "member.role_changed",
        actor_user_id=ctx.user_id,
        resource_type="membership",
        resource_id=target.id,
        details={"from": current.key, "to": new_role.key, "user_id": str(target.user_id)},
    )
    ctx.db.commit()
    return target


def set_status(ctx: TenantContext, membership_id: uuid.UUID, status: str) -> TenantMembership:
    if status not in ("active", "suspended"):
        raise AppError("Unsupported status.", code="invalid_status")
    target, role = _member(ctx, membership_id)
    _guard_target(ctx, target, role)
    if target.status == status:
        return target
    if status == "suspended":
        _guard_last_owner(ctx, role)
    target.status = status
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "member.suspended" if status == "suspended" else "member.reactivated",
        actor_user_id=ctx.user_id,
        resource_type="membership",
        resource_id=target.id,
        details={"user_id": str(target.user_id)},
    )
    ctx.db.commit()
    return target


def remove_member(ctx: TenantContext, membership_id: uuid.UUID) -> None:
    target, role = _member(ctx, membership_id)
    _guard_target(ctx, target, role)
    _guard_last_owner(ctx, role)
    target.status = "removed"
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "member.removed",
        actor_user_id=ctx.user_id,
        resource_type="membership",
        resource_id=target.id,
        details={"user_id": str(target.user_id)},
    )
    ctx.db.commit()


def leave(ctx: TenantContext) -> None:
    if _is_owner(ctx):
        _guard_last_owner(ctx, ctx.role)
    ctx.membership.status = "removed"
    if ctx.principal.session.active_tenant_id == ctx.tenant_id:
        ctx.principal.session.active_tenant_id = None
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "member.left",
        actor_user_id=ctx.user_id,
        resource_type="membership",
        resource_id=ctx.membership.id,
    )
    ctx.db.commit()


def transfer_ownership(ctx: TenantContext, membership_id: uuid.UUID) -> None:
    """Owner hands ownership to an active member and becomes an admin."""
    if not _is_owner(ctx):
        raise ForbiddenError("Only an owner can transfer ownership.", code="not_owner")
    target, role = _member(ctx, membership_id)
    if target.user_id == ctx.user_id:
        raise AppError("You already own this workspace.", code="self_transfer")
    if target.status != "active":
        raise AppError("Ownership can only go to an active member.", code="member_inactive")
    owner, admin = system_role(ctx.db, TENANT_OWNER_ROLE), system_role(ctx.db, "admin")
    target.role_id = owner.id
    ctx.membership.role_id = admin.id
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        "ownership.transferred",
        actor_user_id=ctx.user_id,
        resource_type="membership",
        resource_id=target.id,
        details={"to_user_id": str(target.user_id), "previous_role": role.key},
    )
    ctx.db.commit()
