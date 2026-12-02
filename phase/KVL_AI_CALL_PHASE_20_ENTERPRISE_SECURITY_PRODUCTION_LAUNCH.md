# KVL AI CALL — PHASE 20
# Enterprise Security & Production Launch

**Developer Implementation Specification | Final Roadmap Phase**

- **Phase:** 20 of 20
- **Status:** Specification / implementation pending
- **Depends on:** Formal sign-off of Phases 1–19
- **Release principle:** No production launch until mandatory launch gates are evidenced, reviewed and signed off.

## 1. Phase objective

Convert KVL AI CALL from a feature-complete platform into a secure, supportable, observable and recoverable production SaaS.

This phase covers security architecture, identity and tenant isolation, API and integration security, privacy and data protection, infrastructure hardening, CI/CD, observability, incident response, backup and disaster recovery, resilience testing, controlled rollout and final production approval.

This specification is not a certification. Completing it does not automatically establish SOC 2, ISO 27001, PCI DSS or any other certification/compliance status. Such claims require a separately scoped assessment and appropriate professional review.

## 2. Entry criteria

Before final production certification:

1. Phases 1–19 must have passed their acceptance criteria.
2. Phase 3 tenant boundaries and RBAC must be implemented and tested.
3. Phase 6 provider adapters and callback handling must be stable.
4. Phases 8–11 AI runtime, knowledge, agent and voice integrations must be operational.
5. Phases 13–14 campaigns and auto-dialing must enforce consent, suppression, time windows and stop controls.
6. Phase 15 call-center permissions and monitoring controls must be operational.
7. Phase 16 intelligence lifecycle and access controls must be operational.
8. Phases 17–18 workflows and reporting must be permissioned and auditable.
9. Phase 19 billing, usage metering, payment callbacks and entitlements must be tested.
10. Staging must closely mirror production architecture.

Earlier-phase defects must be returned to their owning phase; do not conceal them as Phase 20 work.

## 3. Architecture and implementation rules

First inspect the actual repository and deployed architecture. Reuse existing authentication, tenant middleware, call-state model, provider adapters, queue workers, realtime infrastructure and observability. Do not introduce duplicate systems or migrate frameworks during this phase without an approved change.

Expected architectural boundaries:

- Frontend: existing Next.js App Router, TypeScript, Tailwind CSS and design system.
- Backend: retain the project's established FastAPI/Python or Node service boundaries.
- Data: PostgreSQL with tenant-aware access patterns and reviewed migrations.
- Cache/queues: existing Redis and queue infrastructure, privately networked and access-controlled.
- Realtime: existing websocket/event infrastructure with authorization on every subscription and event.
- Files: private S3-compatible object storage for recordings, exports and documents.
- Integrations: adapter-based telephony, AI and payment providers with isolated credentials.
- Edge: TLS reverse proxy, controlled DNS and suitable WAF/edge protections.
- Operations: centralized logs, metrics, traces, alerts, backup and incident runbooks.

### Non-negotiable rules

- Deny access by default.
- Enforce authorization server-side; hiding a UI control is not authorization.
- Derive tenant context from verified identity and membership, never trust a browser-supplied tenant ID alone.
- Validate tenant ownership for every read, write, export, download, search result, websocket event and background job.
- Never log passwords, tokens, API keys, payment secrets, full auth headers or unnecessary call content.
- Never store raw payment-card data; use hosted/tokenized payment-provider flows.
- Do not expose private recordings or exports using permanent public URLs.
- Audit sensitive and privileged operations.
- Use idempotency for provider callbacks, payments, campaigns and background jobs.
- Fail closed where safe operation cannot be established.

---

## 4. Subphase 20.1 — Security architecture review and threat model

### Objective
Map assets, trust boundaries, attack surfaces and threats before production changes.

### Tasks

**Asset inventory:** list identities, credentials, sessions, tenant records, roles, CRM contacts, phone numbers, call metadata, recordings, transcripts, AI outputs, knowledge files, agent prompts, voice profiles, payment references, invoices, usage events, provider credentials, backups, exports, logs and deployment credentials.

For each asset record:
- Business owner and technical owner.
- Sensitivity classification.
- Storage location and data flow.
- Authorized access paths.
- Retention and deletion rule.
- Encryption and audit requirements.

