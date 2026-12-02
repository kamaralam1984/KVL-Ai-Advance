# ruff: noqa: E501
"""Campaign configuration and workspace policy (Phase 13.2-13.6), ADR-1301.

Bounded, strict schemas. Safety is not configurable: consent must be *granted*, DNC and
opt-out always exclude, opt-out on a call always ends it and flags the lead, and retries
of `not_interested` / `wrong_number` are refused. Attempt limits are capped (never
unlimited). Nothing here dispatches calls: Phase 14 reads the approved snapshot.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.models_dialer import DISPOSITION_CODES

Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
HHMM = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
UUIDs = Annotated[
    str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
]
Short = Annotated[str, Field(max_length=200)]
Disposition = Literal[DISPOSITION_CODES]  # type: ignore[valid-type]
NEVER_RETRY: Final = ("not_interested", "wrong_number", "qualified", "connected")
# Platform contact-window bounds (contact local time); workspaces can only narrow them.
PLATFORM_EARLIEST: Final = "08:00"
PLATFORM_LATEST: Final = "21:00"
MAX_AUDIENCE: Final = 10_000
FIXED_SAFETY: Final = (
    "Only contacts with consent recorded as granted are eligible; unknown consent is never treated as consent.",
    "Do-not-contact and withdrawn/denied consent always exclude a contact.",
    "A caller asking not to be called ends the call and flags the lead do-not-contact (Phase 8 runtime).",
    "The AI always discloses that it is an AI first (Phase 8/10).",
    "not_interested, wrong_number, connected and qualified outcomes are never retried.",
)


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Outcome(_M):
    key: Key
    label: Annotated[str, Field(min_length=1, max_length=80)]
    success: bool = False


class Goals(_M):
    primary: Annotated[str, Field(max_length=300)] = ""
    secondary: Annotated[list[Short], Field(max_length=5)] = []
    success_definition: Annotated[str, Field(max_length=500)] = ""
    required_fields: Annotated[list[Key], Field(max_length=20)] = []
    outcomes: Annotated[list[Outcome], Field(max_length=12)] = []
    completion: Annotated[str, Field(max_length=300)] = ""
    notes: Annotated[str, Field(max_length=1000)] = ""


class AgentBinding(_M):
    agent_id: UUIDs | None = None
    version_id: UUIDs | None = None


class AudienceFilters(_M):
    status: Annotated[list[Annotated[str, Field(max_length=24)]], Field(max_length=10)] = []
    tag_ids: Annotated[list[UUIDs], Field(max_length=20)] = []
    source: Annotated[list[Annotated[str, Field(max_length=16)]], Field(max_length=10)] = []
    language: Annotated[str, Field(max_length=16)] | None = None
    assigned: Annotated[str, Field(max_length=40)] | None = None
    priority: Literal["low", "normal", "high"] | None = None


class AudienceSource(_M):
    type: Literal["none", "crm_filter", "lead_ids", "import"] = "none"
    filters: AudienceFilters = AudienceFilters()
    lead_ids: Annotated[list[UUIDs], Field(max_length=MAX_AUDIENCE)] = []
    exclude_tag_ids: Annotated[list[UUIDs], Field(max_length=20)] = []


class Window(_M):
    start: HHMM = "10:00"
    end: HHMM = "19:00"


class Schedule(_M):
    start_date: date | None = None
    end_date: date | None = None
    timezone: Annotated[str, Field(max_length=64)] = "Asia/Kolkata"
    tz_strategy: Literal["contact_local", "campaign"] = "contact_local"
    days: Annotated[list[Day], Field(max_length=7)] = ["mon", "tue", "wed", "thu", "fri", "sat"]
    windows: Annotated[list[Window], Field(max_length=4)] = [Window()]
    blackout_dates: Annotated[list[date], Field(max_length=60)] = []


class AttemptPolicy(_M):
    version: Literal[1] = 1
    max_attempts: Annotated[int, Field(ge=1, le=5)] = 3
    attempts_per_day: Annotated[int, Field(ge=1, le=3)] = 1
    min_interval_hours: Annotated[int, Field(ge=1, le=168)] = 24
    retryable: Annotated[list[Disposition], Field(max_length=10)] = ["no_answer", "busy", "failed"]
    non_retryable: Annotated[list[Disposition], Field(max_length=10)] = [
        "not_interested",
        "wrong_number",
        "qualified",
        "connected",
    ]
    priority_strategy: Literal["crm_priority", "created_at", "list_order"] = "crm_priority"
    campaign_priority: Literal["low", "normal", "high"] = "normal"
    daily_cap: Annotated[int, Field(ge=1, le=MAX_AUDIENCE)] | None = None


class Rules(_M):
    qualification: Annotated[list[Short], Field(max_length=10)] = []
    disqualification: Annotated[list[Short], Field(max_length=10)] = []
    handoff: Annotated[str, Field(max_length=500)] = ""
    escalation: Annotated[str, Field(max_length=500)] = ""
    follow_up: Annotated[str, Field(max_length=500)] = ""
    restricted_actions: Annotated[list[Short], Field(max_length=10)] = []


class CampaignConfig(_M):
    schema_version: Literal[1] = 1
    goals: Goals = Goals()
    agent: AgentBinding = AgentBinding()
    audience: AudienceSource = AudienceSource()
    schedule: Schedule = Schedule()
    attempt_policy: AttemptPolicy = AttemptPolicy()
    rules: Rules = Rules()


class Policy(_M):
    require_approval: bool = True
    approval_min_audience: Annotated[int, Field(ge=0, le=MAX_AUDIENCE)] = 0  # 0 = always
    allow_self_approval: bool = False
    test_evidence: Literal["off", "warn", "block"] = "warn"
    test_evidence_max_age_days: Annotated[int, Field(ge=1, le=365)] = 30
    unknown_timezone: Literal["exclude", "review"] = "review"
    exclude_overlap: bool = True
    earliest: HHMM = "09:00"
    latest: HHMM = "21:00"


def parse(raw: dict[str, object] | None) -> CampaignConfig:
    return CampaignConfig.model_validate(raw or {})
