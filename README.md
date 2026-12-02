# KVL AI CALL

AI calling, CRM, telephony and automation platform, built as a professional telecom control center.

> **Status: Phase 14 (Auto Dialing Engine) built; Phase 15 next.** Accounts, isolated workspaces, a real-data Control Center, a tenant-isolated CRM, a provider-agnostic telephony layer (encrypted credentials, live connection tests, number sync, signed idempotent webhooks; Twilio adapter), and a manual dialer: phone-bridge and browser-softphone calls through policy checks, live call state, notes, outcomes, callbacks, recent calls, favorites and CRM timeline links; and an AI voice engine (Deepgram STT, Claude, ElevenLabs TTS over Twilio Media Streams) with barge-in, policy guardrails, opt-out handling and a session monitor; and a tenant-isolated knowledge base (PDF/DOCX/CSV/HTML/Markdown/text ingestion, pgvector + full-text hybrid search) that AI calls cite as fenced evidence; and an AI agent builder (structured configuration, validation, preview, immutable versions with publish/rollback, version-pinned calls and deterministic handoff); and a Voice Studio (premade provider voices, capability-driven knobs, telephone-quality previews with quotas, immutable voice profile versions pinned to agents and calls); and an AI Call Testing Lab (text and push-to-talk voice simulation on the real runtime contract, scenarios, deterministic evaluation with critical failures, worker-run regression suites and version comparison, never placing calls); and a Campaign Manager (consent-safe audience snapshots from the CRM, schedules and attempt policies, readiness checks across agents, voices, knowledge and test evidence, approval workflow with invalidation, and an approval-gated hand-off); and an auto dialer that executes approved campaigns (dry run, idempotent start, leased job queue, live consent/DNC/contact-window revalidation before every call, AI calls on the pinned agent and voice versions, signed provider callbacks to outcomes, bounded retries, pause/resume/drain/cancel and emergency stops, workspace and platform limits, and a live console with real meters).
> Roadmap: [`phase/KVL_AI_CALL_MASTER_ROADMAP.md`](phase/KVL_AI_CALL_MASTER_ROADMAP.md) · Reports: [Phase 1](docs/phase-reports/phase-01-completion-report.md) · [Phase 2](docs/phase-reports/phase-02-completion-report.md) · [Phase 3](docs/phase-reports/phase-03-completion-report.md) · [Phase 4](docs/phase-reports/phase-04-completion-report.md) · [Phase 5](docs/phase-reports/phase-05-completion-report.md) · [Phase 6](docs/phase-reports/phase-06-completion-report.md) · [Phase 7](docs/phase-reports/phase-07-completion-report.md) · [Phase 8](docs/phase-reports/phase-08-completion-report.md) · [Phase 9](docs/phase-reports/phase-09-completion-report.md) · [Phase 10](docs/phase-reports/phase-10-completion-report.md) · [Phase 11](docs/phase-reports/phase-11-completion-report.md) · [Phase 12](docs/phase-reports/phase-12-completion-report.md) · [Phase 13](docs/phase-reports/phase-13-completion-report.md) · [Phase 14](docs/phase-reports/phase-14-completion-report.md)

## Stack

Next.js 16 · React 19 · TypeScript 6 · Tailwind 4 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 17 · Docker Compose · GitHub Actions. See [ADRs](docs/architecture/decisions/).

## Quick start

```bash
docker compose up -d --build --wait     # postgres → migrate → mailpit → api → web
infra/scripts/smoke.sh                  # verify the stack
```

- Web: http://localhost:3000 (create an account → confirm via Mailpit → sign in, or skip sign-in locally with `DEV_AUTO_LOGIN=true`, see [setup](docs/development/setup.md))
- Local email inbox (Mailpit): http://localhost:8025
- After sign-in: create a workspace (you become its owner) and invite teammates from Settings
- Operators only: `docker compose exec api python -m app.cli assign-role --email you@example.com --role platform_owner`
- API: http://localhost:8000/api/v1/health · docs at `/api/v1/docs` (dev only)
- Stop: `docker compose down` (add `-v` to delete local data)

For host-based development (hot reload), migrations and all commands, see **[docs/development/setup.md](docs/development/setup.md)**.

## Repository layout

```text
apps/web        Next.js frontend: shell, design system, auth pages, same-origin API proxy
apps/api        FastAPI backend: config, logging, errors, health, auth, RBAC, migrations
packages/config Shared TypeScript config
infra/          Postgres init, smoke and dev-DB reset scripts
docs/           Architecture/ADRs, development, product, API docs, phase reports
phase/          Roadmap and phase specifications
```

## Tests

```bash
cd apps/api && .venv/bin/pytest -q                       # API (set KVL_TEST_DATABASE_URL for DB tests)
pnpm --filter @kvl/web test                              # web unit/component
pnpm --filter @kvl/web test:e2e                          # Playwright against a running stack
```

Details: [docs/development/testing.md](docs/development/testing.md).

## Documentation

- [System overview](docs/architecture/system-overview.md)
- [Code standards](docs/development/code-standards.md)
- [Design system](docs/product/design-system.md) (live at `/design-system`)
- [Phase 1 scope](docs/product/phase-1-scope.md)
- [Health endpoints](docs/api/health-endpoints.md) · [Auth & security endpoints](docs/api/auth-endpoints.md)
- [Security controls](docs/security/README.md) · [Permission catalog](docs/security/permissions.md) · [Cross-tenant test plan](docs/security/cross-tenant-test-plan.md)
- CRM: [guide & API](docs/crm/README.md) · [test plan](docs/testing/crm-test-plan.md)
- Telephony: [guide](docs/telephony/README.md) · [API](docs/api/telephony-endpoints.md) · [test plan](docs/testing/telephony-test-plan.md)
- Dialer: [ADR-701](docs/architecture/decisions/ADR-701-dialer-audio-channels.md) · [API](docs/api/dialer-endpoints.md) · [test plan](docs/testing/dialer-test-plan.md)
- AI agents: [guide](docs/agents/README.md) · [ADR-1001](docs/architecture/decisions/ADR-1001-agent-builder.md) · [API](docs/api/agents-endpoints.md) · [test plan](docs/testing/agents-test-plan.md)
- Knowledge base: [guide](docs/knowledge/README.md) · [ADR-901](docs/architecture/decisions/ADR-901-knowledge-base-architecture.md) · [API](docs/api/knowledge-endpoints.md) · [test plan](docs/testing/knowledge-test-plan.md)
- AI voice engine: [guide](docs/voice/README.md) · [ADR-801](docs/architecture/decisions/ADR-801-voice-engine-architecture.md) · [API](docs/api/voice-endpoints.md) · [test plan](docs/testing/voice-test-plan.md)
- Control Center: [overview](docs/dashboard/control-center-overview.md) · [metric definitions](docs/dashboard/metric-definitions.md) · [API](docs/dashboard/dashboard-api.md) · [refresh strategy](docs/dashboard/dashboard-refresh-strategy.md) · [app shell](docs/ui/app-shell.md)
- Multi-tenancy: [model](docs/architecture/tenant-model.md) · [isolation](docs/architecture/tenant-isolation.md) · [context](docs/architecture/tenant-context.md) · [developer checklist](docs/development/tenant-aware-development.md) · [endpoints](docs/api/tenant-endpoints.md)

## Ground rules

No fake live data. No dead buttons (disable with a reason instead). No secrets in git. Schema changes only via migrations. Phases are completed and signed off in order.
