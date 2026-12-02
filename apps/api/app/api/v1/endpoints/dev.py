"""/api/v1/auth/dev-login — development-only automatic sign-in.

Enabled only when DEV_AUTO_LOGIN=true, which the settings validator refuses in
staging/production. Signs the browser in as a fixed local user that owns its own
workspace, so the UI can be explored before the real sign-in flow is used.
Returns 404 when disabled so the route is indistinguishable from a missing one.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_optional_principal, set_session_cookies
from app.core.client_info import ClientInfo, get_client_info
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.rate_limit import RateLimiter
from app.core.security import hash_password
from app.db.models import User
from app.db.session import get_db, set_rls_context
from app.services import auth_service, authorization, tenant_service
from app.services.security_events import record_event

router = APIRouter(prefix="/auth", tags=["dev"], include_in_schema=False)

DEV_NAME = "Local Developer"
DEFAULT_NEXT = "/control-center"


def _safe_next(raw: str | None) -> str:
    if not raw or not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return DEFAULT_NEXT
    if raw.split("?")[0].startswith(("/login", "/register", "/api/")):
        return DEFAULT_NEXT
    return raw


def _ensure_user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        # Random unusable password: this account is only reachable through dev-login.
        user = User(
            email=email,
            full_name=DEV_NAME,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            email_verified_at=auth_service.utcnow(),
        )
        db.add(user)
        db.flush()
    elif user.email_verified_at is None:
        user.email_verified_at = auth_service.utcnow()
    return user


@router.get("/dev-login")
def dev_login(
    next: str | None = Query(default=None, max_length=512),
    db: Session = Depends(get_db),
    client: ClientInfo = Depends(get_client_info),
    existing: Principal | None = Depends(get_optional_principal),
) -> RedirectResponse:
    if not get_settings().dev_auto_login or get_settings().is_production_like:
        raise NotFoundError("Not found.")
    target = _safe_next(next)
    if existing is not None:
        return RedirectResponse(target, status_code=303)

    user = _ensure_user(db, auth_service.normalize_email(get_settings().dev_auto_login_email))
    if "platform_owner" not in authorization.user_role_names(db, user.id):
        authorization.assign_role(
            db,
            target_user_id=user.id,
            role_name="platform_owner",
            actor_id=None,
            actor_perms=None,
            client=None,
        )
    issued = auth_service.issue_session(db, user, client)
    set_rls_context(db, user_id=str(user.id), tenant_id=None)
    if not tenant_service.list_workspaces(db, user.id):
        bind = db.get_bind()
        tenant_service.create_tenant(
            db,
            RateLimiter(getattr(bind, "engine", bind)),  # type: ignore[arg-type]
            Principal(user=user, session=issued.session, db=db),
            name=f"{user.full_name} Workspace",
            slug=None,
            settings={},
            client=client,
        )
    else:
        tenant_service.choose_initial_tenant(db, issued.session)
    user.last_login_at = auth_service.utcnow()
    record_event(
        db,
        "login",
        "success",
        user_id=user.id,
        client=client,
        details={"session_id": str(issued.session.id), "method": "dev_auto_login"},
    )
    db.commit()
    response = RedirectResponse(target, status_code=303)
    set_session_cookies(response, issued)
    return response
