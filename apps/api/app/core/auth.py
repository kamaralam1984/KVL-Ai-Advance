"""Authentication & authorization dependencies (ADR-202 / ADR-204).

Session model: an opaque random token in an HttpOnly cookie; the database keeps
only its SHA-256 hash. State-changing requests made with the session cookie must
also send `X-CSRF-Token`, whose hash is bound to the same session, and unsafe
requests from a browser must come from an allow-listed Origin.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import tokens_match
from app.db.models import User, UserSession
from app.db.session import get_db, set_rls_context
from app.services import auth_service
from app.services.authorization import has_permission, user_permissions, user_role_names

logger = logging.getLogger("kvl.security")

CSRF_HEADER = "x-csrf-token"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class CookieNames:
    session: str
    csrf: str


def cookie_names(settings: Settings) -> CookieNames:
    # The __Host- prefix (Secure, Path=/, no Domain) blocks subdomain cookie injection.
    prefix = "__Host-" if settings.session_cookie_secure else ""
    return CookieNames(session=f"{prefix}kvl_session", csrf=f"{prefix}kvl_csrf")


def set_session_cookies(response: Response, issued: auth_service.IssuedSession) -> None:
    settings = get_settings()
    names = cookie_names(settings)
    max_age = settings.session_absolute_lifetime_hours * 3600
    common = {
        "max_age": max_age,
        "path": "/",
        "secure": settings.session_cookie_secure,
        "samesite": "lax",
    }
    response.set_cookie(names.session, issued.token, httponly=True, **common)  # type: ignore[arg-type]
    # Readable by the web app's JS so it can echo the value in X-CSRF-Token.
    response.set_cookie(names.csrf, issued.csrf_token, httponly=False, **common)  # type: ignore[arg-type]


def clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    names = cookie_names(settings)
    for name, http_only in ((names.session, True), (names.csrf, False)):
        response.delete_cookie(
            name,
            path="/",
            secure=settings.session_cookie_secure,
            httponly=http_only,
            samesite="lax",
        )


@dataclass
class Principal:
    user: User
    session: UserSession
    db: Session = field(repr=False)
    _permissions: frozenset[str] | None = field(default=None, repr=False)

    @property
    def permissions(self) -> frozenset[str]:
        if self._permissions is None:
            self._permissions = user_permissions(self.db, self.user.id)
        return self._permissions

    @property
    def roles(self) -> list[str]:
        return user_role_names(self.db, self.user.id)


def enforce_trusted_origin(request: Request) -> None:
    """Reject cross-site browser requests to state-changing endpoints (login CSRF etc.).

    Non-browser clients send neither Origin nor Sec-Fetch-Site and are allowed;
    they cannot ride a victim's cookies.
    """
    if request.method in _SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is not None:
        if origin.rstrip("/") not in get_settings().cors_origins:
            logger.warning("origin_rejected", extra={"path": request.url.path})
            raise ForbiddenError("Request origin is not allowed.", code="origin_not_allowed")
    elif request.headers.get("sec-fetch-site") == "cross-site":
        raise ForbiddenError("Cross-site request blocked.", code="origin_not_allowed")


def get_optional_principal(request: Request, db: Session = Depends(get_db)) -> Principal | None:
    token = request.cookies.get(cookie_names(get_settings()).session)
    request.state.session_cookie_present = bool(token)
    if not token:
        return None
    found = auth_service.validate_session(db, token)
    if found is None:
        return None
    session, user = found
    # Identity for row-level security (e.g. "my memberships" across workspaces).
    set_rls_context(db, user_id=str(user.id))
    return Principal(user=user, session=session, db=db)


def get_principal(
    request: Request, principal: Principal | None = Depends(get_optional_principal)
) -> Principal:
    if principal is None:
        if getattr(request.state, "session_cookie_present", False):
            raise UnauthorizedError(
                "Your session has expired. Please sign in again.", code="session_expired"
            )
        raise UnauthorizedError("Sign in to continue.")
    return principal


def require_csrf(request: Request, principal: Principal = Depends(get_principal)) -> Principal:
    supplied = request.headers.get(CSRF_HEADER)
    if not supplied or not tokens_match(supplied, principal.session.csrf_token_hash):
        logger.warning("csrf_rejected", extra={"path": request.url.path})
        raise ForbiddenError(
            "Security check failed. Refresh the page and try again.", code="csrf_failed"
        )
    return principal


def require_permission(permission: str, *, write: bool = False) -> Callable[..., Principal]:
    """Dependency factory: authenticated + permission (+ CSRF for writes). Deny by default."""
    base = require_csrf if write else get_principal

    def dependency(principal: Principal = Depends(base)) -> Principal:
        if not has_permission(principal.permissions, permission):
            logger.warning(
                "authorization_denied",
                extra={"permission": permission, "user_id": str(principal.user.id)},
            )
            raise ForbiddenError("You do not have permission to perform this action.")
        # Phase 20 (ADR-2001): every platform permission needs an MFA-verified session.
        if get_settings().mfa_required_for_platform and principal.session.mfa_verified_at is None:
            raise ForbiddenError(
                "Platform tools need two-step verification. Verify your authenticator code in "
                "Account security first.",
                code="mfa_required_for_platform",
            )
        return principal

    return dependency
