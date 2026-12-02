# ruff: noqa: E501
"""/api/v1/auth/mfa/* — two-step sign-in (Phase 20, ADR-2001)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import _dispatch, _me, get_limiter
from app.core.auth import (
    Principal,
    enforce_trusted_origin,
    get_optional_principal,
    get_principal,
    require_csrf,
    set_session_cookies,
)
from app.core.client_info import ClientInfo, get_client_info
from app.core.rate_limit import RateLimiter
from app.db.session import get_db
from app.schemas.auth import MeResponse
from app.services import auth_service
from app.services import mfa as svc

router = APIRouter(
    prefix="/auth/mfa", tags=["auth"], dependencies=[Depends(enforce_trusted_origin)]
)

Code = Annotated[str, Field(min_length=6, max_length=20)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CodeIn(_Strict):
    code: Code


class ChallengeIn(_Strict):
    challenge: Annotated[str, Field(min_length=20, max_length=200)]
    code: Code


@router.get("")
def status(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
    return svc.status(principal.db, principal.user, principal.session)


@router.post("/enroll")
def enroll(
    principal: Principal = Depends(require_csrf), limiter: RateLimiter = Depends(get_limiter)
) -> dict[str, str]:
    limiter.hit("mfa_user", str(principal.user.id))
    return svc.begin_enrollment(principal.db, principal.user)


@router.post("/enroll/confirm")
def confirm(body: CodeIn, principal: Principal = Depends(require_csrf), limiter: RateLimiter = Depends(get_limiter),
            client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("mfa_user", str(principal.user.id))
    codes = svc.confirm_enrollment(
        principal.db, principal.user, principal.session, body.code, client
    )
    return {
        "recovery_codes": codes,
        "status": svc.status(principal.db, principal.user, principal.session),
    }


@router.post("/disable")
def disable(body: CodeIn, principal: Principal = Depends(require_csrf), limiter: RateLimiter = Depends(get_limiter),
            client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("mfa_user", str(principal.user.id))
    svc.disable(principal.db, principal.user, body.code, client)
    return svc.status(principal.db, principal.user, principal.session)


@router.post("/recovery-codes")
def recovery_codes(body: CodeIn, principal: Principal = Depends(require_csrf), limiter: RateLimiter = Depends(get_limiter),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, list[str]]:  # fmt: skip
    limiter.hit("mfa_user", str(principal.user.id))
    return {
        "recovery_codes": svc.regenerate_recovery_codes(
            principal.db, principal.user, body.code, client
        )
    }


@router.post("/step-up")
def step_up(body: CodeIn, principal: Principal = Depends(require_csrf), limiter: RateLimiter = Depends(get_limiter),
            client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    limiter.hit("mfa_user", str(principal.user.id))
    svc.step_up(principal.db, principal.user, principal.session, body.code, client)
    return svc.status(principal.db, principal.user, principal.session)


@router.post("/verify", response_model=MeResponse)
def verify(body: ChallengeIn, response: Response, background: BackgroundTasks, db: Session = Depends(get_db),
           limiter: RateLimiter = Depends(get_limiter), client: ClientInfo = Depends(get_client_info),
           existing: Principal | None = Depends(get_optional_principal)) -> MeResponse:  # fmt: skip
    """Second step of sign-in: no session exists yet, the challenge proves the password step."""
    user, issued, outbox = auth_service.complete_mfa_login(
        db,
        limiter,
        challenge=body.challenge,
        code=body.code,
        client=client,
        replaced_session=existing.session if existing else None,
    )
    set_session_cookies(response, issued)
    _dispatch(background, outbox)
    return _me(Principal(user=user, session=issued.session, db=db))
