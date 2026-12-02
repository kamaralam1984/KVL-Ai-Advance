# Workflows guide (Phase 17)

Open **Automation** (`/workflows`).

1. **Create** a workflow, then in the builder choose the trigger (event, schedule, signed webhook, manual) and an optional filter.
2. **Steps:** condition (true / false / missing), branch, action, delay, approval, wait for event, end. Each step names where to go next; loops are not allowed.
3. The draft **autosaves**; the validation panel lists errors and warnings. **Test** runs the draft on sample data without doing anything.
4. **Publish** creates a new immutable version (sensitive actions need confirmation). **Roll back** publishes an older version as a new one. The rocker switch pauses / resumes.
5. **Executions** shows every run with its steps, decisions and errors; cancel or replay failed runs. **Approvals** is the inbox for approval steps. **Endpoints** registers https destinations (signing secret shown once). **My notifications** shows in-app messages.

Inbound webhook signing: `X-KVL-Timestamp` (unix seconds), `X-KVL-Signature: sha256=HMAC_SHA256(secret, timestamp + "." + body)`, `X-KVL-Event-Id` (unique).
