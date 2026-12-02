# ADR-1601: Call Intelligence

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-02
- **Phase:** 16 (`phase/KVL_AI_CALL_PHASE_16_CALL_INTELLIGENCE.md`)

## Decisions

1. **Calls stay in `telephony_calls`.** Migration `0020` adds jobs, versioned transcripts + segments, versioned results, taxonomy, labels, scorecards (+ criteria), reviews (+ items) and feedback, all RLS. Audit goes to the existing tenant audit log (no separate table).
2. **Pipeline:** transcript → redaction → analysis → quality → done, one job per call (partial unique index), `FOR UPDATE SKIP LOCKED` + 10-minute lease, bounded retries with backoff, honest final states (`completed`, `review_required`, `partial` with the reason, `transcription_pending`, `failed`, `cancelled`). Completed calls are picked up automatically (tenant setting), or on request.
3. **Transcript sources:** AI calls → Phase 8 voice turns (speakers known); call-center recordings → Deepgram pre-recorded (opt-in, key required; diarized speakers are not mapped to roles by guessing); authorised upload. Only provider-supplied confidence is stored.
4. **Redaction (`r1`)** before storage of searchable text and before any AI call: phone, email, Luhn-checked cards, Aadhaar/PAN/SSN, tenant patterns. Original text kept only if the tenant enables it; reading it needs `intelligence.transcript.unredacted` and is audited. Known limitation: pattern masking can miss or over-mask (e.g. long order numbers).
5. **AI (Claude, `claude-opus-5-5` default / `claude-haiku-5-5`)** via the official SDK with `output_config.format` JSON schema, effort `low`; validated again with pydantic. The transcript is wrapped as untrusted data; the system prompt forbids following instructions in it. Evidence = segment numbers mapped to real segments; invalid references dropped; claims without evidence kept as *unverified*. Labels only from the tenant taxonomy; "certainty" is the model's own statement, not a calibrated probability. Sentiment = "conversational signals" with evidence and a disclaimer.
6. **Keyword rules** label calls without AI (with matching lines as evidence), so the feature is useful without any key.
7. **Scorecards:** weighted, binary or scale, N/A and insufficient-evidence excluded from both sides, required criteria must be met. AI draft and human score stored separately; reprocessing never overwrites a human review. Self-review is blocked. Scores are labelled as coaching aids, not for employment decisions.
8. **Search:** PostgreSQL full text (`simple` config) over redacted segments and summaries; visibility filters applied; no vector index (no validated need).
9. **Coaching:** only submitted human reviews; per-agent/team views suppressed below the minimum cohort.
10. **Retention:** worker deletes transcripts, results, labels and feedback after the tenant's retention; submitted reviews (scores) are kept.

## Not done

- Live AI/transcription verification (keys not set). A versioned evaluation dataset needs real, permissioned calls.
