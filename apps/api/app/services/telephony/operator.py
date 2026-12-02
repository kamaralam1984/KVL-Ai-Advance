"""Operator-only helpers for cross-tenant maintenance jobs (CLI / cron).

Tenant tables are RLS-protected, so maintenance never runs "across" tenants in one
query: it lists tenant IDs with platform access, then works inside each tenant's
context in turn.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import set_rls_context


def tenant_ids(db: Session) -> list[uuid.UUID]:
    set_rls_context(db, platform_access="on")
    ids = [row[0] for row in db.execute(text("SELECT id FROM tenants ORDER BY id")).all()]
    db.rollback()
    set_rls_context(db, platform_access="")
    return ids
