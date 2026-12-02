"""Workspace (tenant) API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.services.tenant_service import valid_timezone

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)
]
Slug = Annotated[
    str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=48)
]
Locale = Literal["en", "en-IN", "en-US", "en-GB", "hi-IN"]
BusinessType = Literal[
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
]
RoleKey = Literal["owner", "admin", "manager", "agent", "viewer"]
Token = Annotated[str, Field(min_length=16, max_length=256, pattern=r"^[A-Za-z0-9_-]+$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _tz(v: str | None) -> str | None:
    if v is not None and not valid_timezone(v):
        raise ValueError("Unknown time zone")
    return v


class TenantCreateRequest(_Strict):
    name: WorkspaceName
    slug: Slug | None = None
    timezone: str | None = None
    locale: Locale | None = None
    business_type: BusinessType | None = None

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, v: str | None) -> str | None:
        return _tz(v)

    def settings(self) -> dict[str, Any]:
        return {
            k: v
            for k, v in (
                ("timezone", self.timezone),
                ("locale", self.locale),
                ("business_type", self.business_type),
            )
            if v is not None
        }


class TenantUpdateRequest(_Strict):
    name: WorkspaceName | None = None
    slug: Slug | None = None
    timezone: str | None = None
    locale: Locale | None = None
    business_type: BusinessType | None = None

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, v: str | None) -> str | None:
        return _tz(v)


class ArchiveRequest(_Strict):
    confirm_slug: Annotated[str, Field(min_length=1, max_length=48)]


class ActiveTenantRequest(_Strict):
    tenant_id: uuid.UUID


class TenantSettingsOut(BaseModel):
    timezone: str | None = None
    locale: str | None = None
    business_type: str | None = None


class TenantSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    role: str
    role_name: str
    active: bool


class TenantListResponse(BaseModel):
    tenants: list[TenantSummaryOut]


class TenantDetailOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    role: str
    role_name: str
    permissions: list[str]
    # Present only with tenant.settings.read.
    settings: TenantSettingsOut | None


class SlugCheckResponse(BaseModel):
    slug: str
    available: bool
    reason: str | None = None


class MemberOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str
    role_name: str
    status: str
    joined_at: datetime | None
    is_you: bool


class MemberListResponse(BaseModel):
    members: list[MemberOut]


class MemberUpdateRequest(_Strict):
    role: RoleKey | None = None
    status: Literal["active", "suspended"] | None = None


class TransferOwnershipRequest(_Strict):
    membership_id: uuid.UUID


class TenantRoleOut(BaseModel):
    key: str
    name: str
    description: str
    permissions: list[str]


class TenantRoleListResponse(BaseModel):
    roles: list[TenantRoleOut]


class InvitationCreateRequest(_Strict):
    email: Annotated[EmailStr, Field(max_length=320)]
    role: RoleKey


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    role_name: str
    status: str
    expires_at: datetime
    expired: bool
    invited_by: str | None
    created_at: datetime


class InvitationListResponse(BaseModel):
    invitations: list[InvitationOut]


class InvitationTokenRequest(_Strict):
    token: Token


class InvitationPreviewOut(BaseModel):
    workspace_name: str
    role_name: str
    invited_by: str | None
    email_hint: str
    expires_at: datetime


class TenantAuditEventOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    event_type: str
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    resource_type: str | None
    resource_id: uuid.UUID | None
    details: dict[str, Any]


class TenantAuditListResponse(BaseModel):
    events: list[TenantAuditEventOut]
    next_before: datetime | None


class StatusReasonRequest(_Strict):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]


class PlatformTenantOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    status_reason: str | None
    member_count: int
    created_at: datetime


class PlatformTenantListResponse(BaseModel):
    tenants: list[PlatformTenantOut]
