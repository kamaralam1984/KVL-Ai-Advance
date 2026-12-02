# ADR-003 — Backend: FastAPI (Python)

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29

## Context

Later phases are AI and voice heavy: streaming STT/TTS, LLM orchestration, RAG and embeddings. The Python ecosystem is strongest there.

## Decision

A single **FastAPI** service (`apps/api`). No second backend framework.

| Concern               | Choice                                                             |
| --------------------- | ------------------------------------------------------------------ |
| Runtime               | Python ≥ 3.12 (CI and containers: 3.13; dev also verified on 3.14) |
| Framework             | FastAPI 0.165 + Uvicorn, application factory `app.main:create_app` |
| Validation and config | Pydantic v2 + pydantic-settings                                    |
| ORM / migrations      | SQLAlchemy 2.1 + Alembic (see ADR-004)                             |
| Driver                | psycopg 3                                                          |
| Lint / format / types | Ruff, mypy `--strict`                                              |
| Tests                 | pytest + FastAPI TestClient                                        |

### API conventions

- **Versioning:** every route is under `/api/v1`. Breaking changes go to a new version prefix.
- **Validation:** Pydantic request/response models. Response models are explicit (`response_model=`).
- **Error format:** every error, including 404, 422 and unhandled 500, returns
  `{"error": {"code", "message", "request_id", "details?"}}`. Messages are client-safe. Internals are logged, never returned.
- **Correlation:** `X-Request-ID` is accepted if well-formed (`[A-Za-z0-9._-]{8,128}`), otherwise generated. It is echoed in the response and attached to every log line.
- **Configuration:** `app/core/config.py` validates all settings at startup and fails fast. Secrets are `SecretStr`. Staging/production reject wildcard or plain-http CORS.
- **Health:** `/health` (liveness, no dependencies), `/ready` (dependencies; 503 if not ready), `/version`. See `docs/api/health-endpoints.md`.
- **Docs:** OpenAPI at `/api/v1/docs` only in `development`/`test`.
- **Logging:** structured JSON to stdout with sensitive-key redaction (see `app/core/logging.py`).

### Async and background-work boundaries

- Endpoints are `async` when they await I/O. Blocking DB calls run in the threadpool (sync SQLAlchemy engine for now).
- Long-running work (imports, document processing, campaign dialling, post-call analysis) must **not** run inside request handlers. A job queue (Redis-backed worker) will be introduced when the first such feature arrives (Phase 5 imports), with its own ADR.
- Real-time audio streaming (Phase 8) will likely need a dedicated async service. That will be decided by a Phase 8 ADR.

## Consequences

- - Best AI/voice library support. Automatic OpenAPI. Strong typing.
- − Contracts are duplicated in TypeScript (see ADR-001).
