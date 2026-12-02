# Dashboard API

All routes: `GET /api/v1/tenants/{tenant_id}/dashboard/...`, signed in, **active membership with `dashboard.read`** (Phase 3 tenant context: non-members get 404, suspended workspaces 403). Data is filtered by `tenant_id` **and** row-level security. Responses are `Cache-Control: no-store`.

| Route            | Query                                       | Returns                                                                                                                                                                                                       |
| ---------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/overview`      | `range=today\|7d\|30d` (default today)      | `period` (UTC instants + workspace tz + granularity), `kpis[]` (`key, label, status ok\|unavailable\|restricted, value, previous_value, unit, definition, source, available_in_phase`), `definitions_version` |
| `/chart`         | `range`, `series=workspace_activity\|calls` | `buckets[{start (UTC), count}]`, `total`, `available` (calls → false, phase 6)                                                                                                                                |
| `/system-health` | –                                           | `overall`, `items[{key, label, status operational\|degraded\|offline\|not_configured\|unknown, detail, source, checked_at, available_in_phase}]`                                                              |
| `/activity`      | `limit` (1–50, default 15), `before` cursor | `items[{id, created_at, event_type, title, detail, actor_name}]`, `next_before`                                                                                                                               |
| `/live-calls`    | –                                           | Phase 6: `available: true`, `status: ok` with real non-terminal calls from `telephony_calls` (last 6 h, masked destination), or `status: restricted` without `telephony.calls.view`                           |
| `/campaigns`     | –                                           | `available: false`, reason, phase 13, `items: []`                                                                                                                                                             |

**System health safety:** tenants see status, a plain-language detail and the check time only — never hosts, ports, versions, credentials or error text. Database latency > 250 ms ⇒ `degraded`. Email is an SMTP `NOOP` probe cached 60 s per API instance.

**Activity safety:** a curated subset of tenant audit events. Everyone with `dashboard.read` sees workspace and join/leave/ownership events; membership administration events (role change, suspend, remove) need `tenant.members.read`. Invitations (which carry masked emails) stay in the audit log only.

**Performance:** each endpoint is a handful of indexed queries (`tenant_audit_events(tenant_id, created_at)`, `tenant_memberships(tenant_id, user_id)` unique, `tenant_invitations(tenant_id, status)`). No server cache: measured p50 for `/overview?range=30d` is far below the 300 ms test budget; a cache (tenant-prefixed keys, ADR-305) will be added when call volumes make it worthwhile.

### Phase 6 changes

- `calls_initiated` / `calls_connected` KPIs are real counts from `telephony_calls` (connected = provider reported answered). `restricted` without `telephony.calls.view`.
- `/chart?series=calls` returns real call attempts per bucket (same zero-filled bucketing as workspace activity).
- `/system-health` `telephony` item reflects **this workspace's** providers (stored connection-test results + circuit breaker), never a live call to the carrier.
