"""Tenant context resolution and tenant-scoped authorization (ADR-302).

Every tenant-scoped request goes through `resolve_tenant_context`:

1. the caller is authenticated (Principal);
2. the requested tenant ID (from the URL, or the session's active workspace) is
   treated as untrusted input;
3. an ACTIVE membership for (tenant, user) must exist — otherwise 404, so
   outsiders cannot even confirm a workspace exists;
4. the tenant must be active (suspended/archived → 403 for members);
5. permissions come from the membership's tenant role;
6. the Session's RLS context is set to that tenant, so PostgreSQL row-level
   security restricts every subsequent query in the request to it.

The context lives only for the request's Session (reset automatically).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_principal, require_csrf
from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import Tenant, TenantMembership, TenantRole, TenantRolePermission
from app.db.session import set_rls_context

logger = logging.getLogger("kvl.security")

TENANT_NOT_FOUND = "Workspace not found."


@dataclass(frozen=True)
class TenantContext:
    """Trusted, validated tenant context for one request."""

    tenant: Tenant
    membership: TenantMembership
    role: TenantRole
    permissions: frozenset[str]
    principal: Principal

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.tenant.id

    @property
    def user_id(self) -> uuid.UUID:
        return self.principal.user.id

    @property
    def db(self) -> Session:
        return self.principal.db

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def require(self, permission: str) -> None:
        if permission not in self.permissions:
            logger.warning(
                "tenant_authorization_denied",
                extra={
                    "permission": permission,
                    "tenant_id": str(self.tenant_id),
                    "user_id": str(self.user_id),
                },
            )
            raise ForbiddenError("You do not have permission to perform this action.")


def tenant_role_permissions(db: Session, role_id: uuid.UUID) -> frozenset[str]:
    return frozenset(
        db.scalars(
            select(TenantRolePermission.permission_key).where(
                TenantRolePermission.role_id == role_id
            )
        )
    )


def resolve_tenant_context(
    principal: Principal, tenant_id: uuid.UUID, *, allow_inactive_tenant: bool = False
) -> TenantContext:
    db = principal.db
    # Membership lookup runs under the user's identity only (RLS "own memberships").
    set_rls_context(db, tenant_id=None)
    row = db.execute(
        select(TenantMembership, Tenant, TenantRole)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == principal.user.id,
        )
    ).first()
    if row is None or row[0].status != "active" or row[1].status == "archived":
        raise NotFoundError(TENANT_NOT_FOUND, code="tenant_not_found")
    membership, tenant, role = row[0], row[1], row[2]
    if tenant.status != "active" and not allow_inactive_tenant:
        raise ForbiddenError(
            "This workspace is suspended. Contact KVL AI CALL support.", code="tenant_suspended"
        )
    set_rls_context(db, tenant_id=str(tenant.id))
    return TenantContext(
        tenant=tenant,
        membership=membership,
        role=role,
        permissions=tenant_role_permissions(db, role.id),
        principal=principal,
    )


def get_tenant_context(
    tenant_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> TenantContext:
    """FastAPI dependency for `/tenants/{tenant_id}/...` routes."""
    return resolve_tenant_context(principal, tenant_id)


def require_tenant_permission(
    permission: str, *, write: bool = False
) -> Callable[..., TenantContext]:
    """Dependency factory: valid membership + tenant permission (+ CSRF for writes)."""
    base = require_csrf if write else get_principal

    def dependency(tenant_id: uuid.UUID, principal: Principal = Depends(base)) -> TenantContext:
        ctx = resolve_tenant_context(principal, tenant_id)
        ctx.require(permission)
        return ctx

    return dependency


def active_tenant_context(principal: Principal) -> TenantContext | None:
    """The session's active workspace, re-validated. Clears it if no longer valid."""
    tenant_id = principal.session.active_tenant_id
    if tenant_id is None:
        return None
    try:
        return resolve_tenant_context(principal, tenant_id, allow_inactive_tenant=True)
    except (NotFoundError, ForbiddenError):
        principal.session.active_tenant_id = None
        principal.db.commit()
        return None
