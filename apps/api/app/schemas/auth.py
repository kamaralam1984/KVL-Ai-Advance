"""Authentication, session, authorization and security-event API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.core.security import PASSWORD_MAX_LENGTH

Email = Annotated[EmailStr, Field(max_length=320)]
# Policy (length, common passwords, personal info) is enforced server-side in the
# service layer so all flows share one implementation; here we only bound size.
Password = Annotated[str, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Token = Annotated[str, Field(min_length=16, max_length=256, pattern=r"^[A-Za-z0-9_-]+$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(_Strict):
    full_name: FullName
    email: Email
    password: Password


class LoginRequest(_Strict):
    email: Email
    password: Password


class EmailRequest(_Strict):
    email: Email


class TokenRequest(_Strict):
    token: Token


class PasswordResetCompleteRequest(_Strict):
    token: Token
    new_password: Password


class PasswordChangeRequest(_Strict):
    current_password: Password
    new_password: Password


class AcceptedResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
    message: str


class StatusResponse(BaseModel):
    status: Literal["ok"] = "ok"
    message: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    email_verified: bool
    created_at: datetime


class CurrentSessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    idle_expires_at: datetime


class MfaStatus(BaseModel):
    """MFA is deferred (ADR-201). Reported honestly so the UI never implies it exists."""

    available: Literal[False] = False
    enabled: Literal[False] = False


class ActiveTenantOut(BaseModel):
    """The session's active workspace and the caller's rights in it (re-validated)."""

    id: uuid.UUID
    name: str
    slug: str
    status: str
    role: str
    role_name: str
    permissions: list[str]


class MeResponse(BaseModel):
    user: UserOut
    # Platform (operator) roles/permissions — never workspace rights.
    roles: list[str]
    permissions: list[str]
    session: CurrentSessionOut
    active_tenant: ActiveTenantOut | None = None
    mfa: MfaStatus = MfaStatus()


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_address: str | None
    device: str
    current: bool


class SessionListResponse(BaseModel):
    sessions: list[SessionOut]


class RevokeAllResponse(BaseModel):
    revoked: int


class SecurityEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    event_type: str
    outcome: str
    user_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    ip_address: str | None
    device: str
    details: dict[str, Any]


class SecurityEventListResponse(BaseModel):
    events: list[SecurityEventOut]
    next_before: datetime | None


class RoleOut(BaseModel):
    name: str
    description: str
    permissions: list[str]


class RoleListResponse(BaseModel):
    roles: list[RoleOut]


class RoleAssignRequest(_Strict):
    role: Annotated[str, Field(min_length=1, max_length=64)]


class UserRolesResponse(BaseModel):
    user_id: uuid.UUID
    roles: list[str]
    changed: bool
