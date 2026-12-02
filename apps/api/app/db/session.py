"""Engine and session management.

The engine is created lazily so that importing the app never opens a
connection; this keeps /health independent of the database.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    connect_args: dict[str, Any] = {"connect_timeout": settings.database_connect_timeout_s}
    if settings.database_runtime_role:
        # Session-level default role, set at connection start: survives transaction
        # rollbacks and pool reuse, so every query runs as the restricted role.
        connect_args["options"] = f"-c role={settings.database_runtime_role}"
    return create_engine(
        settings.sqlalchemy_url,
        pool_size=settings.database_pool_size,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


# ---------------------------------------------------------------------------
# Row-level security context (ADR-301/302)
#
# The RLS policies read transaction-local settings (`set_config(..., true)`).
# They are re-applied at the start of EVERY transaction of a Session from
# `session.info["rls"]`, so a commit mid-request never drops the context, and
# nothing can leak to the next user of a pooled connection: transaction-local
# settings vanish at COMMIT/ROLLBACK, and every request gets a fresh Session.
# ---------------------------------------------------------------------------

RLS_SETTINGS = {
    "user_id": "app.user_id",
    "tenant_id": "app.tenant_id",
    "invite_token_hash": "app.invite_token_hash",
    "platform_access": "app.platform_access",
}
_APPLY_RLS = text(
    "SELECT set_config('app.user_id', :user_id, true), "
    "set_config('app.tenant_id', :tenant_id, true), "
    "set_config('app.invite_token_hash', :invite_token_hash, true), "
    "set_config('app.platform_access', :platform_access, true)"
)


def _apply_rls(conn: Connection, ctx: dict[str, str]) -> None:
    conn.execute(_APPLY_RLS, {key: ctx.get(key, "") for key in RLS_SETTINGS})


@event.listens_for(Session, "after_begin")
def _rls_after_begin(session: Session, _tx: SessionTransaction, conn: Connection) -> None:
    ctx = session.info.get("rls")
    if ctx:
        _apply_rls(conn, ctx)


def set_rls_context(db: Session, **values: str | None) -> None:
    """Update this Session's RLS context and apply it to the open transaction."""
    unknown = set(values) - set(RLS_SETTINGS)
    if unknown:
        raise ValueError(f"Unknown RLS context keys: {sorted(unknown)}")
    ctx: dict[str, str] = db.info.setdefault("rls", {})
    for key, value in values.items():
        ctx[key] = value or ""
    if db.in_transaction():
        _apply_rls(db.connection(), ctx)


def get_rls_context(db: Session) -> dict[str, str]:
    return dict(db.info.get("rls", {}))


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a request-scoped session."""
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()


@dataclass(frozen=True)
class DatabaseCheck:
    ok: bool
    latency_ms: float | None
    migration_revision: str | None
    error: str | None
    # True when the runtime role is subject to row-level security (not superuser/BYPASSRLS).
    rls_enforced: bool | None = None


def check_database() -> DatabaseCheck:
    """Probe connectivity and current migration revision.

    Returns a safe summary: the error is a classification, never the raw
    driver message (which can contain host names or credentials).
    """
    start = time.perf_counter()
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
            latency = round((time.perf_counter() - start) * 1000, 2)
            revision: str | None
            try:
                revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            except Exception:
                revision = None
            bypass = conn.execute(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).scalar()
        return DatabaseCheck(True, latency, revision, None, rls_enforced=not bypass)
    except Exception as exc:
        return DatabaseCheck(False, None, None, type(exc).__name__)
