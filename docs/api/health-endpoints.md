# Health, Readiness & Version Endpoints

Base path: `/api/v1`. None require authentication. None expose secrets, credentials, hostnames or raw driver errors.

## `GET /api/v1/health`: liveness

Process is up. **Does not touch dependencies**, so it is safe for container liveness probes.

```json
200 { "status": "ok", "service": "kvl-ai-call-api", "version": "development" }
```

## `GET /api/v1/ready`: readiness

Checks required dependencies (Phase 1: PostgreSQL connectivity + current Alembic revision). Use it for load-balancer and traffic gating.

```json
200 {
  "status": "ready",
  "service": "kvl-ai-call-api",
  "checks": [{ "name": "database", "status": "ok", "latency_ms": 3.4, "detail": null }],
  "migration_revision": "0001"
}
503 {
  "status": "not_ready",
  "service": "kvl-ai-call-api",
  "checks": [{ "name": "database", "status": "unavailable", "latency_ms": null, "detail": "OperationalError" }],
  "migration_revision": null
}
```

`detail` is an exception _class name_, never its message (driver messages can contain hosts or usernames).

## `GET /api/v1/version`: build metadata

```json
200 { "service": "kvl-ai-call-api", "version": "development", "commit": "unknown",
      "build_time": "unknown", "api_version": "v1", "environment": "development" }
```

`version`/`commit`/`build_time` come from `BUILD_VERSION`/`BUILD_COMMIT`/`BUILD_TIME` (Docker build args / CI).

## Common behaviour

- Every response carries `X-Request-ID` (echoed if a well-formed one was sent).
- Errors use the standard schema: `{"error": {"code", "message", "request_id", "details?"}}`.
- OpenAPI: `/api/v1/docs` and `/api/v1/openapi.json` in development/test only.
