from fastapi import APIRouter

from app.api.v1.endpoints import (
    agents,
    analytics,
    auth,
    billing,
    callcenter,
    campaigns,
    crm,
    dashboard,
    dev,
    dialer,
    execution,
    intelligence,
    knowledge,
    security,
    system,
    telephony,
    tenants,
    testing,
    voice,
    voice_clone,
    voice_studio,
    workflows,
)

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(dev.router)
api_router.include_router(security.router)
api_router.include_router(tenants.router)
api_router.include_router(dashboard.router)
api_router.include_router(crm.router)
api_router.include_router(telephony.router)
api_router.include_router(telephony.webhooks)
api_router.include_router(dialer.router)
api_router.include_router(voice.router)
api_router.include_router(voice.tenant_router)
api_router.include_router(knowledge.router)
api_router.include_router(agents.router)
api_router.include_router(voice_studio.router)
api_router.include_router(voice_clone.router)
api_router.include_router(testing.router)
api_router.include_router(campaigns.router)
api_router.include_router(execution.router)
api_router.include_router(callcenter.router)
api_router.include_router(intelligence.router)
api_router.include_router(workflows.router)
api_router.include_router(workflows.hooks)
api_router.include_router(analytics.router)
api_router.include_router(billing.router)
api_router.include_router(billing.platform)
api_router.include_router(billing.hooks)
