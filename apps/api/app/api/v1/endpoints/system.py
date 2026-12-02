"""Health, readiness and version endpoints.

- /health  : process liveness only (no dependencies, never touches the DB)
- /ready   : dependency readiness; 503 when a required dependency is down
- /version : non-sensitive build metadata
"""

from __future__ import annotations

from fastapi import APIRouter, Response, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.db.session import check_database
from app.schemas.system import (
    DependencyStatus,
    HealthResponse,
    ReadinessResponse,
    VersionResponse,
)

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    s = get_settings()
    return HealthResponse(service=s.service_name, version=s.build_version)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
async def ready(response: Response) -> ReadinessResponse:
    s = get_settings()
    db = await run_in_threadpool(check_database)
    checks = [
        DependencyStatus(
            name="database",
            status="ok" if db.ok else "unavailable",
            latency_ms=db.latency_ms,
            detail=None if db.ok else db.error,
        )
    ]
    if db.ok:
        # Tenant isolation depends on the runtime role being subject to RLS (ADR-301).
        checks.append(
            DependencyStatus(
                name="database_isolation",
                status="ok" if db.rls_enforced else "unavailable",
                detail=None if db.rls_enforced else "runtime role bypasses row-level security",
            )
        )
    is_ready = all(c.status == "ok" for c in checks)
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=s.service_name,
        checks=checks,
        migration_revision=db.migration_revision,
    )


@router.get("/version", response_model=VersionResponse)
def version() -> VersionResponse:
    s = get_settings()
    return VersionResponse(
        service=s.service_name,
        version=s.build_version,
        commit=s.build_commit,
        build_time=s.build_time,
        api_version=s.api_version,
        environment=s.app_env.value,
    )
