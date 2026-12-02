"""Knowledge collections (Phase 9.2, spec §3.3, §3.13). Every change is audited."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.core.tenancy import TenantContext
from app.db.models import TenantMembership
from app.db.models_kb import (
    COLLECTION_ACCESS,
    KbChunk,
    KbCollection,
    KbCollectionMember,
    KbDocument,
)
from app.services.kb.access import get_collection, visible
from app.services.tenant_audit import record_tenant_event

LANGUAGES: Final = ("en", "hi", "multi")
EDITABLE: Final = ("name", "description", "purpose", "language", "access")


def now() -> datetime:
    return datetime.now(UTC)


def _audit(ctx: TenantContext, event: str, c: KbCollection, **details: Any) -> None:
    record_tenant_event(
        ctx.db,
        ctx.tenant_id,
        event,
        actor_user_id=ctx.user_id,
        resource_type="kb_collection",
        resource_id=c.id,
        details=details,
    )


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "name" in values:
        name = " ".join(str(values["name"] or "").split())
        if not 2 <= len(name) <= 120:
            raise AppError("Name must be 2 to 120 characters.", code="invalid_collection")
        out["name"] = name
    for key, limit in (("description", 1000), ("purpose", 200)):
        if key in values:
            out[key] = (str(values[key] or "").strip()[:limit]) or None
    if "language" in values:
        lang = values["language"] or None
        if lang is not None and lang not in LANGUAGES:
            raise AppError("Language must be en, hi or multi.", code="invalid_collection")
        out["language"] = lang
    if "access" in values:
        if values["access"] not in COLLECTION_ACCESS:
            raise AppError("Unknown access level.", code="invalid_collection")
        out["access"] = values["access"]
    return out


def _flush_unique(ctx: TenantContext) -> None:
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError(
            "An active collection with this name already exists.", code="kb_collection_exists"
        ) from None


def _commit_unique(ctx: TenantContext) -> None:
    try:
        ctx.db.commit()
    except IntegrityError:
        ctx.db.rollback()
        raise AppError(
            "An active collection with this name already exists.", code="kb_collection_exists"
        ) from None


def create(ctx: TenantContext, values: dict[str, Any]) -> KbCollection:
    ctx.require("kb.manage")
    data = _clean({"access": "all_members", **values})
    if "name" not in data:
        raise AppError("Name is required.", code="invalid_collection")
    c = KbCollection(tenant_id=ctx.tenant_id, created_by=ctx.user_id, status="active", **data)
    ctx.db.add(c)
    _flush_unique(ctx)  # the unique name index fires here, before the audit row
    _audit(ctx, "kb.collection.created", c, access=c.access)
    _commit_unique(ctx)
    return c


def update(ctx: TenantContext, collection_id: uuid.UUID, values: dict[str, Any]) -> KbCollection:
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    data = _clean({k: v for k, v in values.items() if k in EDITABLE})
    changed = [k for k, v in data.items() if getattr(c, k) != v]
    for k in changed:
        setattr(c, k, data[k])
    _flush_unique(ctx)
    if changed:
        _audit(ctx, "kb.collection.updated", c, fields=changed)
    _commit_unique(ctx)
    return c


def set_members(
    ctx: TenantContext, collection_id: uuid.UUID, user_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    wanted = set(user_ids)
    if len(wanted) > 500:
        raise AppError("At most 500 members per collection.", code="invalid_collection")
    if wanted:
        active = set(
            ctx.db.scalars(
                select(TenantMembership.user_id).where(
                    TenantMembership.tenant_id == ctx.tenant_id,
                    TenantMembership.user_id.in_(wanted),
                    TenantMembership.status == "active",
                )
            )
        )
        if active != wanted:
            raise AppError(
                "Members must be active members of this workspace.",
                code="invalid_collection_member",
            )
    current = set(
        ctx.db.scalars(
            select(KbCollectionMember.user_id).where(
                KbCollectionMember.tenant_id == ctx.tenant_id,
                KbCollectionMember.collection_id == c.id,
            )
        )
    )
    removed, added = current - wanted, wanted - current
    if removed:
        ctx.db.execute(
            delete(KbCollectionMember).where(
                KbCollectionMember.tenant_id == ctx.tenant_id,
                KbCollectionMember.collection_id == c.id,
                KbCollectionMember.user_id.in_(removed),
            )
        )
    for uid in added:
        ctx.db.add(KbCollectionMember(tenant_id=ctx.tenant_id, collection_id=c.id, user_id=uid))
    if added or removed:
        _audit(ctx, "kb.collection.members_changed", c, added=len(added), removed=len(removed))
    ctx.db.commit()
    return sorted(wanted, key=str)


def members(ctx: TenantContext, c: KbCollection) -> list[uuid.UUID]:
    return list(
        ctx.db.scalars(
            select(KbCollectionMember.user_id).where(
                KbCollectionMember.tenant_id == ctx.tenant_id,
                KbCollectionMember.collection_id == c.id,
            )
        )
    )


def archive(ctx: TenantContext, collection_id: uuid.UUID) -> KbCollection:
    """Archived collections leave retrieval at once; documents are kept."""
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    if c.status != "archived":
        c.status, c.archived_at = "archived", now()
        _audit(ctx, "kb.collection.archived", c)
    ctx.db.commit()
    return c


def restore(ctx: TenantContext, collection_id: uuid.UUID) -> KbCollection:
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    if c.status != "active":
        c.status, c.archived_at = "active", None
        _flush_unique(ctx)
        _audit(ctx, "kb.collection.restored", c)
    _commit_unique(ctx)
    return c


def remove(ctx: TenantContext, collection_id: uuid.UUID) -> None:
    """Policy: only an archived, empty collection can be deleted (documents are deleted
    one by one first, so their files and vectors are removed with them)."""
    ctx.require("kb.manage")
    c = get_collection(ctx, collection_id)
    if c.status != "archived":
        raise AppError("Archive the collection before deleting it.", code="kb_collection_active")
    docs = ctx.db.scalar(
        select(func.count())
        .select_from(KbDocument)
        .where(KbDocument.tenant_id == ctx.tenant_id, KbDocument.collection_id == c.id)
    )
    if docs:
        raise AppError(
            "Delete or move this collection's documents first.", code="kb_collection_not_empty"
        )
    _audit(ctx, "kb.collection.deleted", c, name_length=len(c.name))
    ctx.db.delete(c)
    ctx.db.commit()


def listing(ctx: TenantContext, status: str | None) -> list[dict[str, Any]]:
    stmt = visible(ctx, select(KbCollection))
    if status:
        stmt = stmt.where(KbCollection.status == status)
    rows = list(ctx.db.scalars(stmt.order_by(func.lower(KbCollection.name))))
    ids = [c.id for c in rows]
    stats: dict[uuid.UUID, dict[str, Any]] = {
        i: {"documents": 0, "by_status": {}, "last_updated": None} for i in ids
    }
    if ids:
        for cid, st, n, last in ctx.db.execute(
            select(
                KbDocument.collection_id,
                KbDocument.status,
                func.count(),
                func.max(KbDocument.updated_at),
            )
            .where(KbDocument.tenant_id == ctx.tenant_id, KbDocument.collection_id.in_(ids))
            .group_by(KbDocument.collection_id, KbDocument.status)
        ):
            s = stats[cid]
            s["documents"] += n
            s["by_status"][st] = n
            if last and (s["last_updated"] is None or last > s["last_updated"]):
                s["last_updated"] = last
        for cid, n in ctx.db.execute(
            select(KbChunk.collection_id, func.count())
            .join(
                KbDocument,
                (KbDocument.id == KbChunk.document_id)
                & (KbDocument.current_version_id == KbChunk.version_id),
            )
            .where(KbChunk.tenant_id == ctx.tenant_id, KbChunk.collection_id.in_(ids))
            .group_by(KbChunk.collection_id)
        ):
            stats[cid]["chunks"] = n
    return [{"collection": c, **stats[c.id]} for c in rows]
