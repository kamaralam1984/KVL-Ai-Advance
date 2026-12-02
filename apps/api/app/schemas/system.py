"""Response contracts for system/diagnostic endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class DependencyStatus(BaseModel):
    name: str
    status: Literal["ok", "unavailable"]
    latency_ms: float | None = None
    detail: str | None = Field(
        default=None, description="Safe, non-sensitive classification of a failure"
    )


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    service: str
    checks: list[DependencyStatus]
    migration_revision: str | None = None


class VersionResponse(BaseModel):
    service: str
    version: str
    commit: str
    build_time: str
    api_version: str
    environment: str
