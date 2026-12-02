# ADR-001 — Repository Strategy: Monorepo

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29
- **Phase:** 01

## Context

KVL AI CALL has a web frontend, a Python API, and (from later phases) workers, provider adapters and shared contracts. A small team will change frontend and backend together in most phases, and API contracts must stay in sync.

## Decision

Use a single **monorepo**:

```text
apps/web          Next.js frontend (pnpm workspace package @kvl/web)
apps/api          FastAPI backend (Python project, own venv/pyproject)
packages/config   Shared TypeScript config (@kvl/config)
infra/docker      Container support files (Postgres init)
infra/scripts     Smoke test, safe dev-DB reset
docs/             Architecture, ADRs, development, product, API docs
phase/            Roadmap and phase specifications (source of truth for scope)
.github/workflows CI
```

- JavaScript packages are managed by a **pnpm workspace** (`pnpm-workspace.yaml`). The Python API is deliberately _not_ a pnpm package; it has its own `pyproject.toml` and is driven by CI and docs.
- `packages/ui` and `packages/types` from the spec's suggested layout are **not created yet**. There is only one frontend consumer, so UI primitives live in `apps/web/components/ui` and API contracts in `apps/web/lib/api/contracts.ts`. They move into packages once a second consumer exists. This avoids speculative package boundaries.

## Package boundaries

- `apps/web` must reach the API only through `lib/api/client.ts`, never via ad-hoc `fetch`.
- `apps/api` layers: `api/` (HTTP) → `services/` (business logic) → `repositories/` (data access) → `db/`. Endpoints must not run SQL directly once real domain logic exists (Phase 2+).
- Shared config only flows downward (`packages/*` → `apps/*`).

## Deployment

Each app builds its own container image from the same commit (`apps/api/Dockerfile`, `apps/web/Dockerfile`). Images are versioned by commit SHA (`BUILD_COMMIT`). Images deploy independently, but CI tests them together (see ADR-006).

## Consequences

- - Atomic changes across API and UI. One CI pipeline. One place for docs and ADRs.
- - Contract drift between frontend and backend is visible in a single PR.
- − Two toolchains (Node and Python) in one repo. Mitigated by documented commands and separate CI jobs.
- − Contracts are duplicated by hand (Pydantic ↔ Zod) for now. Revisit OpenAPI-generated types when the API surface grows (Phase 4–5).