**Trust-boundary diagrams:** document browser-to-edge, edge-to-services, services-to-database/cache/storage, tenant-to-platform-admin, platform-to-telephony, platform-to-AI, platform-to-payment, public-webhook-to-internal-queue and staging-to-production boundaries.

**Threat modelling:** assess:
- Cross-tenant access and insecure direct object references.
- Privilege escalation and broken permission checks.
- Account takeover, credential stuffing and session theft.
- Secret leakage in source control, logs, browser bundles or build artifacts.
- SQL injection, XSS, CSRF, SSRF, path traversal and unsafe uploads.
- Webhook spoofing, replay and duplicate processing.
- Queue/job tampering and tenant-context leakage.
- Recording, transcript and export exposure.
- Campaign/dialer abuse and bypass of consent or suppression.
- Prompt injection in uploaded knowledge-base documents.
- Payment webhook abuse, duplicate charging and entitlement bypass.
- Denial of service, resource exhaustion and provider outages.
- Insider misuse, backup theft and destructive administrative actions.

### Deliverables and exit gate
- Architecture and data-flow diagrams.
- Asset/data classification register.
- Threat register with severity, owner, mitigation and evidence.
- Security decision log and accepted residual risks.
- Every critical/high threat has an owner and remediation plan.
- No unresolved critical finding is accepted without explicit risk approval and compensating controls.

---

## 5. Subphase 20.2 — Identity, access control and tenant isolation

### Authentication
- Review password hashing and reset flows; use a modern adaptive password hash.
- Rate-limit login, registration, reset, OTP and invitation endpoints.
- Use Secure, HttpOnly and appropriate SameSite cookies for browser sessions.
- Rotate session identifiers after login and privilege changes.
- Revoke sessions on logout, password reset, compromise and authorized admin action.
- If using access/refresh tokens, use short-lived access tokens and controlled refresh-token rotation with reuse detection.
- Make reset/invitation tokens short-lived, one-time and securely stored.
- Enforce MFA for platform administrators; define risk-based MFA policy for tenant admins.
- Provide recovery codes or a documented identity-verified recovery process.

### Authorization and RBAC
- Review every API route, server action, websocket subscription and background task.
- Centralize permission evaluation and resource-level authorization.
- Separate platform-admin permissions from tenant-admin permissions.
- Prevent tenant administrators from granting platform privileges.
- Explicitly permission exports, bulk actions, recordings, transcripts, billing and API-key management.
- Revalidate permissions when delayed jobs execute.
- Support impersonation only with restricted permission, reason, time limit, visible banner and audit trail; prefer read-only access.

### Tenant isolation
- Resolve tenant context from verified user membership and active workspace.
- Validate tenant ownership for every resource operation.
- Include tenant scope in cache keys, object-storage paths, search indexes, queue payloads, websocket rooms and analytics aggregates.
- Use tenant-aware constraints and indexes.
- Evaluate PostgreSQL Row-Level Security as defense in depth; validate connection-pool/session-context behavior.
- Ensure workers cannot reuse a previous job's tenant context.
- Test at least two separate tenants with negative access tests.

### Service identities
- Use separate service/worker identities where practical.
- Grant minimum required privileges.
- Rotate service credentials.
- Never share administrator credentials between people or services.

### Exit gate
Automated negative tests prove tenant A cannot read, change, export or subscribe to tenant B data. Privileged actions have permission checks and audit events. Admin MFA and session revocation are verified. No critical endpoint depends only on frontend visibility.

---

## 6. Subphase 20.3 — Application, API, webhook and integration security

### API controls
- Validate schemas, types, ranges, allowed values and payload sizes at the boundary.
- Apply per-IP, per-account, per-tenant and per-endpoint rate limits as appropriate.
- Limit upload sizes and request-body sizes.
- Use parameterized queries and safe ORM patterns.
- Configure CORS with explicit trusted origins; do not combine wildcard origins with credentials.
- Apply CSRF protections to state-changing cookie-authenticated requests.
- Configure and test CSP, HSTS after HTTPS verification, frame restrictions, MIME sniffing protection and a restrictive referrer policy.
- Return safe error codes and correlation IDs; do not expose stack traces, SQL details, secrets or internal hostnames.
- Validate redirect destinations.
- Protect URL-fetching features against SSRF, including private, loopback, link-local and cloud metadata destinations; revalidate redirects and DNS resolution.

