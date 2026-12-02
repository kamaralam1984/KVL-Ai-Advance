# Development Setup

## Prerequisites

| Tool                | Version used                       | Notes                                                     |
| ------------------- | ---------------------------------- | --------------------------------------------------------- |
| Docker + Compose v2 | 29.x                               | Required for the database (and optionally the full stack) |
| Node.js             | ≥ 22 (verified on 24)              |                                                           |
| pnpm                | 12.21.0                            | `npm i -g pnpm@12.21.0` or `corepack enable`              |
| Python              | ≥ 3.12 (verified on 3.13 and 3.14) |                                                           |

Ports used on the host: **3000** (web), **8000** (API), **5440** (Postgres), **8025** (Mailpit inbox UI), **1025** (Mailpit SMTP). Postgres maps to 5440 rather than 5432 to avoid clashing with a host PostgreSQL. All ports can be overridden via `.env` (`WEB_HOST_PORT`, `API_HOST_PORT`, `POSTGRES_HOST_PORT`).

## Option A: everything in Docker (quickest)

```bash
cp .env.example .env            # optional; compose has safe local defaults
docker compose up -d --build --wait
infra/scripts/smoke.sh          # verifies web, API, DB, auth guard, CSP and CORS
open http://localhost:3000      # → sign in / create an account
```

### First sign-in (Phase 2)

1. Open http://localhost:3000/register and create an account. Passwords need at least 12 characters, and a passphrase works well.
2. Open the confirmation email in **Mailpit**: http://localhost:8025. Every email the app sends locally lands there; nothing reaches real inboxes.
3. Click the link, then sign in. New accounts get the read-only `viewer` role.
4. After sign-in you land on **Workspaces**: create your first workspace (you become its owner), then invite teammates from **Settings → Invitations**. Invitation emails also land in Mailpit.
5. Optional, operators only: grant yourself a **platform** role (security events, workspace suspension). It does not give access to anyone's workspace data:

   ```bash
   docker compose exec api python -m app.cli assign-role --email you@example.com --role platform_owner
   ```

### Skip sign-in while developing (dev auto-login)

Set in the repo-root `.env`, then `docker compose up -d --wait`:

```bash
DEV_AUTO_LOGIN=true
DEV_AUTO_LOGIN_EMAIL=you@example.com   # optional; default dev@kvl.local (created if missing)
```

Signed-out visitors are sent to `GET /api/v1/auth/dev-login`, which signs them in as that account. An unverified account is marked verified, gets a workspace (as owner) if it has none, and gets the `platform_owner` role. Signing out shows the normal login form. **Development only:** the API refuses to start with `DEV_AUTO_LOGIN=true` in staging/production, and the endpoint returns 404 when the flag is off. Set `DEV_AUTO_LOGIN=false` to use the real login again. E2E tests need it off: they register and sign in through the real flow.

Stop: `docker compose down` (keeps data) · `docker compose down -v` (deletes local DB volume).

## Option B: database in Docker, apps on the host (best for development)

```bash
# 1. Database + local email catcher
docker compose up -d postgres mailpit

# 2. API
cd apps/api
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env                       # points at localhost:5440
.venv/bin/alembic upgrade head             # run migrations
.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000

# 3. Web (new terminal, repo root)
pnpm install
pnpm --filter @kvl/web dev                 # http://localhost:3000 (proxies /api/v1 → API_INTERNAL_URL, default localhost:8000)
```

## Common commands

| Task                                   | Command                                                                                                   |
| -------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| Install JS deps                        | `pnpm install`                                                                                            |
| Install API deps                       | `cd apps/api && .venv/bin/pip install -e ".[dev]"`                                                        |
| Start services                         | `docker compose up -d --build --wait`                                                                     |
| Run web (dev)                          | `pnpm --filter @kvl/web dev`                                                                              |
| Run API (dev)                          | `cd apps/api && .venv/bin/uvicorn app.main:create_app --factory --reload`                                 |
| Migrate                                | `cd apps/api && .venv/bin/alembic upgrade head`                                                           |
| New migration                          | `cd apps/api && .venv/bin/alembic revision --autogenerate -m "describe change"` (review the file!)        |
| Roll back one                          | `cd apps/api && .venv/bin/alembic downgrade -1`                                                           |
| Migration status                       | `cd apps/api && .venv/bin/alembic current`                                                                |
| Tests                                  | see [testing.md](testing.md)                                                                              |
| Lint / format (web)                    | `pnpm --filter @kvl/web lint` · `pnpm format`                                                             |
| Lint / format (API)                    | `cd apps/api && .venv/bin/ruff check . && .venv/bin/ruff format .`                                        |
| Type check                             | `pnpm --filter @kvl/web typecheck` · `cd apps/api && .venv/bin/mypy app`                                  |
| Stop                                   | `docker compose down`                                                                                     |
| Reset dev DB (destructive, local only) | `infra/scripts/reset-dev-db.sh`                                                                           |
| Grant a platform role (operator)       | `docker compose exec api python -m app.cli assign-role --email … --role platform_owner`                   |
| Clear rate-limit counters (local only) | `docker compose exec postgres psql -U kvl -d kvl_ai_call -c "truncate rate_limit_buckets"`                |
| Secret scan                            | `docker run --rm -v "$PWD":/repo:ro zricethezav/gitleaks:v8.28.0 dir /repo --config /repo/.gitleaks.toml` |

## Migrations

- Migrations live in `apps/api/migrations/versions/`. `DATABASE_URL` decides the target.
- Always review autogenerated migrations. Add a `downgrade()`. Mark irreversible steps in the docstring.
- Run `pytest` with `KVL_TEST_DATABASE_URL` set before pushing. The suite checks up/down/up and model ↔ migration drift.
- In Docker, the `migrate` service runs `alembic upgrade head` before the API starts.

## Troubleshooting

- **`/ready` returns 503, `database: OperationalError`**: Postgres isn't running or `DATABASE_URL` is wrong. Run `docker compose ps postgres`.
- **Web shows "API offline" or "Can't verify your session"**: the web server can't reach the API at `API_INTERNAL_URL` (default `http://localhost:8000`; `http://api:8000` in compose).
- **Sign-in returns 403 `origin_not_allowed`**: the browser origin isn't listed in the API's `CORS_ORIGINS`.
- **No confirmation email**: check Mailpit (http://localhost:8025) and the API logs for `email_delivery_failed`. On the host, the API sends to `localhost:1025`.
- **`/ready` shows `database_isolation: unavailable`**: the API is connecting as a role that bypasses row-level security. Keep `DATABASE_RUNTIME_ROLE=kvl_app` (default), and make sure migration 0003 ran (it creates the role).
- **429 "Too many attempts" while testing**: limits are real in development too. Wait for the window, or clear `rate_limit_buckets` (command above, local only).
- **Port already in use**: override the host port in `.env`.
- **Test DB missing** (volume created before the init script existed): `docker compose exec postgres createdb -U kvl kvl_ai_call_test`.
