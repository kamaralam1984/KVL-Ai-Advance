"""Workspace lifecycle: slugs, creation, settings, archiving, switching, platform status.

Terminology: code and database say **tenant**; the UI says **workspace** (ADR-301).
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.client_info import ClientInfo
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.permissions import TENANT_OWNER_ROLE
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, resolve_tenant_context
from app.db.models import Tenant, TenantMembership, TenantRole, UserSession
from app.db.session import set_rls_context
from app.services.security_events import record_event
from app.services.tenant_audit import record_tenant_event

# ---------------------------------------------------------------------------- slugs (ADR-304)

SLUG_RE: Final = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$")
RESERVED_SLUGS: Final = frozenset(
    {
        "admin",
        "administrator",
        "api",
        "app",
        "apps",
        "assets",
        "auth",
        "account",
        "accounts",
        "billing",
        "blog",
        "dashboard",
        "docs",
        "help",
        "invite",
        "invites",
        "invitation",
        "invitations",
        "kvl",
        "kvl-ai-call",
        "kvlaicall",
        "login",
        "logout",
        "mail",
        "new",
        "null",
        "platform",
        "register",
        "root",
        "security",
        "settings",
        "signup",
        "static",
        "status",
        "support",
        "system",
        "undefined",
        "workspace",
        "workspaces",
        "www",
    }
)
LOCALES: Final = ("en", "en-IN", "en-US", "en-GB", "hi-IN")
BUSINESS_TYPES: Final = (
    "agency",
    "call_center",
    "coaching",
    "education",
    "healthcare",
    "real_estate",
    "retail",
    "saas",
    "services",
    "other",
)
DEFAULT_SETTINGS: Final[dict[str, Any]] = {"timezone": "Asia/Kolkata", "locale": "en-IN"}


class SlugTakenError(AppError):
    status_code = 409
    code = "slug_taken"


@lru_cache
def _timezones() -> frozenset[str]:
    return frozenset(available_timezones())


def valid_timezone(tz: str) -> bool:
    """Canonical IANA names plus legacy aliases browsers still report (e.g. Asia/Calcutta)."""
    if tz in _timezones():
        return True
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}", tz):
        return False
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:48].strip("-")
    return slug if len(slug) >= 3 else (f"{slug}-workspace" if slug else "workspace")


def slug_problem(slug: str) -> str | None:
    if not SLUG_RE.match(slug):
        return (
            "Use 3-48 lowercase letters, numbers or hyphens, "
            "starting and ending with a letter or number."
        )
    if "--" in slug:
        return "Avoid consecutive hyphens."
    if slug in RESERVED_SLUGS:
        return "This address is reserved."
    return None


def slug_available(db: Session, slug: str) -> bool:
    # SECURITY DEFINER function: sees every tenant but returns only a boolean.
    return bool(db.scalar(text("SELECT kvl_tenant_slug_available(:s)"), {"s": slug}))


def suggest_slug(db: Session, name: str) -> str:
    base = slugify(name)
    if slug_problem(base):
        base = "workspace"
    candidate = base
    for n in range(2, 50):
        if not slug_problem(candidate) and slug_available(db, candidate):
            return candidate
        suffix = f"-{n}"
        candidate = f"{base[: 48 - len(suffix)].rstrip('-')}{suffix}"
    return f"{base[:39].rstrip('-')}-{uuid.uuid4().hex[:8]}"


# ---------------------------------------------------------------------------- listing


@dataclass(frozen=True)
class WorkspaceSummary:
    tenant: Tenant
    membership: TenantMembership
    role: TenantRole


def list_workspaces(db: Session, user_id: uuid.UUID) -> list[WorkspaceSummary]:
    """Workspaces where the user has an active membership (archived ones hidden)."""
    rows = db.execute(
        select(TenantMembership, Tenant, TenantRole)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .join(TenantRole, TenantRole.id == TenantMembership.role_id)
        .where(
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
            Tenant.status != "archived",
        )
        .order_by(func.lower(Tenant.name))
    ).all()
    return [WorkspaceSummary(tenant=t, membership=m, role=r) for m, t, r in rows]


def _system_role(db: Session, key: str) -> TenantRole:
    role = db.scalar(
        select(TenantRole).where(TenantRole.key == key, TenantRole.tenant_id.is_(None))
    )
    if role is None:  # pragma: no cover - seeded by migration 0003
        raise RuntimeError(f"System tenant role {key!r} missing")
    return role


# ---------------------------------------------------------------------------- creation


def create_tenant(
    db: Session,
    limiter: RateLimiter,
    principal: Principal,
    *,
    name: str,
    slug: str | None,
    settings: dict[str, Any],
    client: ClientInfo,
) -> Tenant:
    """Create tenant + owner membership + audit event in ONE transaction."""
    limiter.hit("tenant_create_user", str(principal.user.id))
    name = " ".join(name.split())
    slug = (slug or "").strip().lower() or suggest_slug(db, name)
    problem = slug_problem(slug)
    if problem:
        raise AppError(problem, code="invalid_slug", details={"field": "slug"})

    tenant_id = uuid.uuid4()
    now = datetime.now(UTC)
    # RLS: inserts into tenant-owned tables must target the context tenant.
    set_rls_context(db, tenant_id=str(tenant_id))
    tenant = Tenant(
        id=tenant_id,
        name=name,
        slug=slug,
        created_by_user_id=principal.user.id,
        settings={**DEFAULT_SETTINGS, **settings},
    )
    db.add(tenant)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise SlugTakenError(
            "That workspace address is already taken.", details={"field": "slug"}
        ) from None
    owner = _system_role(db, TENANT_OWNER_ROLE)
    membership = TenantMembership(
        tenant_id=tenant_id, user_id=principal.user.id, role_id=owner.id, joined_at=now
    )
    db.add(membership)
    db.flush()
    from app.services.billing.service import (
        start_trial,  # Phase 19: every new workspace starts a trial
    )

    start_trial(db, tenant_id, principal.user.id)
    record_tenant_event(
        db,
        tenant_id,
        "tenant.created",
        actor_user_id=principal.user.id,
        resource_type="tenant",
        resource_id=tenant_id,
        details={"name": name, "slug": slug},
    )
    principal.session.active_tenant_id = tenant_id
    db.commit()
    return tenant


# ---------------------------------------------------------------------------- settings


def update_tenant(ctx: TenantContext, changes: dict[str, Any]) -> Tenant:
    """Apply validated changes (name, slug, timezone, locale, business_type)."""
    db, tenant = ctx.db, ctx.tenant
    changed: dict[str, Any] = {}
    if "name" in changes and changes["name"] is not None:
        name = " ".join(str(changes["name"]).split())
        if name != tenant.name:
            tenant.name = name
            changed["name"] = name
    if "slug" in changes and changes["slug"] is not None:
        slug = str(changes["slug"]).strip().lower()
        if slug != tenant.slug:
            problem = slug_problem(slug)
            if problem:
                raise AppError(problem, code="invalid_slug", details={"field": "slug"})
            changed["slug"] = {"from": tenant.slug, "to": slug}
            tenant.slug = slug
    new_settings = dict(tenant.settings)
    for key in ("timezone", "locale", "business_type"):
        if key in changes and changes[key] != new_settings.get(key):
            if changes[key] is None:
                new_settings.pop(key, None)
            else:
                new_settings[key] = changes[key]
            changed[key] = changes[key]
    if not changed:
        return tenant
    tenant.settings = new_settings
    record_tenant_event(
        db,
        tenant.id,
        "tenant.updated",
        actor_user_id=ctx.user_id,
        resource_type="tenant",
        resource_id=tenant.id,
        details={"changed": changed},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise SlugTakenError(
            "That workspace address is already taken.", details={"field": "slug"}
        ) from None
    return tenant


def archive_tenant(ctx: TenantContext, confirm_slug: str) -> None:
    if confirm_slug.strip().lower() != ctx.tenant.slug:
        raise AppError(
            "Type the workspace address exactly to confirm.", code="confirmation_mismatch"
        )
    tenant = ctx.tenant
    tenant.status = "archived"
    tenant.deleted_at = datetime.now(UTC)
    record_tenant_event(
        ctx.db,
        tenant.id,
        "tenant.archived",
        actor_user_id=ctx.user_id,
        resource_type="tenant",
        resource_id=tenant.id,
    )
    ctx.db.commit()


# ---------------------------------------------------------------------------- switching


def set_active_tenant(principal: Principal, tenant_id: uuid.UUID) -> TenantContext:
    """Server-side switch: only after membership + status validation."""
    ctx = resolve_tenant_context(principal, tenant_id)
    principal.session.active_tenant_id = ctx.tenant_id
    principal.db.commit()
    return ctx


def choose_initial_tenant(db: Session, session: UserSession) -> None:
    """At sign-in: reuse the user's last valid workspace, else their first one."""
    set_rls_context(db, user_id=str(session.user_id), tenant_id=None)
    workspaces = list_workspaces(db, session.user_id)
    active = [w for w in workspaces if w.tenant.status == "active"]
    if not active:
        session.active_tenant_id = None
        return
    previous = db.scalar(
        select(UserSession.active_tenant_id)
        .where(
            UserSession.user_id == session.user_id,
            UserSession.id != session.id,
            UserSession.active_tenant_id.is_not(None),
        )
        .order_by(UserSession.last_seen_at.desc())
        .limit(1)
    )
    ids = {w.tenant.id for w in active}
    session.active_tenant_id = previous if previous in ids else active[0].tenant.id


