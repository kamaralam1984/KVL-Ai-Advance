"""Collection access rules (ADR-901, spec §3.3, §3.13).

- `kb.manage` holders see and manage every collection in the workspace.
- `kb.view` holders see collections open to all members, plus restricted ones they
  are listed on. Everything else behaves as if it did not exist (404, never 403), so
  restricted collection names are not revealed.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select, exists, or_, select

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.db.models_kb import KbCollection, KbCollectionMember


def visible(ctx: TenantContext, stmt: Select[Any]) -> Select[Any]:
    """Restrict a statement that selects from kb_collections to what the user may see."""
    stmt = stmt.where(KbCollection.tenant_id == ctx.tenant_id)
    if ctx.can("kb.manage"):
        return stmt
    member = exists().where(
        KbCollectionMember.tenant_id == ctx.tenant_id,
        KbCollectionMember.collection_id == KbCollection.id,
        KbCollectionMember.user_id == ctx.user_id,
    )
    return stmt.where(or_(KbCollection.access == "all_members", member))


def visible_collection_ids(ctx: TenantContext, *, active_only: bool = True) -> list[uuid.UUID]:
    stmt = visible(ctx, select(KbCollection.id))
    if active_only:
        stmt = stmt.where(KbCollection.status == "active")
    return list(ctx.db.scalars(stmt))


def get_collection(ctx: TenantContext, collection_id: uuid.UUID) -> KbCollection:
    row: KbCollection | None = ctx.db.scalar(
        visible(ctx, select(KbCollection)).where(KbCollection.id == collection_id)
    )
    if row is None:
        raise NotFoundError("Collection not found.", code="kb_collection_not_found")
    return row
