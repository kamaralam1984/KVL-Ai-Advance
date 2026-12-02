# ruff: noqa: E501  (FastAPI signatures read better on one line)
"""Phase 19 Billing & SaaS (ADR-1901).

* /api/v1/tenants/{tenant_id}/billing/*   — workspace billing (billing.view / billing.manage)
* /api/v1/platform/billing/*              — platform staff (billing.admin; money actions billing.financial)
* /api/v1/hooks/billing/stripe            — signed provider webhook (no session)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.api.v1.endpoints.auth import get_limiter
from app.core.auth import Principal, enforce_trusted_origin, require_permission
from app.core.client_info import ClientInfo, get_client_info
from app.core.rate_limit import RateLimiter
from app.core.tenancy import TenantContext, require_tenant_permission
from app.db.session import get_db
from app.services.billing import service as svc

router = APIRouter(
    prefix="/tenants/{tenant_id}/billing",
    tags=["billing"],
    dependencies=[Depends(enforce_trusted_origin)],
)
platform = APIRouter(
    prefix="/platform/billing", tags=["platform"], dependencies=[Depends(enforce_trusted_origin)]
)
hooks = APIRouter(prefix="/hooks/billing", tags=["webhooks"])

Reason = Annotated[str, Field(min_length=5, max_length=300)]


def perm(p: str, write: bool = False):  # type: ignore[no-untyped-def]
    return require_tenant_permission(p, write=write)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ workspace


@router.get("")
def overview(ctx: TenantContext = Depends(perm("billing.view"))) -> dict[str, Any]:
    out = svc.overview(ctx)
    ctx.db.commit()  # persists the usage reconcile
    return out


@router.get("/plans")
def plans(ctx: TenantContext = Depends(perm("billing.view"))) -> dict[str, Any]:
    return svc.plans(ctx)


@router.get("/usage/{meter}")
def usage(meter: str, ctx: TenantContext = Depends(perm("billing.view"))) -> dict[str, Any]:
    out = svc.usage_detail(ctx, meter)
    ctx.db.commit()
    return out


class PlanIn(_Strict):
    plan_code: Annotated[str, Field(min_length=2, max_length=40)]


class ChangeIn(PlanIn):
    subscription_version: int


@router.post("/preview")
def preview(
    body: PlanIn, ctx: TenantContext = Depends(perm("billing.manage", True))
) -> dict[str, Any]:
    return svc.preview_change(ctx, body.plan_code)


@router.post("/change")
def change(
    body: ChangeIn,
    ctx: TenantContext = Depends(perm("billing.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("billing_change_tenant", str(ctx.tenant_id))
    return svc.change_plan(ctx, body.plan_code, expected_version=body.subscription_version)


@router.post("/change/cancel")
def change_cancel(ctx: TenantContext = Depends(perm("billing.manage", True))) -> dict[str, Any]:
    return svc.cancel_pending_change(ctx)


class CancelIn(_Strict):
    reason: Annotated[str, Field(max_length=300)] | None = None


@router.post("/cancel")
def cancel(
    body: CancelIn, ctx: TenantContext = Depends(perm("billing.manage", True))
) -> dict[str, Any]:
    return svc.cancel(ctx, reason=body.reason)


@router.post("/resume")
def resume(ctx: TenantContext = Depends(perm("billing.manage", True))) -> dict[str, Any]:
    return svc.resume(ctx)


class AddonIn(_Strict):
    code: Annotated[str, Field(max_length=40)]
    quantity: Annotated[int, Field(ge=0, le=100)]


@router.post("/addons")
def addons(
    body: AddonIn, ctx: TenantContext = Depends(perm("billing.manage", True))
) -> dict[str, Any]:
    return svc.set_addon(ctx, body.code, body.quantity)


class AddressIn(_Strict):
    line1: Annotated[str, Field(max_length=200)] | None = None
    line2: Annotated[str, Field(max_length=200)] | None = None
    city: Annotated[str, Field(max_length=100)] | None = None
    state: Annotated[str, Field(max_length=100)] | None = None
    postal_code: Annotated[str, Field(max_length=20)] | None = None
    country: Annotated[str, Field(max_length=2)] | None = None


class ProfileIn(_Strict):
    legal_name: Annotated[str, Field(max_length=200)] | None = None
    billing_email: EmailStr | None = None
    address: AddressIn | None = None
    tax_id: Annotated[str, Field(max_length=40)] | None = None


@router.patch("/profile")
def profile(
    body: ProfileIn, ctx: TenantContext = Depends(perm("billing.manage", True))
) -> dict[str, Any]:
    data = body.model_dump(exclude_unset=True)
    if "address" in data and data["address"] is not None:
        data["address"] = {k: v for k, v in data["address"].items() if v}
    return svc.update_profile(ctx, data)


@router.get("/invoices")
def invoices(ctx: TenantContext = Depends(perm("billing.view"))) -> list[dict[str, Any]]:
    return svc.invoices(ctx)


@router.get("/invoices/{invoice_id}")
def invoice(
    invoice_id: uuid.UUID, ctx: TenantContext = Depends(perm("billing.view"))
) -> dict[str, Any]:
    return svc.invoice_detail(ctx.db, ctx.tenant_id, invoice_id)


@router.post("/invoices/{invoice_id}/checkout")
def checkout(
    invoice_id: uuid.UUID,
    ctx: TenantContext = Depends(perm("billing.manage", True)),
    limiter: RateLimiter = Depends(get_limiter),
) -> dict[str, Any]:
    limiter.hit("billing_change_tenant", str(ctx.tenant_id))
    return svc.checkout(ctx, invoice_id)


# ------------------------------------------------------------------ platform staff


@platform.get("")
def admin_overview(
    principal: Principal = Depends(require_permission("billing.admin")),
) -> dict[str, Any]:
    return svc.admin_overview(principal.db)


@platform.get("/tenants/{tenant_id}")
def admin_tenant(
    tenant_id: uuid.UUID, principal: Principal = Depends(require_permission("billing.admin"))
) -> dict[str, Any]:
    out = svc.admin_tenant(principal.db, tenant_id)
    principal.db.commit()
    return out


@platform.get("/tenants/{tenant_id}/invoices/{invoice_id}")
def admin_invoice(
    tenant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    principal: Principal = Depends(require_permission("billing.admin")),
) -> dict[str, Any]:
    from app.db.session import set_rls_context

    set_rls_context(principal.db, tenant_id=str(tenant_id))
    return svc.invoice_detail(principal.db, tenant_id, invoice_id)


class PaymentIn(_Strict):
    reference: Annotated[str, Field(min_length=3, max_length=100)]
    reason: Reason


@platform.post("/tenants/{tenant_id}/invoices/{invoice_id}/payments")
def admin_payment(tenant_id: uuid.UUID, invoice_id: uuid.UUID, body: PaymentIn, principal: Principal = Depends(require_permission("billing.financial", write=True)),
                  client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_record_payment(
        principal.db,
        principal.user.id,
        client,
        tenant_id,
        invoice_id,
        reference=body.reference,
        reason=body.reason,
    )


class AdjustmentIn(_Strict):
    kind: Literal["credit", "refund"]
    amount_minor: Annotated[int, Field(gt=0, le=10_000_000_00)]
    reason: Reason
    invoice_id: uuid.UUID | None = None


@platform.post("/tenants/{tenant_id}/adjustments", status_code=status.HTTP_201_CREATED)
def admin_adjustment(tenant_id: uuid.UUID, body: AdjustmentIn, principal: Principal = Depends(require_permission("billing.financial", write=True)),
                     client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_adjustment(principal.db, principal.user.id, client, tenant_id, kind=body.kind, amount_minor=body.amount_minor, reason=body.reason,
                                invoice_id=body.invoice_id)  # fmt: skip


class DecisionIn(_Strict):
    approve: bool


@platform.post("/tenants/{tenant_id}/adjustments/{adj_id}/decision")
def admin_decide(tenant_id: uuid.UUID, adj_id: uuid.UUID, body: DecisionIn, principal: Principal = Depends(require_permission("billing.financial", write=True)),
                 client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_decide_adjustment(
        principal.db, principal.user.id, client, tenant_id, adj_id, approve=body.approve
    )


class OverrideIn(_Strict):
    key: Annotated[str, Field(max_length=40)]
    value: dict[str, Any]
    reason: Reason
    expires_at: datetime | None = None


@platform.post("/tenants/{tenant_id}/overrides", status_code=status.HTTP_201_CREATED)
def admin_override(tenant_id: uuid.UUID, body: OverrideIn, principal: Principal = Depends(require_permission("billing.admin", write=True)),
                   client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_override(
        principal.db,
        principal.user.id,
        client,
        tenant_id,
        key=body.key,
        value=body.value,
        reason=body.reason,
        expires_at=body.expires_at,
    )


@platform.delete(
    "/tenants/{tenant_id}/overrides/{override_id}", status_code=status.HTTP_204_NO_CONTENT
)
def admin_override_delete(tenant_id: uuid.UUID, override_id: uuid.UUID, principal: Principal = Depends(require_permission("billing.admin", write=True)),
                          client: ClientInfo = Depends(get_client_info)) -> Response:  # fmt: skip
    svc.admin_remove_override(principal.db, principal.user.id, client, tenant_id, override_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class TrialIn(_Strict):
    days: Annotated[int, Field(ge=1, le=60)]
    reason: Reason


@platform.post("/tenants/{tenant_id}/trial")
def admin_trial(tenant_id: uuid.UUID, body: TrialIn, principal: Principal = Depends(require_permission("billing.admin", write=True)),
                client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_extend_trial(
        principal.db, principal.user.id, client, tenant_id, days=body.days, reason=body.reason
    )


class SetPlanIn(_Strict):
    plan_code: Annotated[str, Field(max_length=40)]
    reason: Reason


@platform.post("/tenants/{tenant_id}/plan")
def admin_plan(tenant_id: uuid.UUID, body: SetPlanIn, principal: Principal = Depends(require_permission("billing.admin", write=True)),
               client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_set_plan(
        principal.db,
        principal.user.id,
        client,
        tenant_id,
        plan_code=body.plan_code,
        reason=body.reason,
    )


class VersionIn(_Strict):
    base_price_minor: Annotated[int, Field(ge=0, le=10_000_000_00)]
    trial_days: Annotated[int, Field(ge=0, le=60)]
    entitlements: dict[str, Any]
    meters: dict[str, Any]
    reason: Reason


@platform.post("/plans/{plan_code}/versions", status_code=status.HTTP_201_CREATED)
def admin_version(plan_code: str, body: VersionIn, principal: Principal = Depends(require_permission("billing.financial", write=True)),
                  client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    return svc.admin_new_version(principal.db, principal.user.id, client, plan_code, base_price_minor=body.base_price_minor, trial_days=body.trial_days,
                                 entitlements=body.entitlements, meters=body.meters, reason=body.reason)  # fmt: skip


@platform.post("/provider-events/{event_id}/retry")
def admin_retry(
    event_id: uuid.UUID,
    principal: Principal = Depends(require_permission("billing.admin", write=True)),
) -> dict[str, Any]:
    return svc.admin_retry_event(principal.db, principal.user.id, event_id)


# ------------------------------------------------------------------ provider webhook


@hooks.post("/stripe")
async def stripe(request: Request, db: Any = Depends(get_db), limiter: RateLimiter = Depends(get_limiter),
                 client: ClientInfo = Depends(get_client_info)) -> dict[str, Any]:  # fmt: skip
    """No session/CSRF: authenticity is Stripe's HMAC signature over timestamp + raw body."""
    from fastapi.concurrency import run_in_threadpool

    limiter.hit("billing_webhook_ip", client.ip or "unknown")
    body = await request.body()
    if len(body) > 256 * 1024:
        from app.core.errors import AppError

        raise AppError("Payload too large.", code="payload_too_large")
    return await run_in_threadpool(
        svc.stripe_webhook, db, body, request.headers.get("stripe-signature")
    )
