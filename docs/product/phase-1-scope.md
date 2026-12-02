# Phase 1 Scope (as built)

Specification: `phase/KVL_AI_CALL_PHASE_01_PROJECT_FOUNDATION.md`.

## In scope, delivered

- ADR-001…006, system overview.
- Monorepo: pnpm workspace (web and config) plus a Python API project.
- Next.js frontend: tokens, 22 primitives, responsive control-center shell, machine panel, planned-module pages, error/loading/404 boundaries, typed API client, env validation.
- FastAPI backend: validated config, `/api/v1/health|ready|version`, structured logging with redaction, request IDs, standard errors, CORS.
- PostgreSQL and Alembic baseline migration (`app_metadata`), test DB.
- docker-compose (postgres, migrate, api, web) with health checks and a named volume.
- CI workflow, unit/DB/E2E/smoke tests, docs.

## Explicitly not built (later phases)

Authentication (2), tenants (3), dashboard metrics (4), CRM (5), telephony (6), dialer calling (7), voice engine (8), knowledge/RAG (9), agents (10), voice studio (11), testing lab (12), campaigns/auto-dialer (13–14), call center (15), call intelligence (16), automation (17), analytics (18), billing (19), production hardening (20). Call Flow & IVR is in the product scope but not assigned to a roadmap phase; the UI marks it "Not yet scheduled".

## Placeholder policy applied

All module panels show "no data" or "planned (Phase N)". Only API, database and build status are live. Host telemetry is shown as "Not connected".
