# AI agent endpoints (Phase 10)

Base: `/api/v1/tenants/{tenant_id}/agents`. All writes need a trusted origin and the CSRF header. Errors use the standard envelope (`error.code`). Design: [ADR-1001](../architecture/decisions/ADR-1001-agent-builder.md).

| Method & path                    | Permission       | Notes                                                                                                                      |
| -------------------------------- | ---------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `GET /catalog`                   | `agents.view`    | Only implemented capabilities: languages (with quality status), tools (`[]`), handoff actions, field types, defaults       |
| `GET /?status=&q=`               | `agents.view`    | Lists agents (archived only when `status=archived`)                                                                        |
| `POST /`                         | `agents.manage`  | `{name, description?}`. Creates a draft with safe defaults                                                                 |
| `GET /{id}`                      | `agents.view`    | Detail: draft `configuration`, `draft_revision`, `validation_report`, `compiled_instructions`                              |
| `PATCH /{id}`                    | `agents.manage`  | Name / description                                                                                                         |
| `PUT /{id}/configuration`        | `agents.manage`  | `{revision, configuration}`. Stale revision → **409 `agent_revision_conflict`**. Rate limit `agent_save_user` (600/h)      |
| `POST /{id}/validate`            | `agents.manage`  | Runs validation and stores the report against the current revision                                                         |
| `POST /{id}/preview`             | `agents.manage`  | `{message, history≤6}`. No calls, tools or CRM writes. Generates a reply only when `ANTHROPIC_API_KEY` is set (60/h)       |
| `GET /{id}/versions`             | `agents.view`    | Immutable published versions, newest first                                                                                 |
| `GET /{id}/versions/{vid}`       | `agents.view`    | Version with configuration, validation report and change summary                                                           |
| `GET /{id}/diff?from=&to=`       | `agents.view`    | Field-level diff; `to` omitted = current draft                                                                             |
| `POST /{id}/publish`             | `agents.publish` | `{revision, acknowledge_warnings}`. Needs a validated, unchanged draft; blocked checks refuse; warnings need acknowledging |
| `POST /{id}/rollback`            | `agents.publish` | `{version_id}`. Creates a **new** version copying the old configuration (history is never rewritten)                       |
| `POST /{id}/disable` · `/enable` | `agents.manage`  | Disabled agents refuse new calls; in-progress calls keep their pinned version                                              |
| `POST /{id}/duplicate`           | `agents.manage`  | `{name}`. Copies the draft into a new agent                                                                                |
| `POST /{id}/archive`             | `agents.manage`  | Read-only afterwards                                                                                                       |
| `DELETE /{id}`                   | `agents.manage`  | Only agents never published (published ones are kept for call history)                                                     |

**Voice integration:** `POST /tenants/{tid}/voice/test-calls` accepts `agent_id`. The published version is resolved and pinned to the voice session (`agent_id`, `agent_version_id`). Its disclosure, instructions, language, knowledge collections and handoff rules replace the ad-hoc fields.

**Audit events:** `agent.created`, `agent.updated` (metadata and draft saves), `agent.validated`, `agent.published`, `agent.rolled_back`, `agent.disabled`, `agent.enabled`, `agent.archived`, `agent.deleted`, `agent.duplicated`, plus `voice.handoff_requested`.