# ---------------------------------------------------------------------------- platform (operators)


def platform_list_tenants(db: Session) -> list[tuple[Tenant, int]]:
    """Metadata only. Enables the explicit, permission-gated platform RLS clause."""
    set_rls_context(db, platform_access="on")
    member_count = (
        select(func.count())
        .select_from(TenantMembership)
        .where(TenantMembership.tenant_id == Tenant.id, TenantMembership.status == "active")
        .scalar_subquery()
    )
    rows = db.execute(select(Tenant, member_count).order_by(Tenant.created_at.desc())).all()
    set_rls_context(db, platform_access=None)
    return [(t, int(c)) for t, c in rows]


def platform_set_status(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    status: str,
    reason: str,
    actor_user_id: uuid.UUID,
    client: ClientInfo,
) -> Tenant:
    if status not in ("active", "suspended"):
        raise AppError("Unsupported status.", code="invalid_status")
    # Scope this write to the one target tenant (audited); never a blanket bypass.
    set_rls_context(db, tenant_id=str(tenant_id), platform_access=None)
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if tenant is None:
        raise NotFoundError("Workspace not found.", code="tenant_not_found")
    if tenant.status == "archived":
        raise ForbiddenError("Archived workspaces cannot change status.", code="tenant_archived")
    if tenant.status == status:
        return tenant
    tenant.status = status
    tenant.status_reason = reason if status == "suspended" else None
    event = "tenant.suspended" if status == "suspended" else "tenant.reactivated"
    record_tenant_event(
        db,
        tenant.id,
        event,
        actor_user_id=actor_user_id,
        resource_type="tenant",
        resource_id=tenant.id,
        details={"reason": reason, "by": "platform"},
    )
    record_event(
        db,
        "tenant_status_changed",
        "success",
        actor_user_id=actor_user_id,
        client=client,
        details={"tenant_id": str(tenant.id), "status": status, "reason": reason},
    )
    db.commit()
    return tenant
