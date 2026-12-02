"""Authorization service (ADR-204): deny by default, server-side checks only.

`has_permission` accepts a reserved `scope` argument so Phase 3 can add
workspace/resource scoping without changing call sites.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.client_info import ClientInfo
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.permissions import PROTECTED_ROLE
from app.db.models import Permission, Role, RolePermission, User, UserRole
from app.services.security_events import record_event


def user_role_names(db: Session, user_id: uuid.UUID) -> list[str]:
    stmt = (
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.name)
    )
    return list(db.scalars(stmt))


def user_permissions(db: Session, user_id: uuid.UUID) -> frozenset[str]:
    stmt = (
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id)
    )
    return frozenset(db.scalars(stmt))


def role_permissions(db: Session, role_id: uuid.UUID) -> frozenset[str]:
    stmt = (
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    )
    return frozenset(db.scalars(stmt))


def has_permission(granted: frozenset[str], permission: str, *, scope: object = None) -> bool:
    """Phase 2: global permissions only. `scope` is reserved for Phase 3 tenancy."""
    del scope
    return permission in granted


def list_roles(db: Session) -> list[tuple[Role, frozenset[str]]]:
    roles = db.scalars(select(Role).order_by(Role.name)).all()
    return [(r, role_permissions(db, r.id)) for r in roles]


def _get_role(db: Session, name: str) -> Role:
    role = db.scalar(select(Role).where(Role.name == name))
    if role is None:
        raise NotFoundError("Role not found.")
    return role


def _guard_change(
    db: Session,
    actor_id: uuid.UUID | None,
    actor_perms: frozenset[str] | None,
    target: User,
    role: Role,
) -> None:
    """Prevent privilege escalation. `actor_id=None` means a trusted operator (CLI)."""
    if actor_id is None:
        return
    actor_perms = actor_perms or frozenset()
    if actor_id == target.id:
        raise ForbiddenError("You cannot change your own roles.", code="self_role_change")
    if not role_permissions(db, role.id) <= actor_perms:
        raise ForbiddenError(
            "You cannot manage a role with permissions you do not hold.",
            code="privilege_escalation",
        )
    if role.name == PROTECTED_ROLE and PROTECTED_ROLE not in user_role_names(db, actor_id):
        raise ForbiddenError(
            "Only an owner can manage the owner role.", code="privilege_escalation"
        )


def assign_role(
    db: Session,
    *,
    target_user_id: uuid.UUID,
    role_name: str,
    actor_id: uuid.UUID | None,
    actor_perms: frozenset[str] | None,
    client: ClientInfo | None,
) -> bool:
    """Grant a role. Returns False if the user already had it."""
    target = db.get(User, target_user_id)
    if target is None:
        raise NotFoundError("User not found.")
    role = _get_role(db, role_name)
    _guard_change(db, actor_id, actor_perms, target, role)
    if db.get(UserRole, (target.id, role.id)) is not None:
        return False
    db.add(UserRole(user_id=target.id, role_id=role.id, granted_by_user_id=actor_id))
    record_event(
        db,
        "role_assigned",
        "success",
        user_id=target.id,
        actor_user_id=actor_id,
        client=client,
        details={"role": role.name, "via": "api" if actor_id else "cli"},
    )
    db.commit()
    return True


def remove_role(
    db: Session,
    *,
    target_user_id: uuid.UUID,
    role_name: str,
    actor_id: uuid.UUID | None,
    actor_perms: frozenset[str] | None,
    client: ClientInfo | None,
) -> bool:
    target = db.get(User, target_user_id)
    if target is None:
        raise NotFoundError("User not found.")
    role = _get_role(db, role_name)
    _guard_change(db, actor_id, actor_perms, target, role)
    if db.get(UserRole, (target.id, role.id)) is None:
        return False
    if role.name == PROTECTED_ROLE:
        owners = db.scalar(
            select(func.count()).select_from(UserRole).where(UserRole.role_id == role.id)
        )
        if (owners or 0) <= 1:
            raise AppError("The last owner cannot be removed.", code="last_owner")
    db.execute(delete(UserRole).where(UserRole.user_id == target.id, UserRole.role_id == role.id))
    record_event(
        db,
        "role_removed",
        "success",
        user_id=target.id,
        actor_user_id=actor_id,
        client=client,
        details={"role": role.name, "via": "api" if actor_id else "cli"},
    )
    db.commit()
    return True
