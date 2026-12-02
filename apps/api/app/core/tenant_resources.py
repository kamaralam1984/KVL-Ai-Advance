"""Tenant-scoped naming for cache keys, object storage, realtime channels and
background jobs (ADR-305). Later phases MUST use these helpers instead of
building keys/paths by hand.

No cache, object store, queue or realtime server exists yet (Phases 1-3); these
helpers fix the conventions now and are covered by tests.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError
from app.db.models import Tenant, TenantMembership
from app.db.session import set_rls_context

_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def _segment(value: object) -> str:
    text = str(value)
    if not _SEGMENT.match(text) or text in {".", ".."}:
        raise ValueError(f"Unsafe key segment: {text!r}")
    return text


def tenant_cache_key(tenant_id: uuid.UUID, namespace: str, *parts: object) -> str:
    """`t:<tenant>:<namespace>:<parts…>` — tenant first so a tenant can be purged by prefix."""
    return ":".join(["t", str(tenant_id), _segment(namespace), *(_segment(p) for p in parts)])


def user_cache_key(tenant_id: uuid.UUID, user_id: uuid.UUID, namespace: str, *parts: object) -> str:
    """Per-user data inside a tenant (never shared between members)."""
    return tenant_cache_key(tenant_id, namespace, "u", str(user_id), *parts)


def tenant_object_key(
    tenant_id: uuid.UUID, category: str, object_id: uuid.UUID, filename: str
) -> str:
    """`tenants/<tenant>/<category>/<object>/<filename>` for object storage."""
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120].lstrip(".") or "file"
    return f"tenants/{tenant_id}/{_segment(category)}/{object_id}/{safe_name}"


def object_key_tenant(key: str) -> uuid.UUID | None:
    match = re.match(r"^tenants/([0-9a-f-]{36})/", key)
    return uuid.UUID(match.group(1)) if match else None


def assert_object_key_owned(key: str, tenant_id: uuid.UUID) -> None:
    """Call before serving/deleting a stored object (in addition to a DB ownership check)."""
    if object_key_tenant(key) != tenant_id or "/../" in key:
        raise ForbiddenError(
            "Object does not belong to this workspace.", code="cross_tenant_object"
        )


def tenant_channel(tenant_id: uuid.UUID, topic: str, *parts: object) -> str:
    """Realtime channel name; subscriptions must be authorised against the same tenant."""
    return ".".join(["tenant", str(tenant_id), _segment(topic), *(_segment(p) for p in parts)])


@dataclass(frozen=True)
class TenantJobContext:
    """Payload header every tenant job must carry. Never trusted on its own."""

    tenant_id: uuid.UUID
    actor_user_id: uuid.UUID | None  # None = system job (must be an approved platform job)
    purpose: str
    resource_ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)


def enter_job_context(db: Session, job: TenantJobContext) -> Tenant:
    """Re-validate a job's tenant (and actor membership) before doing any work,
    then scope the Session's RLS context to that tenant."""
    set_rls_context(
        db,
        user_id=str(job.actor_user_id) if job.actor_user_id else None,
        tenant_id=str(job.tenant_id),
    )
    tenant = db.scalar(select(Tenant).where(Tenant.id == job.tenant_id))
    if tenant is None or tenant.status != "active":
        raise ForbiddenError("Job tenant is not active.", code="job_tenant_inactive")
    if job.actor_user_id is not None:
        membership = db.scalar(
            select(TenantMembership).where(
                TenantMembership.tenant_id == job.tenant_id,
                TenantMembership.user_id == job.actor_user_id,
                TenantMembership.status == "active",
            )
        )
        if membership is None:
            raise ForbiddenError(
                "Job actor is not a member of the tenant.", code="job_actor_invalid"
            )
    return tenant
