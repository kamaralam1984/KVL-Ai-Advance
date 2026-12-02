# Phase 16 Completion Report: Call Intelligence

- **Date:** 2026-12-02 · **Spec:** `phase/KVL_AI_CALL_PHASE_16_CALL_INTELLIGENCE.md` · **ADR:** [ADR-1601](../architecture/decisions/ADR-1601-call-intelligence.md) · **Guide:** [intelligence](../intelligence/README.md)
- **Authorization:** requested by the owner; Phase 15 sign-off still pending.

## Delivered (16.1-16.9)

Migration `0020` (12 tables, RLS, 11 `intelligence.*` permissions); job pipeline with leases, retries and honest states; transcripts from AI calls / Deepgram / upload; redaction `r1`; Claude analysis (summary, labels, signals) with schema + evidence validation and prompt-injection containment; keyword rules; scorecards with AI drafts and separate human reviews; feedback that never overwrites AI output; full-text search; explorer, overview, coaching, settings, CSV export, retention; `/intelligence` workspace and call detail page.

## Tests (2026-12-02)

| Suite                             | Result                                                                                                                                                                                                                                                                    |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API pytest                        | **451 passed** (8 Phase 16 tests: redaction, keyword rules, scorecard math, AI validation + injection containment, end-to-end pipeline/review/feedback/search/explorer/overview/export, retries/partial/upload/retention, permissions/isolation, unredacted access audit) |
| Web vitest                        | 190 passed                                                                                                                                                                                                                                                                |
| E2E (desktop/tablet/mobile + axe) | **84 passed**, 16 skipped, 0 failed                                                                                                                                                                                                                                       |

## Issues found and fixed

- Empty `ANTHROPIC_API_KEY=` from compose counted as "configured" → blank secrets are now treated as unset (config validator).
- Aadhaar pattern matched the first 12 digits of longer numbers → boundaries fixed.
- AI retries exhausted lost the error code → partial jobs keep the real code.
- Tables on mobile were not keyboard-scrollable → TableShell scroll area is focusable (all tables).

## Not verified

Live AI and transcription (no keys). No evaluation dataset of real calls yet.