### Webhook controls
For telephony, payment and other inbound webhooks:
- Verify provider signatures using the provider's documented method.
- Verify timestamp freshness where supported.
- Use constant-time signature comparison.
- Reject invalid signatures before processing.
- Deduplicate using provider event IDs/idempotency keys.
- Prevent replay and duplicate side effects.
- Apply strict size and schema validation.
- Retain raw payloads only when necessary, protected and subject to retention.
- Queue lengthy work after authentication and validation.
- Provide an audited, permission-restricted replay tool.

### Telephony and AI integration controls
- Keep API credentials server-side in a secret manager or protected environment.
- Never expose provider keys in frontend bundles or public source maps.
- Scope provider credentials by project, product, IP or permission where supported.
- Validate provider call/account IDs and callback ownership against internal tenant/call records.
- Do not permit arbitrary tenant callback URLs unless an approved SSRF-safe feature supports them.
- Redact phone numbers and sensitive transcript content from logs where feasible.
- Set timeouts, concurrency limits, circuit breakers and bounded fallbacks.
- Treat provider responses, uploaded content and AI output as untrusted.
- AI-generated actions must never bypass application authorization, consent or suppression checks.

### Upload controls
- Allowlist file types and inspect file signatures, not just extensions.
- Generate server-side object names; never trust user-supplied paths.
- Scan files where suitable malware-scanning capability is available.
- Store files outside the web root in private storage.
- Apply tenant quotas and size limits.
- Sanitize filenames and prevent uploaded HTML/SVG/script execution on the main app origin.
- Parse documents in isolated workers with resource and time limits.

### Exit gate
Invalid/replayed webhooks are rejected or deduplicated. Security headers, rate limits, SSRF and upload controls are tested. No integration secret exists in browser bundles or public repositories.

---

## 7. Subphase 20.4 — Data protection, privacy and retention

### Data classification
Define at least:
- **Public:** approved marketing material.
- **Internal:** operational configuration and non-sensitive documentation.
- **Confidential:** customer records, account data, billing metadata and business data.
- **Restricted:** credentials, authentication factors, recordings, transcripts, sensitive personal data and incident evidence.

Assign access, encryption, logging, retention and export rules to each category.

### Encryption
- Enforce HTTPS/TLS for external traffic.
- Use TLS for internal service connections where supported.
- Enable database and object-storage encryption at rest.
- Encrypt sensitive backups and exports.
- Keep encryption keys separate from encrypted data.
- Restrict and audit key-management operations.
- Document key rotation and compromise response.
- Never invent custom cryptographic algorithms.

### Recordings and transcripts
- Document when recording is enabled and which provider/region stores originals.
- Configure consent and disclosure based on applicable jurisdictions and use cases.
- Make recording policy visible to tenant administrators.
- Permission playback, download, transcription and AI analysis independently.
- Issue short-lived signed URLs only after server-side tenant and permission checks.
- Disable public object ACLs.
- Configure retention for recordings, transcripts, summaries and exports.
- Implement legal hold only through an audited, permissioned workflow.
- Propagate deletion to derived artifacts and search indexes under the approved policy, subject to lawful retention/holds.
- Track deletion failures for follow-up.

### Consent and communication safeguards
- Preserve Phase 13/14 consent and suppression controls as hard dependencies.
- Re-check eligibility immediately before every outbound attempt.
- Respect opt-outs, applicable DNC requirements, tenant suppression, global/platform suppression where applicable and allowed calling windows.
- Store consent source, timestamp, purpose and evidence where collected.
- Propagate opt-outs to campaigns, dialer queues, workflows and integrations.
- Never let analytics or AI silently reactivate suppressed contacts.

### Privacy operations
Provide permissioned workflows for data access/export, correction, account/tenant closure, deletion, retention changes and legal hold/release. Each workflow needs identity verification, approval rules, execution status and evidence.

### Exit gate
Classification and retention matrix approved. Recordings/exports are private. Encryption is verified. Deletion is tested end-to-end. Consent and opt-out remain effective during actual dialer execution.

---

## 8. Subphase 20.5 — Infrastructure, network and database hardening

### Environment separation
- Separate development, staging and production databases, buckets, credentials and webhook secrets.
- Prevent staging credentials from accessing production.
- Do not copy production personal data into development without an approved minimized and protected process.
- Validate mandatory configuration at service startup without printing secret values.

