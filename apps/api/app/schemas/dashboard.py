"""Control Center API contracts (Phase 4)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class PeriodOut(BaseModel):
    range: Literal["today", "7d", "30d"]
    timezone: str
    start: datetime
    end: datetime
    previous_start: datetime
    previous_end: datetime
    granularity: Literal["hour", "day"]


class MetricOut(BaseModel):
    key: str
    label: str
    status: Literal["ok", "unavailable", "restricted"]
    value: int | None
    previous_value: int | None
    unit: str
    definition: str
    source: str
    available_in_phase: int | None


class OverviewResponse(BaseModel):
    tenant_id: uuid.UUID
    generated_at: datetime
    definitions_version: str
    period: PeriodOut
    kpis: list[MetricOut]


class ChartBucket(BaseModel):
    start: datetime
    count: int


class ChartResponse(BaseModel):
    series: Literal["workspace_activity", "calls"]
    available: bool
    available_in_phase: int | None = None
    period: PeriodOut
    buckets: list[ChartBucket]
    total: int
    generated_at: datetime


class HealthItemOut(BaseModel):
    key: str
    label: str
    status: Literal["operational", "degraded", "offline", "not_configured", "unknown"]
    detail: str
    source: str
    checked_at: datetime | None
    available_in_phase: int | None


class SystemHealthResponse(BaseModel):
    overall: Literal["operational", "degraded", "offline", "not_configured", "unknown"]
    generated_at: datetime
    items: list[HealthItemOut]


class FeedItemOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    event_type: str
    title: str
    detail: str | None
    actor_name: str | None


class ActivityResponse(BaseModel):
    items: list[FeedItemOut]
    next_before: datetime | None
    generated_at: datetime


class UnavailableWidget(BaseModel):
    """Truthful 'not available yet' payload for widgets whose module isn't built."""

    available: Literal[False] = False
    status: Literal["not_configured"] = "not_configured"
    reason: str
    available_in_phase: int
    items: list[dict[str, str]] = []
    generated_at: datetime


class LiveCallOut(BaseModel):
    id: uuid.UUID
    status: str
    direction: str
    destination_masked: str
    source_type: str
    created_at: datetime
    answered_at: datetime | None


class LiveCallsResponse(BaseModel):
    """Real non-terminal calls from telephony_calls (Phase 6)."""

    available: Literal[True] = True
    status: Literal["ok", "restricted"] = "ok"
    reason: str | None = None
    items: list[LiveCallOut] = []
    generated_at: datetime
