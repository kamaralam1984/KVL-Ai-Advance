# ADR-004 — Database: PostgreSQL + Alembic

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29

## Decision

- **PostgreSQL 17** (local image `postgres:17.6-alpine`; CI uses the same image).
- **Alembic** migrations in `apps/api/migrations`. The URL comes from validated settings (`DATABASE_URL`) and is never stored in `alembic.ini`.
- Conventions (`app/db/base.py`):
  - UUID primary keys, `server_default gen_random_uuid()` (built into PG ≥ 13).
  - `created_at` / `updated_at` as `TIMESTAMPTZ` (UTC), server defaults.
  - Deterministic constraint naming (`pk_`, `uq_`, `fk_`, `ix_`, `ck_`) so migrations are reviewable.
  - Explicit indexes and constraints. No implicit ORM-only rules.
- Separate databases: `kvl_ai_call` (dev) and `kvl_ai_call_test` (automated tests; created by `infra/docker/postgres/init`).
- **No schema change without a migration.** Production changes only through the deploy pipeline (ADR-006).

## Phase 1 schema

Only `app_metadata` (non-secret key/value metadata, seeded with a `schema_foundation` marker). Auth, tenant and CRM tables belong to their phases. No speculative schema.

## Migration standards

- Reversible `downgrade()` wherever practical. Irreversible migrations must say so in the docstring and need review.
- Tests check upgrade → downgrade → upgrade on a clean database, **and** that ORM models match migrations with zero autogenerate drift (`tests/test_database.py`).
- Destructive operations (drop column/table, type narrowing) need review and a backup step in the deploy plan.
- File naming: `YYYYMMDD_<rev>_<slug>.py`.

## Deferred

- **pgvector** is deferred to the Phase 9 retrieval ADR.
- An async driver or engine will be adopted if profiling shows threadpool DB calls are a bottleneck.

## Recovery and rollback limits

`alembic downgrade` restores structure, not data that was dropped. The production rollback strategy for data-destructive migrations is restore from backup (ADR-006, verified in Phase 20).
