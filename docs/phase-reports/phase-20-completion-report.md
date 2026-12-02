# Phase 20 Completion Report: Enterprise Security & Production Launch

- **Date:** 2026-12-02 · **Spec:** `phase/KVL_AI_CALL_PHASE_20_ENTERPRISE_SECURITY_PRODUCTION_LAUNCH.md` · **ADR:** [ADR-2001](../architecture/decisions/ADR-2001-enterprise-security-operations.md)
- **Status:** software controls implemented and tested. **The production launch gate is still open.** Per spec §20, it needs owner evidence and approvals (below).

## Audit result per subphase

| Subphase                       | Before                                                         | Implemented now                                                                                                                                                      | Status                                               |
| ------------------------------ | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- |
| 20.1 Threat model              | Partial (isolation test plan only)                             | Asset/classification register, trust-boundary diagram, threat register, seeded findings register                                                                     | Done — needs security-owner review                   |
| 20.2 Identity & isolation      | Strong; no MFA                                                 | TOTP MFA + recovery codes, sign-in challenge, platform tools need an MFA-verified session (forced in production), incident revoke of a workspace's sessions          | Done                                                 |
| 20.3 API/webhook/integration   | Strong (headers, CSRF, SSRF, signed webhooks)                  | Blank-boolean config crash fixed; worker heartbeat made crash-safe                                                                                                   | Done                                                 |
| 20.4 Privacy                   | Recording retention only                                       | Retention (transcripts, AI, call numbers), legal hold, four-eyes access/erasure with full propagation, erased-contact suppression, deletion evidence, classification | Done — retention matrix needs approval               |
| 20.5 Infrastructure            | Non-root containers, localhost ports, separate runtime DB role | Findings for staging, DB TLS, object storage, edge/WAF (infra)                                                                                                       | Partial (infra, owner)                               |
| 20.6 CI/CD                     | CI with lint, types, tests, audits, gitleaks, E2E              | SBOM + Trivy image scan + digest evidence; release records with six-role go/no-go gate                                                                               | Partial — branch protection is an owner action       |
| 20.7 Observability & incidents | Structured logs, security events                               | Operations console (measured health), alert catalogue, 10 runbooks, incident register with timeline and mandatory review, audit search                               | Partial — alert paging not wired                     |
| 20.8 Backup & DR               | None                                                           | Encrypted checksum-verified backups, isolated restore tests with measured duration and backup age, tamper refusal                                                    | Partial — off-host copy and RPO/RTO approval pending |
| 20.9 Launch                    | —                                                              | Launch checklist (32 items; "passed" needs evidence), release approvals                                                                                              | Open: approvals not yet given                        |

## Evidence

- Real backup and restore on 2026-12-02. The encrypted dump was 1.6 MB, and the restore took 6 s. RLS tables 126/126, constraints 757/757 and schema 0024 all matched. A tampered file was refused (exit 3).
- Tests: see the table below.

## Tests

| Suite      | Result                                                                                                                                                                                              |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API pytest | **468 passed**, 0 failed (new: test_mfa 4, test_privacy_ops 2, production config rules); mypy strict clean                                                                                          |
| Web vitest | **200 passed** (new: login MFA step, operations console, privacy four-eyes)                                                                                                                         |
| E2E        | Full run on the black-metal theme: 95 passed / 16 skipped / 1 failed (an outdated MFA assertion) → fixed → auth re-run 3/3; new security spec + billing + smoke 25/25 (desktop/tablet/mobile + axe) |

## Issues found and fixed during Phase 20

- **mypy strict errors in the Phase 19 billing code** (would have failed CI) → fixed.
- **API crashed on start** when compose passed `PLATFORM_MFA_REQUIRED=` (empty) → a blank value now means "default". Covered by a test.
- **Worker heartbeat** opened its session outside the error guard, so a bad session factory stopped the worker loop → guarded.
- **Control Center KPIs:**
  - "Available from Phase 16/17/19" was stale.
  - **Interested** is now a real metric (call-center wrap-ups in the "interested" category).
  - Demos booked and Call cost say "Not tracked yet", with the reason.
- **Panels:** on the owner's request, switched from white to polished black metal. The text inks were re-tuned to keep contrast at 6.6:1 or better (WCAG AA).

## Owner actions before go-live

1. Set `MFA_ENCRYPTION_KEYS` and enrol every platform user.
2. Create the backup key file, schedule `backup.sh`, copy the files off-host, and run a restore test.
3. Approve RPO/RTO, the retention matrix, the recording/consent policy and on-call ownership. Wire alert delivery.
4. GitHub: protect `main` and require CI. Confirm CI and the supply-chain job are green.
5. Provision staging; commission a penetration test; put TLS, WAF and DB TLS in place.
6. Sign off Phases 14–20 (ADR-1401 to ADR-2001).
7. Work through the launch checklist with evidence, then have the six role approvals recorded in /operations.
