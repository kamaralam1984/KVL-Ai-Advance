"""/api/v1/auth — registration, verification, login/logout, recovery, sessions."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    Principal,
    clear_session_cookies,
    enforce_trusted_origin,
    get_optional_principal,
    get_principal,
    require_csrf,
    set_session_cookies,
)
from app.core.client_info import ClientInfo, get_client_info
from app.core.errors import NotFoundError
from app.core.rate_limit import RateLimiter
from app.db.models import SecurityEvent, UserSession
from app.db.session import get_db
from app.schemas.auth import (
    AcceptedResponse,
    ActiveTenantOut,
    CurrentSessionOut,
    EmailRequest,
    LoginRequest,
    MeResponse,
    PasswordChangeRequest,
    PasswordResetCompleteRequest,
    RegisterRequest,
    RevokeAllResponse,
    SecurityEventListResponse,
    SecurityEventOut,
    SessionListResponse,
    SessionOut,
    StatusResponse,
    TokenRequest,
    UserOut,
)
from app.services import auth_service
from app.services.auth_service import Outbox
from app.services.email import send_email
from app.services.security_events import record_event
from app.services.user_agent import describe_user_agent

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(enforce_trusted_origin)])

REGISTER_MESSAGE = (
    "If this email can be used, we have sent a confirmation link. "
    "Check your inbox to activate your account."
)
RESEND_MESSAGE = "If this account needs confirmation, a new link is on its way."
RESET_MESSAGE = "If an account exists for this email, we have sent password reset instructions."


def get_limiter(db: Session = Depends(get_db)) -> RateLimiter:
    bind = db.get_bind()
    engine = getattr(bind, "engine", bind)
    return RateLimiter(engine)  # type: ignore[arg-type]


def _dispatch(background: BackgroundTasks, outbox: Outbox) -> None:
    for msg, user_id in outbox.items:
        background.add_task(send_email, msg, str(user_id))


def _me(principal: Principal) -> MeResponse:
    from app.core.tenancy import active_tenant_context  # local: avoids import cycle

    user, session = principal.user, principal.session
    ctx = active_tenant_context(principal)
    active = (
        ActiveTenantOut(
            id=ctx.tenant.id,
            name=ctx.tenant.name,
            slug=ctx.tenant.slug,
            status=ctx.tenant.status,
            role=ctx.role.key,
            role_name=ctx.role.name,
            # A suspended workspace grants nothing until reactivated.
            permissions=sorted(ctx.permissions) if ctx.tenant.status == "active" else [],
        )
        if ctx is not None
        else None
    )
    return MeResponse(
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            email_verified=user.email_verified_at is not None,
            created_at=user.created_at,
        ),
        roles=principal.roles,
        permissions=sorted(principal.permissions),
        session=CurrentSessionOut(
            id=session.id,
            created_at=session.created_at,
            expires_at=session.expires_at,
            idle_expires_at=auth_service.idle_expires_at(session),
        ),
        active_tenant=active,
    )


@router.post("/register", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED)
def register(
    body: RegisterRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> AcceptedResponse:
    outbox = auth_service.register(
        db,
        limiter,
        email=body.email,
        full_name=body.full_name,
        password=body.password,
        client=client,
    )
    _dispatch(background, outbox)
    return AcceptedResponse(message=REGISTER_MESSAGE)


@router.post("/verify-email", response_model=StatusResponse)
def verify_email(
    body: TokenRequest,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> StatusResponse:
    auth_service.verify_email(db, limiter, token=body.token, client=client)
    return StatusResponse(message="Your email address is confirmed. You can now sign in.")


@router.post(
    "/resend-verification", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED
)
def resend_verification(
    body: EmailRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> AcceptedResponse:
    _dispatch(
        background, auth_service.resend_verification(db, limiter, email=body.email, client=client)
    )
    return AcceptedResponse(message=RESEND_MESSAGE)


@router.post("/login", response_model=MeResponse)
def login(
    body: LoginRequest,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
    existing: Principal | None = Depends(get_optional_principal),
) -> MeResponse:
    user, issued, outbox = auth_service.login(
        db,
        limiter,
        email=body.email,
        password=body.password,
        client=client,
        replaced_session=existing.session if existing else None,
    )
    set_session_cookies(response, issued)
    _dispatch(background, outbox)
    return _me(Principal(user=user, session=issued.session, db=db))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    principal: Principal | None = Depends(get_optional_principal),
    client: ClientInfo = Depends(get_client_info),
) -> Response:
    """Revokes the current session. Idempotent: with no valid session it only clears cookies."""
    if principal is not None:
        require_csrf(request, principal)
        auth_service.logout(db, principal.session, client)
    response.status_code = status.HTTP_204_NO_CONTENT
    clear_session_cookies(response)
    return response


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(get_principal)) -> MeResponse:
    return _me(principal)


@router.post(
    "/password-reset/request", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED
)
def password_reset_request(
    body: EmailRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> AcceptedResponse:
    _dispatch(
        background,
        auth_service.request_password_reset(db, limiter, email=body.email, client=client),
    )
    return AcceptedResponse(message=RESET_MESSAGE)


@router.post("/password-reset/complete", response_model=StatusResponse)
def password_reset_complete(
    body: PasswordResetCompleteRequest,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> StatusResponse:
    outbox = auth_service.complete_password_reset(
        db, limiter, token=body.token, new_password=body.new_password, client=client
    )
    clear_session_cookies(response)
    _dispatch(background, outbox)
    return StatusResponse(message="Your password has been reset. Sign in with your new password.")


@router.post("/password/change", response_model=MeResponse)
def password_change(
    body: PasswordChangeRequest,
    response: Response,
    background: BackgroundTasks,
    principal: Principal = Depends(require_csrf),
    limiter: RateLimiter = Depends(get_limiter),
    client: ClientInfo = Depends(get_client_info),
) -> MeResponse:
    issued, outbox = auth_service.change_password(
        principal.db,
        limiter,
        user=principal.user,
        session=principal.session,
        current_password=body.current_password,
        new_password=body.new_password,
        client=client,
    )
    set_session_cookies(response, issued)
    _dispatch(background, outbox)
    return _me(Principal(user=principal.user, session=issued.session, db=principal.db))


# ---------------------------------------------------------------------------
# Own sessions and activity
# ---------------------------------------------------------------------------


@router.get("/sessions", response_model=SessionListResponse)
def list_sessions(principal: Principal = Depends(get_principal)) -> SessionListResponse:
    sessions = auth_service.active_sessions(principal.db, principal.user.id)
    return SessionListResponse(
        sessions=[
            SessionOut(
                id=s.id,
                created_at=s.created_at,
                last_seen_at=s.last_seen_at,
                expires_at=s.expires_at,
                ip_address=s.ip_address,
                device=describe_user_agent(s.user_agent),
                current=s.id == principal.session.id,
            )
            for s in sessions
        ]
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: uuid.UUID,
    response: Response,
    principal: Principal = Depends(require_csrf),
    client: ClientInfo = Depends(get_client_info),
) -> Response:
    db = principal.db
    target = db.get(UserSession, session_id)
    # Another user's session is reported as not found (no cross-account probing).
    if target is None or target.user_id != principal.user.id or target.revoked_at is not None:
        raise NotFoundError("Session not found.")
    auth_service.revoke_session(db, target, "user_revoked")
    record_event(
        db,
        "session_revoked",
        "success",
        user_id=principal.user.id,
        client=client,
        details={"session_id": str(target.id), "current": target.id == principal.session.id},
    )
    db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    if target.id == principal.session.id:
        clear_session_cookies(response)
    return response


@router.post("/sessions/revoke-all", response_model=RevokeAllResponse)
def revoke_other_sessions(
    principal: Principal = Depends(require_csrf), client: ClientInfo = Depends(get_client_info)
) -> RevokeAllResponse:
    db = principal.db
    count = auth_service.revoke_user_sessions(
        db, principal.user.id, "user_revoked_all", keep_session_id=principal.session.id
    )
    record_event(
        db,
        "sessions_revoked_all",
        "success",
        user_id=principal.user.id,
        client=client,
        details={"revoked": count, "scope": "others"},
    )
    db.commit()
    return RevokeAllResponse(revoked=count)


@router.get("/activity", response_model=SecurityEventListResponse)
def my_activity(principal: Principal = Depends(get_principal)) -> SecurityEventListResponse:
    rows = principal.db.scalars(
        select(SecurityEvent)
        .where(SecurityEvent.user_id == principal.user.id)
        .order_by(SecurityEvent.created_at.desc())
        .limit(20)
    ).all()
    return SecurityEventListResponse(events=[to_event_out(e) for e in rows], next_before=None)


def to_event_out(e: SecurityEvent) -> SecurityEventOut:
    return SecurityEventOut(
        id=e.id,
        created_at=e.created_at,
        event_type=e.event_type,
        outcome=e.outcome,
        user_id=e.user_id,
        actor_user_id=e.actor_user_id,
        ip_address=e.ip_address,
        device=describe_user_agent(e.user_agent),
        details=e.details,
    )