### Host and network
- Expose only required public ports.
- Keep databases, Redis, internal APIs and management interfaces private.
- Restrict SSH/admin access to approved operators and trusted access paths.
- Disable unused services and default accounts.
- Prefer key-based SSH and disable password login where operationally supported.
- Apply least-privilege firewall rules.
- Patch OS, reverse proxy, runtime, database and dependencies on a defined schedule.
- Run services as non-root users.
- Set restrictive filesystem permissions for application files, environment files, logs and backups.
- Keep secrets out of shell history and process command-line arguments.

### Database
- Use separate runtime, migration, reporting and operations roles where practical.
- Grant runtime only necessary privileges.
- Restrict network access and enforce TLS where supported.
- Review extensions and privileged functions.
- Test migrations in staging and document rollback/forward-fix plans.
- Add tenant-aware constraints, uniqueness and referential integrity.
- Monitor slow queries, locks, connection exhaustion and storage growth.
- Restore backups into an isolated environment and verify integrity.

### Redis and queues
- Keep Redis private and authenticated.
- Never expose Redis publicly.
- Set memory limits and an eviction policy appropriate to stored data.
- Do not use Redis as the only durable source of business-critical events.
- Protect queue dashboards/admin commands.
- Validate job payloads and tenant context.
- Use bounded retries, dead-letter handling and idempotent consumers.

### Object storage
- Disable public access by default.
- Use least-privilege service identities and bucket policies.
- Validate tenant authorization in the application.
- Enable versioning/recovery controls where appropriate.
- Apply lifecycle rules to temporary files and expired exports.
- Audit administrative access and policy changes.

### Exit gate
Public attack surface is documented and minimized. No database, Redis or internal admin service is unintentionally public. Environments are isolated. Database/storage policies are reviewed. Isolated backup restore succeeds.

---

## 9. Subphase 20.6 — CI/CD, software supply chain and release integrity

### Repository controls
- Protect production branches.
- Require pull requests and independent review for production changes.
- Require CI checks before merge.
- Prevent direct commits to protected branches.
- Restrict repository administration and deploy-token permissions.
- Enable secret scanning; rotate any exposed secret immediately.
- Maintain a dependency-update process.

### Build security
- Lock dependencies using the package manager's lockfile.
- Run dependency vulnerability scans, static analysis and secret scans.
- Generate an SBOM for production releases where tooling supports it.
- Review base images and build artifacts.
- Protect build credentials and use trusted build sources.
- Do not download and execute arbitrary scripts during production deployment.
- Record commit, version, artifact digest and deployment timestamp.

### Suggested pipeline
1. Format and lint.
2. Type checking.
3. Unit tests.
4. Integration tests.
5. Authorization and tenant-isolation tests.
6. Dependency and secret scans.
7. Build frontend/backend artifacts.
8. Image/container scan where applicable.
9. Database migration validation.
10. Staging deployment.
11. Smoke and E2E tests.
12. Release approval.
13. Production deployment.
14. Post-deploy health checks.
15. Rollback or operator-approved recovery if health gates fail.

### Configuration and feature flags
- Validate required environment variables at startup.
- Fail startup if mandatory production configuration is missing.
- Never print secret values.
- Use feature flags for controlled rollout of risky features.
- Restrict and audit production flag changes.
- Keep safe defaults.

### Exit gate
Every release maps to a reviewed commit and artifact. CI blocks required failures. Secret scanning is active. Staging deployment and rollback are demonstrated.

---

## 10. Subphase 20.7 — Observability, audit, incident response and support

### Observability
Collect structured logs, metrics and traces for:
- API availability, latency and errors.
- Authentication failures and suspicious logins.
- Authorization denials and cross-tenant probes.
- Telephony provider connectivity, callbacks and call-state reconciliation.
- Campaign/dialer queue depth, worker lag and stuck jobs.
- AI provider latency, errors, timeouts and usage.
- Payment webhook processing and reconciliation.
- Database pool, query latency, locks and storage.
- Redis availability, memory and queue health.
- Object-storage errors and signed URL issuance.
- Background retries and dead-letter jobs.

Use correlation IDs across API requests, jobs and provider events. Do not log full phone numbers, credentials, recordings, transcripts or unnecessary personal data.

