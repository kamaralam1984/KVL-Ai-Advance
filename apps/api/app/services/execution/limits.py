# ruff: noqa: E501
"""Workspace dialing limits, the workspace emergency stop and platform guardrails
(Phase 14.3 / 14.8). Limits are bounded, versioned and audited; they are never raised
automatically. Platform settings (env) sit above every workspace."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.tenancy import TenantContext
from app.db.models_execution import ExecutionLimits
from app.services.tenant_audit import record_tenant_event

E164: Final = re.compile(r"^\+[1-9]\d{6,14}$")
MAX_SANDBOX_DESTINATIONS: Final = 20
DEFAULTS: Final = {
    "max_concurrent_calls": 2,
    "provider_max_concurrency": 2,
    "dispatch_per_minute": 6,
}
BOUNDS: Final = {"max_concurrent_calls": (1, 50), "provider_max_concurrency": (1, 50),
                 "dispatch_per_minute": (1, 60)}  # fmt: skip


def now() -> datetime:
    return datetime.now(UTC)


def get_row(db: Session, tenant_id: Any) -> ExecutionLimits | None:
    return db.get(ExecutionLimits, tenant_id)


def effective(db: Session, tenant_id: Any) -> dict[str, Any]:
    row = get_row(db, tenant_id)
    s = get_settings()
    data: dict[str, Any] = {k: getattr(row, k) if row else v for k, v in DEFAULTS.items()}
    data.update(
        sandbox_destinations=list(row.sandbox_destinations) if row else [],
        emergency_stop=bool(row and row.emergency_stop),
        emergency_reason=row.emergency_reason if row else None,
        emergency_at=row.emergency_at.isoformat() if row and row.emergency_at else None,
        version=row.version if row else 0,
        platform={
            "enabled": s.dialer_enabled,
            "stopped": s.dialer_platform_stop,
            "max_concurrency": s.dialer_platform_max_concurrency,
        },
    )
    return data


def platform_block() -> str | None:
    s = get_settings()
    if not s.dialer_enabled:
        return "Auto dialing is disabled on this platform (DIALER_ENABLED=false)."
    if s.dialer_platform_stop:
        return "A platform emergency stop is active (DIALER_PLATFORM_STOP)."
    return None


def _row_for_write(ctx: TenantContext) -> ExecutionLimits:
    row = get_row(ctx.db, ctx.tenant_id)
    if row is None:
        row = ExecutionLimits(
            tenant_id=ctx.tenant_id, sandbox_destinations=[], version=0, **DEFAULTS
        )
        ctx.db.add(row)
        ctx.db.flush()
    return row


def save(ctx: TenantContext, changes: dict[str, Any], expected_version: int) -> dict[str, Any]:
    ctx.require("campaigns.execution.limits")
    row = _row_for_write(ctx)
    if expected_version != (row.version or 0):
        raise AppError(
            "Someone else changed the limits. Reload to see them.", code="limits_conflict"
        )
    before = effective(ctx.db, ctx.tenant_id)
    for key, (lo, hi) in BOUNDS.items():
        if key in changes and changes[key] is not None:
            v = int(changes[key])
            if not lo <= v <= hi:
                raise AppError(f"{key} must be between {lo} and {hi}.", code="invalid_limits")
            setattr(row, key, v)
    if changes.get("sandbox_destinations") is not None:
        dest = [str(x).strip() for x in changes["sandbox_destinations"]]
        dest = list(dict.fromkeys(x for x in dest if x))
        if len(dest) > MAX_SANDBOX_DESTINATIONS:
            raise AppError(
                f"At most {MAX_SANDBOX_DESTINATIONS} sandbox destinations.", code="invalid_limits"
            )
        bad = [x for x in dest if not E164.match(x)]
        if bad:
            raise AppError(
                "Sandbox destinations must be E.164 numbers (e.g. +919812345678).",
                code="invalid_limits",
            )
        row.sandbox_destinations = dest
    row.version = (row.version or 0) + 1
    row.updated_by = ctx.user_id
    after = effective(ctx.db, ctx.tenant_id)
    record_tenant_event(
        ctx.db, ctx.tenant_id, "execution.limits_updated", actor_user_id=ctx.user_id,
        resource_type="execution_limits",
        details={k: {"before": before[k], "after": after[k]} for k in (*DEFAULTS, "sandbox_destinations")
                 if before[k] != after[k] and k != "sandbox_destinations"}
        | ({"sandbox_destinations": {"count": len(after["sandbox_destinations"])}}
           if before["sandbox_destinations"] != after["sandbox_destinations"] else {}),
    )  # fmt: skip
    ctx.db.commit()
    return after


def set_emergency(ctx: TenantContext, active: bool, reason: str | None) -> ExecutionLimits:
    row = _row_for_write(ctx)
    row.emergency_stop = active
    row.emergency_reason = ((reason or "").strip()[:300] or None) if active else None
    row.emergency_by = ctx.user_id if active else None
    row.emergency_at = now() if active else None
    row.version = (row.version or 0) + 1
    return row
