# ADR-006 — Deployment & Environment Strategy

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29

## Environments

| Env           | Purpose                     | How it runs                                                                  | Data                          |
| ------------- | --------------------------- | ---------------------------------------------------------------------------- | ----------------------------- |
| `development` | Local work                  | `docker compose` (all services) or host-run API/web against compose Postgres | Disposable local volume       |
| `test`        | Automated tests / CI        | pytest with `APP_ENV=test`; GitHub Actions Postgres service                  | Disposable, recreated per run |
| `staging`     | Pre-production verification | Same container images as production; managed Postgres                        | Synthetic or anonymised only  |
| `production`  | Live (Phase 20)             | Container platform TBD at Phase 20                                           | Real data, backed up          |

`APP_ENV` selects behaviour. Staging and production enforce https-only, explicit CORS origins and disabled API docs (validated in `Settings`).

## Configuration and secrets

- All config comes from environment variables, validated at startup (API: pydantic-settings; web: Zod).
- `.env.example` files hold **placeholders only**. Real `.env` files are git-ignored.
- Staging/production secrets live in the platform secret manager (e.g. cloud secret store or GitHub Environments secrets) and are injected at runtime. They are never baked into images or `NEXT_PUBLIC_*` variables.
- **Rotation:** DB credentials and provider keys can be rotated without code change (restart picks up new env). Access is limited to deploy automation and named maintainers. Rotation procedure is formalised in Phase 20.

## Build and deploy

1. CI (`.github/workflows/ci.yml`) runs lint, types, unit, DB/migration tests, build and dependency audit, then a docker-compose stack smoke test plus Playwright.
2. Images are built per commit and tagged with the git SHA; `BUILD_VERSION`/`BUILD_COMMIT` are injected and exposed by `/api/v1/version`.
3. **Migrations** run as a separate one-shot step (`migrate` service / job: `alembic upgrade head`) **before** new API containers take traffic. Migrations must be backward-compatible with the previous app version (expand → migrate → contract).
4. Staging deploy is automatic from `main` (to be wired when staging infrastructure exists). Production deploy is manual approval of a staging-verified SHA.

## Rollback

- **App:** redeploy the previous image SHA.
- **Schema:** forward-fix by default. `alembic downgrade` only for reversible migrations verified in staging. Data-destructive changes need a pre-deploy backup and restore plan.
- Readiness (`/api/v1/ready`) gates traffic, so a release whose DB is unreachable never receives requests.

## Status in Phase 1

Local and CI environments are implemented. Staging/production infrastructure is **not provisioned** (out of Phase 1 scope); this ADR fixes the rules they must follow.