### Alerts
Create actionable alerts for:
- Production outage or elevated 5xx rate.
- Suspicious authentication/authorization activity.
- Repeated cross-tenant access denials.
- Queue backlog or worker failure.
- Provider outage or abnormal call failure rate.
- Payment webhook backlog or reconciliation mismatch.
- Database saturation or storage threshold.
- Backup failure.
- Certificate expiry/TLS failure.
- Critical security findings.
- Unexpected outbound call volume or spend.

Every alert needs severity, owner, response target, runbook and escalation path.

### Audit events
Audit login/security setting changes, role and membership changes, tenant lifecycle, API-key rotation, provider credential changes, recording/transcript access where appropriate, exports, deletion, campaign launch/pause/stop, dialer emergency stop, support access, billing adjustments, retention/legal-hold changes and production configuration/feature-flag changes.

Record actor, tenant context, action, target, timestamp, outcome, correlation ID and reason where required. Ordinary tenant users must not be able to modify platform audit records.

### Incident response
Prepare runbooks for:
- Account takeover.
- Exposed API/provider credential.
- Cross-tenant data exposure.
- Recording/transcript leak.
- Telephony or AI provider outage.
- Unsafe AI output.
- Payment anomaly.
- Database corruption/deletion.
- Ransomware/infrastructure compromise.
- Abnormal outbound calling or consent-control failure.

Each runbook defines detection, containment, evidence preservation, escalation, communication, recovery, validation and post-incident review. Include credential revocation and emergency campaign/dialer stop procedures.

### Support ownership
Define primary/backup on-call contacts, severity levels, escalation route, maintenance policy, customer communication owner and incident commander.

### Exit gate
Dashboards and alerts are live. Critical alert delivery is tested. Audit is searchable and permission-protected. Incident runbooks have owners. A tabletop exercise is completed.

---

## 11. Subphase 20.8 — Backup, disaster recovery, performance and resilience

### Backup policy
Define frequency and retention for PostgreSQL, object storage, recordings/documents, critical configuration, key metadata, audit records and operational metadata. Backups must be encrypted, access-controlled and separated from the primary failure domain where practical.

### Recovery objectives
Obtain explicit approval for:
- **RPO:** maximum acceptable data loss measured in time.
- **RTO:** maximum acceptable service restoration time.

Do not invent targets in code. Propose targets, assess cost/architecture and obtain approval.

### Restore tests
- Restore a database backup into an isolated environment.
- Verify row counts, relationships and tenant boundaries.
- Restore selected object artifacts.
- Verify key availability and access policies.
- Start the application against restored dependencies.
- Measure actual restore duration and data-loss window.
- Recover queue processing without duplicate business actions.
- Reconcile telephony and payment events after recovery.

### Performance tests
Use realistic workloads for concurrent users, CRM search/import/export, realtime dashboards, concurrent calls, call setup rate, campaign throughput, AI jobs, recording upload/playback, usage ingestion, invoicing and report generation.

Measure p50/p95/p99 latency, error rate, CPU, memory, DB connections, queue lag and provider limits. Establish safe capacity and backpressure.

### Failure injection in staging
Test database/Redis outage, provider timeouts, AI rate limits, delayed/duplicate payment callbacks, object-storage failure, worker crash mid-job, websocket reconnect and interrupted deployment. Verify graceful degradation, idempotent recovery and no unauthorized/duplicate call or payment actions.

### Exit gate
RPO/RTO approved. Restore evidence meets approved targets or has an accepted remediation plan. Performance meets agreed thresholds. Critical dependency failures do not cause uncontrolled retries or duplicate side effects.

---

## 12. Subphase 20.9 — Controlled production launch and final sign-off

### Pre-launch checklist

**Product**
- [ ] Phases 1–19 formally signed off.
- [ ] No unresolved critical/high release-blocking defect.
- [ ] Tenant onboarding and closure tested.
- [ ] Billing and entitlement enforcement tested.
- [ ] Campaign/dialer safeguards tested.
- [ ] Call-center, intelligence and reporting permissions tested.

**Security and privacy**
- [ ] Threat model reviewed.
- [ ] Tenant-isolation tests pass.
- [ ] Admin MFA and session revocation verified.
- [ ] API/webhook/upload security tests pass.
- [ ] No known exposed secrets.
- [ ] TLS and security headers verified on production domain.
- [ ] Private storage and signed access verified.
- [ ] Recording, consent, opt-out and retention policies approved.
- [ ] Privacy/deletion workflows tested.
- [ ] Critical/high vulnerabilities remediated or formally risk-accepted.

