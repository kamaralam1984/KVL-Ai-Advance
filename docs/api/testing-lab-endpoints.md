# Testing Lab API (Phase 12)

Base path: `/api/v1/tenants/{tenant_id}/testing`. Every route is tenant-scoped through RLS, checks RBAC on the server and uses the standard error envelope. Writes need CSRF and a trusted origin.

| Method & path | Permission | Notes |
| --- | --- | --- |
| `GET /overview`, `GET /capabilities`, `GET /agents` | `testing.view` | Measured counts (7 days); honest capability flags; agents with their immutable versions |
| `POST /configurations/validate` | `testing.view` | Snapshot preview for `{agent_id, version_id?, use_draft, llm_model, scenario_id?}` |
| `POST /sessions` | `testing.run` | Needs `acknowledge_safety: true`. `use_draft` also needs `agents.manage`. Creates the snapshot and speaks the disclosure. Over quota returns 429 `testing_quota` |
| `GET /sessions`, `GET /sessions/{id}` | `testing.view` | Filters: `status`, `mode`, `agent_id`, `q`. Detail includes snapshot, turns, metrics, latest evaluation, script progress and capabilities |
| `POST /sessions/{id}/turn` `{text}` | `testing.run` | One caller message through the simulator |
| `POST /sessions/{id}/next-scripted` | `testing.run` | Next line of the pinned scenario script |
| `POST /sessions/{id}/voice-turn` (multipart `audio`) | `testing.run` | Push-to-talk: Deepgram pre-recorded STT, then a turn. Without a key returns 503 `testing_stt_unavailable` |
| `GET /sessions/{id}/turns/{n}/audio` | `testing.run` | Agent turn as telephone-format WAV (pinned voice profile). Not stored |
| `POST /sessions/{id}/stop`, `/reset` | `testing.run` | Reset clears the conversation and keeps the snapshot |
| `GET /sessions/{id}/events`, `/retrieval` | `testing.view` | Safe metadata only: no secrets, no raw audio, no chain-of-thought |
| `POST /sessions/{id}/evaluate` | `testing.run` | Rubric `kvl-det-1` |
| `POST /evaluations/{id}/override` `{status, reason≥10}` | `testing.review` | Audited |
| `POST/GET /sessions/{id}/annotations` | run / view | Labels: note, good/bad reply, missing/irrelevant/conflicting/outdated knowledge |
| `GET /sessions/{id}/export` | `testing.export` | JSON marked as simulation; audited; honours the workspace `export_enabled` setting |
| `DELETE /sessions/{id}` | `testing.delete` | Audited |
| `GET/POST /scenarios`, `GET/PATCH /scenarios/{id}` | view / `testing.scenarios.manage` | `PATCH` needs `version` (409 `scenario_version_conflict`). Each save is a new immutable version |
| `POST /scenarios/{id}/validate · activate · archive · duplicate`, `GET /scenarios/{id}/versions` | view / manage | Activate requires no blocked checks |
| `GET/POST /suites`, `GET/PATCH /suites/{id}` | view / manage | `scenario_ids`, `configuration: {llm_model, max_attempts}` |
| `POST /suites/{id}/runs` `{agent_id, version_id?, baseline_run_id?, idempotency_key}` | `testing.run` | Returns 201, or 200 for a repeated key (same run) |
| `GET /suites/{id}/runs`, `GET /suite-runs/{id}` | `testing.view` | Run detail includes cases and a live summary |
| `POST /suite-runs/{id}/cancel` | `testing.run` | Queued cases become cancelled; a running case stops between turns |
| `GET /suite-runs/{id}/report?format=csv\|json` | `testing.export` | Marked as simulation; audited |
| `GET /compare?baseline=&candidate=` | `testing.view` | Per-scenario change, comparability warnings and a sample-size note |
| `GET /settings`, `PUT /settings` | view / `testing.delete` | Retention days (1–365), transcript storage, exports, rubric weights |
