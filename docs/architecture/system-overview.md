# System Overview (Phase 1)

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js app<br/>Control Center shell]
  end
  subgraph web[web container :3000]
    NX[Next.js server<br/>static + SSR]
  end
  subgraph api[api container :8000]
    MW[RequestContext middleware<br/>request ID · access log · safe 500]
    R[/api/v1 router/]
    H[health · ready · version]
    CFG[Settings<br/>validated env]
  end
  DB[(PostgreSQL 17<br/>kvl_ai_call)]
  MIG[migrate job<br/>alembic upgrade head]

  UI -- page load --> NX
  UI -- same-origin fetch /api/v1/* --> NX
  NX -- proxy /api/v1/* + session check (server-side) --> MW --> R --> H
  H -- SELECT 1 / alembic_version --> DB
  MIG --> DB
```

## Components

| Component | Location         | Responsibility                                                                                                                                                                                                                     |
| --------- | ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Web       | `apps/web`       | Control-center shell, design system, auth pages, same-origin `/api/v1` proxy (BFF), CSP nonce + auth redirect (`proxy.ts`), server-side session check                                                                              |
| API       | `apps/api`       | Versioned REST API, config validation, structured logging, error schema, health, authentication, sessions, RBAC, rate limiting, security events                                                                                    |
| Database  | PostgreSQL       | `app_metadata` (0001); users, sessions, email tokens, roles/permissions, security events, rate-limit buckets (0002); tenants, memberships, tenant roles, invitations, tenant audit, RLS policies and runtime role `kvl_app` (0003) |
| Migrate   | compose one-shot | Applies migrations before the API starts                                                                                                                                                                                           |
| Mailpit   | compose (dev)    | Catches outgoing SMTP locally (inbox at :8025); replaced by a provider's SMTP relay in production                                                                                                                                  |

## Request lifecycle (API)

1. `RequestContextMiddleware` (outermost) assigns or validates `X-Request-ID` and binds it to a context variable.
2. `SecurityHeadersMiddleware` adds CSP, nosniff, frame denial, `Cache-Control: no-store` (+ HSTS in staging/prod). CORS allows configured origins only.
3. The router dispatches the request. Pydantic validates input and output. Auth/admin routers first reject disallowed browser origins. Protected endpoints resolve the session cookie to a principal, check `X-CSRF-Token` on writes, and enforce permissions (deny by default).
4. Errors map to the standard error schema. An unhandled exception is logged with the request ID and returns a generic 500 that carries the same ID.
5. One structured `http_request` log line is written (method, path, status, duration). Query strings are not logged.

## What is live vs. placeholder in the UI

| UI element                                                                   | Data source                                                                 |
| ---------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| System Status: API, database, latency, schema revision, version, environment | **Live**: `/health`, `/ready`, `/version`                                   |
| Sidebar "API online" card, machine "Platform API" line and API LED           | **Live**: same provider                                                     |
| Recent Activity                                                              | **Live, session-scoped**: system-check transitions observed by this browser |
| KPI strip, live calls, active call, AI brain, campaigns, analytics           | **None yet**: explicit "no data" / "planned (Phase N)" states               |
| Host telemetry (CPU/RAM/processors/concurrency)                              | **Not connected**: labelled; arrives with monitoring (Phase 20)             |

## Target architecture

See the master roadmap §6–7 and ADR-003/005 for how later phases add workers, telephony adapters, realtime events and the voice engine.