**Infrastructure and operations**
- [ ] Production/staging separation verified.
- [ ] Firewall/network access reviewed.
- [ ] DB, Redis and storage private and access-controlled.
- [ ] Backups enabled and restore test passed.
- [ ] Monitoring, alerts and dashboards live.
- [ ] Incident/support runbooks published.
- [ ] On-call ownership confirmed.
- [ ] Load/resilience tests completed.
- [ ] Provider limits, spend limits and emergency contacts documented.

**Release**
- [ ] Reviewed commit and artifact identified.
- [ ] Migration and recovery plan reviewed.
- [ ] Rollback/forward-fix plan approved.
- [ ] Smoke tests ready.
- [ ] Feature flags and staged rollout plan ready.
- [ ] Customer communication prepared.
- [ ] Go/no-go meeting completed.

### Launch sequence
1. Freeze non-essential feature changes.
2. Take and verify pre-release backups.
3. Validate production configuration without printing secrets.
4. Apply reviewed migrations.
5. Deploy application and worker artifacts.
6. Run health checks and smoke tests.
7. Verify authentication, tenant switching and authorization.
8. Verify provider connectivity in a controlled test account.
9. Verify AI, recording, webhook and billing flows with approved test data.
10. Enable internal users first.
11. Roll out to a small approved tenant cohort.
12. Monitor errors, latency, call outcomes, queue lag, costs and security alerts.
13. Expand only after the observation window and approval.
14. Keep emergency-stop and rollback operators available during rollout.

### Rollback/stop criteria
Stop rollout, disable the affected feature or roll back if there is confirmed cross-tenant exposure, unauthorized recording/transcript access, auth bypass, consent/opt-out failure, uncontrolled/duplicate outbound calls, payment corruption/duplicate charging, sustained outage, critical data corruption or a release-introduced critical vulnerability.

Do not blindly reverse irreversible data migrations. Use a reviewed forward-fix or compatibility migration when necessary.

### Post-launch observation
Review availability, error rates, suspicious access, tenant denials, call completion, dialer stop controls, provider callbacks, AI errors/spend, billing reconciliation, queue lag, DB health, backups and support incidents. Record severity, owner, workaround, resolution and release impact.

### Required approvals
- Engineering lead: architecture, code, deployment and recovery.
- Security owner: threat remediation, access controls and vulnerability status.
- Product owner: feature acceptance and UX.
- Operations owner: monitoring, runbooks, backups and on-call.
- Business/privacy owner: customer terms, privacy, recording and communications.
- Executive/product sponsor: residual risk and production go/no-go.

### Exit gate
All mandatory checklist items have evidence, no unresolved critical issue remains, high-risk residual issues have written acceptance and owners, rollback/recovery is demonstrated, and formal go-live approval is recorded.

---

## 13. Suggested schema additions

These are logical proposals only. Inspect the current schema and extend existing tables where appropriate; do not create duplicates.

| Area | Suggested entity | Purpose |
|---|---|---|
| Security | `security_findings` | Severity, owner, status and evidence |
| Security | `security_risk_acceptances` | Approved residual risks and expiry |
| Identity | `mfa_enrollments` | MFA and recovery metadata |
| Identity | `session_registry` | Session lifecycle and revocation |
| Access | `privileged_access_events` | Elevated/support access audit |
| Audit | `platform_audit_events` | Append-only security-sensitive events |
| Privacy | `data_subject_requests` | Access/correction/deletion workflow |
| Privacy | `retention_policies` | Retention configuration |
| Privacy | `deletion_jobs` | Deletion across source and derived data |
| Operations | `backup_runs` | Backup status and verification |
| Operations | `restore_tests` | Restore evidence and measured RTO/RPO |
| Operations | `incident_records` | Timeline, severity, owner and resolution |
| Release | `deployment_records` | Commit, artifact digest and environment |
| Release | `release_approvals` | Go/no-go approvals and evidence |

Use UTC timestamps, explicit tenant scope for tenant-owned records, secret references rather than secret values, strict access to audit/security data and documented retention.

## 14. Suggested API/operations interfaces

Adapt to current conventions; do not expose platform security operations to tenant users.

