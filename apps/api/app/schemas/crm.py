"""CRM API contracts (Phase 5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

LeadStatus = Literal[
    "new",
    "contacted",
    "interested",
    "follow_up",
    "qualified",
    "appointment_pending",
    "converted",
    "not_interested",
]
LeadSource = Literal["manual", "import", "website", "referral", "event", "partner", "other"]
Priority = Literal["low", "normal", "high"]
Short = Annotated[str, Field(max_length=300)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Address(_Strict):
    line1: str | None = Field(default=None, max_length=120)
    line2: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)


class LeadWrite(_Strict):
    first_name: Short | None = None
    last_name: Short | None = None
    display_name: Short | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    email: Annotated[str, Field(max_length=320)] | None = None
    company_name: Short | None = None
    job_title: Short | None = None
    website: Short | None = None
    address: Address | None = None
    source: LeadSource | None = None
    source_detail: Short | None = None
    preferred_language: Annotated[str, Field(max_length=16)] | None = None
    status: LeadStatus | None = None
    priority: Priority | None = None
    assigned_user_id: uuid.UUID | None = None
    next_action_at: datetime | None = None
    next_action_note: Short | None = None
    do_not_contact: bool | None = None
    dnc_reason: Short | None = None
    custom_fields: dict[str, Any] | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)


class DncRequest(_Strict):
    do_not_contact: bool
    reason: Annotated[str, Field(min_length=3, max_length=200)]


class ConsentRequest(_Strict):
    status: Literal["unknown", "granted", "denied", "withdrawn"]
    source: Annotated[str, Field(max_length=200)] | None = None
    scope: Annotated[str, Field(max_length=100)] | None = None
    at: datetime | None = None


class TagIdsRequest(_Strict):
    tag_ids: list[uuid.UUID] = Field(max_length=50)


class NoteRequest(_Strict):
    body: Annotated[str, Field(min_length=1, max_length=5000)]


class TagOut(BaseModel):
    id: uuid.UUID
    name: str
    color_key: str


class TagWithUsage(TagOut):
    lead_count: int


class LeadOut(BaseModel):
    id: uuid.UUID
    name: str
    first_name: str | None
    last_name: str | None
    display_name: str | None
    phone: str | None
    email: str | None
    contact_masked: bool
    company_name: str | None
    job_title: str | None
    website: str | None
    address: dict[str, Any]
    source: str
    source_detail: str | None
    preferred_language: str | None
    status: str
    priority: str | None
    assigned_user_id: uuid.UUID | None
    assigned_user_name: str | None
    consent_status: str
    consent_source: str | None
    consent_scope: str | None
    consent_at: datetime | None
    do_not_contact: bool
    dnc_reason: str | None
    dnc_at: datetime | None
    contact_eligibility: str
    next_action_at: datetime | None
    next_action_note: str | None
    tags: list[TagOut]
    custom_fields: dict[str, Any] | None = None
    last_activity_at: datetime | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    can_edit: bool


class LeadListResponse(BaseModel):
    items: list[LeadOut]
    total: int
    page: int
    page_size: int


class NoteOut(BaseModel):
    id: uuid.UUID
    body: str
    author_user_id: uuid.UUID | None
    author_name: str | None
    created_at: datetime
    can_delete: bool


class ActivityOut(BaseModel):
    id: uuid.UUID
    event_type: str
    actor_name: str | None
    details: dict[str, Any]
    created_at: datetime


class ActivityListResponse(BaseModel):
    items: list[ActivityOut]
    next_before: datetime | None


class LeadFilterIn(_Strict):
    q: str | None = Field(default=None, max_length=100)
    status: list[LeadStatus] = []
    assigned: str | None = None
    source: list[LeadSource] = []
    tag_ids: list[uuid.UUID] = []
    language: str | None = None
    eligibility: list[Literal["eligible", "restricted", "unknown"]] = []
    dnc: bool | None = None
    archived: Literal["active", "archived", "all"] = "active"


class BulkRequest(_Strict):
    action: Literal["assign", "status", "add_tags", "remove_tags", "archive", "restore", "set_dnc"]
    lead_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    filter: LeadFilterIn | None = None
    params: dict[str, Any] = {}


class BulkResponse(BaseModel):
    matched: int
    succeeded: int
    failed: list[dict[str, str]]


class ExportRequest(_Strict):
    lead_ids: list[uuid.UUID] | None = Field(default=None, max_length=5000)
    filter: LeadFilterIn | None = None


class TagWrite(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=50)]
    color_key: Literal["slate", "blue", "teal", "green", "amber", "red", "violet", "pink"] = "slate"


class TagPatch(_Strict):
    name: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    color_key: (
        Literal["slate", "blue", "teal", "green", "amber", "red", "violet", "pink"] | None
    ) = None


class FieldWrite(_Strict):
    field_key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    field_type: Literal["text", "number", "date", "boolean", "select", "multi_select"]
    options: list[Annotated[str, Field(max_length=80)]] = Field(default=[], max_length=50)
    required: bool = False


class FieldPatch(_Strict):
    label: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    options: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=50)
    required: bool | None = None
    position: int | None = Field(default=None, ge=0, le=1000)


class FieldOut(BaseModel):
    id: uuid.UUID
    field_key: str
    label: str
    field_type: str
    options: list[str]
    required: bool
    position: int


class AssigneeOut(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str


class OverviewOut(BaseModel):
    total: int
    by_status: dict[str, int]
    unassigned: int
    assigned_to_me: int
    do_not_contact: int
    eligible: int
    follow_ups_due: int
    new_last_7_days: int
    archived: int


class ImportJobOut(BaseModel):
    id: uuid.UUID
    file_name: str
    file_type: str
    status: str
    headers: list[str]
    sample: list[list[str]]
    suggested_mapping: dict[str, str]
    mapping: dict[str, str] | None
    duplicate_policy: str | None
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    created_rows: int
    updated_rows: int
    skipped_rows: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    targets: dict[str, str]


class ImportListResponse(BaseModel):
    imports: list[ImportJobOut]


class MappingRequest(_Strict):
    mapping: dict[str, str]


class RunRequest(_Strict):
    mapping: dict[str, str]
    duplicate_policy: Literal["skip", "update", "create"] = "skip"


class PreviewRowError(BaseModel):
    row_number: int
    field: str
    message: str


class PreviewDuplicate(BaseModel):
    row_number: int
    matched_lead_id: uuid.UUID | None
    in_file: bool


class PreviewResponse(BaseModel):
    job: ImportJobOut
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    new_rows: int
    errors: list[PreviewRowError]
    duplicates: list[PreviewDuplicate]


class RowErrorOut(BaseModel):
    row_number: int
    error_code: str
    error_message: str
    field: str | None
