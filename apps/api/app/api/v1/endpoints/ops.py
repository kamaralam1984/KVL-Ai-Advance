# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""Phase 20 (ADR-2001).

* /api/v1/platform/ops/*                      — platform security & operations console
  (platform permissions + MFA-verified session; never workspace content)
* /api/v1/tenants/{tenant_id}/privacy/*       — workspace privacy operations (privacy.manage)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import Principal, enforce_trusted_origin, require_permission
from app.core.client_info import ClientInfo, get_client_info
from app.core.tenancy import TenantContext, require_tenant_permission
from app.services.ops import service as ops
from app.services.privacy import service as privacy

platform = APIRouter(
    prefix="/platform/ops", tags=["platform"], dependencies=[Depends(enforce_trusted_origin)]
)
workspace = APIRouter(
    prefix="/tenants/{tenant_id}/privacy",
    tags=["privacy"],
    dependencies=[Depends(enforce_trusted_origin)],
)

Reason = Annotated[str, Field(min_length=5, max_length=500)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ platform


@platform.get("/health")
def health(principal: Principal = Depends(require_permission("operations.read"))) -> dict[str, Any]:
    return ops.health(principal.db)


@platform.get("/findings")
def findings(
    principal: Principal = Depends(require_permission("operations.read")),
) -> list[dict[str, Any]]:
    return ops.findings(principal.db)


class FindingIn(_Strict):
    title: Annotated[str, Field(min_length=5, max_length=200)]
    area: Literal["identity", "tenant", "api", "privacy", "infra", "cicd", "ops", "dr"]
    severity: Literal["critical", "high", "medium", "low"]
    description: Annotated[str, Field(min_length=10, max_length=4000)]
    mitigation: Annotated[str, Field(max_length=4000)] | None = None
    owner: Annotated[str, Field(max_length=120)] | None = None
    due_date: datetime | None = None


@platform.post("/findings", status_code=status.HTTP_201_CREATED)
def create_finding(body: FindingIn, principal: Principal = Depends(require_permission("security.manage", write=True)),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.create_finding(principal.db, principal.user.id, client, body.model_dump())


class FindingUpdateIn(_Strict):
    status: Literal["open", "in_progress", "fixed", "risk_accepted", "false_positive"] | None = None
    evidence: Annotated[str, Field(max_length=4000)] | None = None
    mitigation: Annotated[str, Field(max_length=4000)] | None = None
    owner: Annotated[str, Field(max_length=120)] | None = None
    due_date: datetime | None = None
    acceptance_reason: Annotated[str, Field(max_length=500)] | None = None
    acceptance_expires_at: datetime | None = None
    compensating_controls: Annotated[str, Field(max_length=2000)] | None = None


@platform.patch("/findings/{finding_id}")
def update_finding(finding_id: uuid.UUID, body: FindingUpdateIn, principal: Principal = Depends(require_permission("security.manage", write=True)),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.update_finding(
        principal.db, principal.user.id, client, finding_id, body.model_dump(exclude_unset=True)
    )


@platform.get("/incidents")
def incidents(
    principal: Principal = Depends(require_permission("operations.read")),
) -> list[dict[str, Any]]:
    return ops.incidents(principal.db)


RUNBOOKS = ("account_takeover", "credential_exposed", "cross_tenant_exposure", "recording_leak", "provider_outage", "unsafe_ai_output",
            "payment_anomaly", "database_loss", "infrastructure_compromise", "abnormal_calling", "other")  # fmt: skip


class IncidentIn(_Strict):
    title: Annotated[str, Field(min_length=5, max_length=200)]
    severity: Literal["sev1", "sev2", "sev3", "sev4"]
    category: Literal[RUNBOOKS]  # type: ignore[valid-type]
    summary: Annotated[str, Field(min_length=10, max_length=4000)]
    commander: Annotated[str, Field(max_length=120)] | None = None
    detected_at: datetime | None = None


@platform.post("/incidents", status_code=status.HTTP_201_CREATED)
def create_incident(body: IncidentIn, principal: Principal = Depends(require_permission("security.manage", write=True)),
                    client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.create_incident(principal.db, principal.user.id, client, body.model_dump())


class IncidentUpdateIn(_Strict):
    status: Literal["open", "mitigated", "resolved", "closed"] | None = None
    note: Annotated[str, Field(max_length=500)] | None = None
    postmortem: Annotated[str, Field(max_length=20000)] | None = None


@platform.patch("/incidents/{incident_id}")
def update_incident(incident_id: uuid.UUID, body: IncidentUpdateIn, principal: Principal = Depends(require_permission("security.manage", write=True)),
                    client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.update_incident(
        principal.db, principal.user.id, client, incident_id, body.model_dump(exclude_unset=True)
    )


@platform.get("/backups")
def backups(
    principal: Principal = Depends(require_permission("operations.read")),
) -> dict[str, Any]:
    return ops.backups(principal.db)


@platform.get("/releases")
def releases(
    principal: Principal = Depends(require_permission("operations.read")),
) -> list[dict[str, Any]]:
    return ops.deployments(principal.db)


class DeploymentIn(_Strict):
    version: Annotated[str, Field(min_length=1, max_length=60)]
    commit_sha: Annotated[str, Field(pattern=r"^[0-9a-fA-F]{7,40}$")]
    environment: Literal["staging", "production"]
    artifacts: dict[str, Annotated[str, Field(max_length=200)]] = {}
    notes: Annotated[str, Field(max_length=2000)] | None = None


@platform.post("/releases", status_code=status.HTTP_201_CREATED)
def create_release(body: DeploymentIn, principal: Principal = Depends(require_permission("operations.manage", write=True)),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.create_deployment(principal.db, principal.user.id, client, body.model_dump())


class ReleaseStatusIn(_Strict):
    status: Literal["deployed", "rolled_back", "failed"]


@platform.post("/releases/{deployment_id}/status")
def release_status(deployment_id: uuid.UUID, body: ReleaseStatusIn, principal: Principal = Depends(require_permission("operations.manage", write=True)),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.set_deployment_status(
        principal.db, principal.user.id, client, deployment_id, body.status
    )


class ApprovalIn(_Strict):
    role: Literal["engineering", "security", "product", "operations", "privacy", "executive"]
    decision: Literal["approved", "rejected"]
    note: Reason


@platform.post("/releases/{deployment_id}/approve")
def release_approve(deployment_id: uuid.UUID, body: ApprovalIn, principal: Principal = Depends(require_permission("release.approve", write=True)),
                    client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.approve(
        principal.db, principal.user.id, client, deployment_id, body.role, body.decision, body.note
    )


@platform.get("/checklist")
def checklist(
    principal: Principal = Depends(require_permission("operations.read")),
) -> list[dict[str, Any]]:
    return ops.checklist(principal.db)


class ChecklistIn(_Strict):
    status: Literal["not_tested", "passed", "failed", "needs_review", "risk_accepted"]
    evidence: Annotated[str, Field(max_length=4000)] | None = None


@platform.put("/checklist/{key}")
def checklist_update(key: str, body: ChecklistIn, principal: Principal = Depends(require_permission("operations.manage", write=True)),
                     client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return ops.update_checklist(
        principal.db, principal.user.id, client, key, body.status, body.evidence
    )


@platform.get("/audit")
def audit(event_type: Annotated[str | None, Query(max_length=40)] = None, outcome: Literal["success", "failure"] | None = None,
          email: Annotated[str | None, Query(max_length=320)] = None, days: Annotated[int, Query(ge=1, le=365)] = 7,
          limit: Annotated[int, Query(ge=1, le=500)] = 200, principal: Principal = Depends(require_permission("security.events.read"))) -> list[dict[str, Any]]:  # fmt: skip
    return ops.audit_search(
        principal.db, event_type=event_type, outcome=outcome, email=email, days=days, limit=limit
    )


class RevokeIn(_Strict):
    reason: Reason


@platform.post("/tenants/{tenant_id}/revoke-sessions")
def revoke_sessions(tenant_id: uuid.UUID, body: RevokeIn, principal: Principal = Depends(require_permission("security.sessions.manage", write=True)),
                    client: ClientInfo = Depends(get_client_info)) -> dict[str, int]:  # fmt: skip
    return {
        "revoked": ops.revoke_tenant_sessions(
            principal.db, principal.user.id, client, tenant_id, body.reason
        )
    }


# ------------------------------------------------------------------ workspace privacy


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


@workspace.get("")
def privacy_overview(ctx: TenantContext = Depends(perm("privacy.manage"))) -> dict[str, Any]:
    return privacy.overview(ctx)


Days = Annotated[int, Field(ge=1, le=3650)] | None


class PrivacySettingsIn(_Strict):
    transcript_retention_days: Days = None
    intelligence_retention_days: Days = None
    call_metadata_retention_days: Days = None
    legal_hold: bool | None = None
    legal_hold_reason: Annotated[str, Field(max_length=300)] | None = None


@workspace.patch("/settings")
def privacy_settings(
    body: PrivacySettingsIn, ctx: TenantContext = Depends(perm("privacy.manage", True))
) -> dict[str, Any]:
    return privacy.update_settings(ctx, body.model_dump(exclude_unset=True))


@workspace.get("/requests")
def requests_list(ctx: TenantContext = Depends(perm("privacy.manage"))) -> list[dict[str, Any]]:
    return privacy.list_requests(ctx)


class RequestIn(_Strict):
    kind: Literal["access", "erasure"]
    lead_id: uuid.UUID
    verification: Annotated[str, Field(min_length=5, max_length=300)]
    reason: Annotated[str, Field(max_length=300)] | None = None


@workspace.post("/requests", status_code=status.HTTP_201_CREATED)
def request_create(
    body: RequestIn, ctx: TenantContext = Depends(perm("privacy.manage", True))
) -> dict[str, Any]:
    return privacy.create_request(
        ctx,
        kind=body.kind,
        lead_id=body.lead_id,
        verification=body.verification,
        reason=body.reason,
    )


class DecisionIn(_Strict):
    approve: bool


@workspace.post("/requests/{request_id}/decision")
def request_decide(
    request_id: uuid.UUID,
    body: DecisionIn,
    ctx: TenantContext = Depends(perm("privacy.manage", True)),
) -> dict[str, Any]:
    return privacy.decide(ctx, request_id, approve=body.approve)


@workspace.get("/requests/{request_id}/export")
def request_export(
    request_id: uuid.UUID, ctx: TenantContext = Depends(perm("privacy.manage"))
) -> Response:
    content, name = privacy.download_export(ctx, request_id)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
