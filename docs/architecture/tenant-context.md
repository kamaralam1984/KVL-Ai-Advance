# Tenant Context — How to Use It

```python
from app.core.tenancy import TenantContext, require_tenant_permission

@router.get("/tenants/{tenant_id}/leads")
def list_leads(ctx: TenantContext = Depends(require_tenant_permission("leads.read"))):
    return lead_service.list(ctx)          # pass the context, never a raw tenant id

@router.post("/tenants/{tenant_id}/leads")
def create_lead(body: LeadIn, ctx: TenantContext = Depends(require_tenant_permission("leads.manage", write=True))):
    ...                                     # write=True also enforces CSRF
```

| You get                                                     | Use                                              |
| ----------------------------------------------------------- | ------------------------------------------------ |
| `ctx.tenant_id`, `ctx.tenant`                               | Validated, active tenant                         |
| `ctx.user_id`, `ctx.principal`                              | Authenticated user and session                   |
| `ctx.role`, `ctx.permissions`, `ctx.can()`, `ctx.require()` | Workspace authorization                          |
| `ctx.db`                                                    | Session whose RLS context is already this tenant |

**Never:**

- read a tenant ID from a body, query or header and query with it directly;
- use the session's `active_tenant_id` for data access (it is a UI hint);
- open a second engine or session that skips the RLS context;
- set `app.platform_access` outside a platform-permission-gated endpoint.

**Background work:** build a `TenantJobContext` when enqueuing; the worker calls `enter_job_context(db, job)` before touching data (ADR-305).

**Frontend:** `useAuth().tenant` is the active workspace, for display only. Data requests always pass the tenant ID explicitly. Switching workspace calls `POST /tenants/active`, then does a full page load (`hardNavigate`), so no previous-workspace state survives.