| Endpoint | Purpose | Access |
|---|---|---|
| `GET /api/v1/security/sessions` | List own sessions | Authenticated user |
| `DELETE /api/v1/security/sessions/{id}` | Revoke own session | Session owner |
| `POST /api/v1/security/mfa/enroll` | Begin MFA enrollment | Authenticated user |
| `POST /api/v1/security/mfa/verify` | Verify enrollment | Authenticated user |
| `GET /api/v1/admin/security/findings` | Review findings | Platform security role |
| `POST /api/v1/admin/security/findings/{id}/status` | Update finding | Platform security role |
| `GET /api/v1/admin/audit-events` | Search audit events | Restricted platform role |
| `POST /api/v1/admin/tenants/{id}/revoke-sessions` | Revoke tenant sessions | Platform security role |
| `POST /api/v1/admin/credentials/{id}/rotate` | Start credential rotation | Restricted operator |
| `GET /api/v1/admin/operations/health` | Internal dependency health | Operations role |
| `GET /api/v1/admin/operations/backups` | Backup status | Operations role |
| `POST /api/v1/admin/operations/restore-tests` | Record/trigger approved restore test | Operations role |
| `GET /api/v1/admin/incidents` | Incident register | Incident/security role |
| `POST /api/v1/admin/incidents` | Create incident | Authorized operator |
| `GET /api/v1/admin/releases` | Deployment history | Operations role |
| `POST /api/v1/admin/releases/{id}/approve` | Record release approval | Authorized approver |

Every endpoint needs server-side authorization, scope validation, safe errors and audit logging. Some operations should remain internal-only rather than public HTTP routes.

## 15. Frontend scope

Suggested additions to the existing app:

```text
src/
  app/
    (app)/
      settings/
        security/
          sessions/
          mfa/
        privacy/
          data-requests/
          retention/
    (platform-admin)/
      security/
        overview/
        findings/
        audit/
        access-review/
      operations/
        health/
        backups/
        incidents/
        releases/
  components/
    security/
    privacy/
    audit/
    operations/
  lib/
    permissions/
    security/
    audit/
```

UX requirements:
- Premium, practical operations-console design consistent with the current design system.
- Avoid generic AI gradients, decorative security animations and misleading green “secure” indicators.
- Show last-verified time and actual check status.
- Distinguish `Passed`, `Failed`, `Not tested`, `Needs review` and `Risk accepted`.
- Never show secret values after creation; show masked identifiers and rotation status.
- Destructive actions require clear confirmation, reason and permission.
- A setting toggle alone must not imply a control is effective; show verified effective configuration.

## 16. Backend and infrastructure scope

Suggested logical modules; align with the real repository and reuse existing modules:

```text
backend/
  security/
    authentication/
    sessions/
    mfa/
    authorization/
    tenant_isolation/
    secrets/
    rate_limits/
  privacy/
    classification/
    retention/
    deletion/
    data_requests/
  audit/
    events/
    policies/
  integrations/
    webhook_verification/
    provider_credentials/
  operations/
    health/
    backups/
    restore_tests/
    incidents/
    releases/
  tests/
    security/
    tenant_isolation/
    resilience/
    release_gates/
infra/
  environments/
    staging/
    production/
  deployment/
  monitoring/
  backup/
  runbooks/
```

Do not duplicate existing authentication, tenant middleware, provider adapters, queue workers or telemetry modules.

## 17. Required test strategy

### Unit tests
- Permission evaluation and deny-by-default behavior.
- Session expiry, rotation and revocation.
- Webhook signature and replay validation.
- Retention/deletion policy evaluation.
- Secret/configuration validation.
- Audit event creation and redaction.
- Rate-limit behavior.

### Integration tests
- Authentication and MFA.
- Tenant isolation across DB, cache, storage, search and realtime.
- Provider webhook verification/idempotency.
- Recording/transcript authorization.
- Payment callback reconciliation.
- Queue worker tenant-context isolation.
- Backup metadata and restore workflow.

### End-to-end tests
- Tenant admin invites a limited-role user.
- User cannot access another tenant's resource by changing an ID.
- Revoked session stops working.
- Unauthorized user cannot download a recording or export.
- Credential rotation invalidates old credentials.
- Opted-out contact cannot be dialed by a queued campaign.
- Invalid/replayed webhook cannot create duplicate call/payment effects.
- Tenant closure follows approved retention/deletion workflow.
- Production smoke test and rollback rehearsal pass.

