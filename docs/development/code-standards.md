# Code Standards

## General

- Stay within the current phase's scope. Record deviations in the phase report.
- No fake data presented as real. Placeholders are labelled with the phase that delivers them.
- Every visible control works, or is disabled with a reason (`disabledReason` on `Button`/`IconButton`/`Toggle`).
- No secrets in git, logs, API responses or `NEXT_PUBLIC_*` variables.
- Schema changes only via Alembic migrations.

## TypeScript / React (`apps/web`)

- `strict` + `noUncheckedIndexedAccess`. No `any`; use `unknown` and narrow it.
- Server Components by default. `"use client"` only where needed.
- Folders: `components/ui` (primitives, no business logic), `components/shell` (layout), `features/<area>` (feature UI and state), `lib/` (api client, config, utilities).
- Call the API only through `lib/api/client.ts`. Parse responses with Zod contracts.
- Styling: Tailwind utilities and design tokens (`styles/tokens.css`). No raw hex colours in components, except inside self-contained illustrations (machine panel).
- Accessibility: label every control, keep keyboard focus visible, never use colour alone, respect `prefers-reduced-motion`.
- Formatting: Prettier (`.prettierrc.json`). Lint: `eslint .` must pass with zero warnings.

## Python (`apps/api`)

- Python ≥ 3.12, fully type-annotated. `mypy --strict` must pass.
- Ruff for lint (E, F, W, I, B, UP, S, N, SIM, RUF) and formatting (line length 100).
- Layers: `api/` (HTTP only) → `services/` → `repositories/` → `db/`.
- Raise `AppError` subclasses for expected errors. Never return raw exception text to clients.
- Logging: `logger.info("event_name", extra={...})` with snake_case event names. Never log secrets, tokens, full phone numbers, audio or transcripts. The redaction list lives in `app/core/logging.py`.
- Config: add settings to `Settings` with validation. Never read `os.environ` directly.

## Git

- Branch from `main`: `phase-01/<topic>`, `fix/<topic>`.
- Commit messages are imperative and scoped: `api: add readiness endpoint`.
- PRs need green CI and a description listing scope, tests and any deviations.