### Security and resilience
Run SAST, dependency and secret scans, DAST against staging, OWASP-oriented web/API tests, manual authorization/IDOR tests, SSRF/upload tests, webhook replay tests, infrastructure review, load/soak tests, queue recovery, provider failure tests and backup restoration. Use an independent penetration test before broad enterprise security claims or where risk requires it.

## 18. Production metrics

Numerical thresholds must be approved based on expected traffic, provider contracts and service objectives; do not invent arbitrary targets.

| Category | Metrics |
|---|---|
| Availability | API success rate, uptime, health status |
| Latency | API p50/p95/p99 and workflow latency |
| Security | Critical/high findings, suspicious logins, cross-tenant denials |
| Identity | Privileged-user MFA coverage, session revocation success |
| Telephony | Call setup success, provider errors, callback lag |
| Dialer | Queue lag, duplicate attempts, emergency-stop latency |
| AI | Provider errors, timeouts, processing lag and spend |
| Billing | Webhook lag, reconciliation mismatch, duplicate-charge incidents |
| Data | Backup success, restore results, deletion backlog |
| Infrastructure | CPU, memory, disk, DB connections, Redis memory |
| Support | Incidents by severity, response and resolution time |

A metric without an owner, alert threshold and runbook is not an operational control.

## 19. Delivery sequence and phase gates

Complete in order. Parallel work is allowed only when dependencies are clear and the engineering lead approves.

| Subphase | Workstream | Exit gate |
|---|---|---|
| 20.1 | Architecture and threat model | Asset map, boundaries and threat register approved |
| 20.2 | Identity and tenant isolation | Negative authorization tests pass |
| 20.3 | API/webhook/integration security | External entry-point tests pass |
| 20.4 | Data protection and privacy | Encryption, retention, consent and deletion verified |
| 20.5 | Infrastructure hardening | Network, host, DB and storage review passed |
| 20.6 | CI/CD and supply chain | Protected pipeline and rollback rehearsal pass |
| 20.7 | Observability and incident readiness | Alerts, audit, runbooks and tabletop complete |
| 20.8 | Backup, DR and resilience | Restore and resilience evidence meets approved targets |
| 20.9 | Production launch | Formal go/no-go approval recorded |

For each gate attach PR/commit references, test results, scan reports, redacted configuration evidence, known limitations, risk acceptances and reviewer approval.

## 20. Definition of Done — Phase 20

Phase 20 is complete only when:

1. Phases 1–19 are formally signed off.
2. Threat model and asset inventory are current.
3. No unresolved critical security issue remains.
4. High-risk findings are fixed or formally risk-accepted with owner and deadline.
5. Tenant-isolation tests pass across all data/event paths.
6. Privileged access, MFA and session revocation are verified.
7. API, webhook, upload and integration security tests pass.
8. Encryption, private storage, recording access and retention are verified.
9. Consent, opt-out and suppression are tested in real execution paths.
10. Production/staging separation and infrastructure hardening are verified.
11. CI/CD integrity and rollback are demonstrated.
12. Monitoring, alerting, audit and incident runbooks are operational.
13. Backup restoration and disaster-recovery tests are evidenced.
14. Performance and resilience meet approved targets.
15. Production smoke tests pass.
16. Formal go-live approvals are recorded.

**Phase status remains “In Progress” until evidence is reviewed.** Writing this document or checking boxes without implementation does not complete the phase.

## 21. Developer handoff instruction

Implement Phase 20 against the existing KVL AI CALL repository and live architecture. Begin with an evidence-based audit; do not assume a control exists just because it appears in this specification.

For each subphase:

1. Inspect the existing implementation and identify reuse points.
2. Report status as implemented, partial, missing or failed.
3. Create a severity-ranked gap list with dependencies.
4. Implement the smallest safe change set.
5. Add automated tests and operational evidence.
6. Review security impact and migration/rollback implications.
7. Obtain gate approval before proceeding.

Do not redesign the entire product, introduce unnecessary dependencies or replace stable architecture without an approved decision record.

## Final project outcome

After all 20 phases are implemented, tested and signed off, KVL AI CALL should be ready for a controlled production launch as a multi-tenant AI calling SaaS with documented security controls, privacy workflows, operational visibility, recovery capability and a maintainable release process.

**This is the final roadmap phase. Production launch is an approval decision backed by evidence—not an automatic result of completing this document.**
