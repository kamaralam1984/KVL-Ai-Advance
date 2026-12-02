# Voice Engine Test Plan (Phase 8)

Maps the Phase 8 spec §25 to automated tests. No test uses a real provider, network, phone or API key.

- **Deepgram and ElevenLabs** are played by local WebSocket servers that speak the documented protocols, so the real `websockets` client, headers and close handshakes run.
- **Claude** runs through the real `anthropic` SDK over a mock HTTP transport that returns Messages SSE streams.
- **Twilio** is emulated (`FakeTwilio`) and the media stream is driven in-process.

Run:

- `cd apps/api && KVL_TEST_DATABASE_URL=… .venv/bin/pytest -q tests/test_voice_*.py`
- Load: `KVL_VOICE_LOAD_SESSIONS=100 .venv/bin/pytest -q -s tests/test_voice_load.py`
- `pnpm --filter @kvl/web exec vitest run tests/voice.test.tsx`
- `pnpm --filter @kvl/web test:e2e e2e/voice.spec.ts`

## Unit

| Spec item                              | Tests                                                                                                                                                                                                                                            |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Session state machine, transitions     | `test_voice_core.py`: transition table, happy path with barge-in, invalid/duplicate/stale/terminal events, bounded history                                                                                                                       |
| Adapter contracts, error normalisation | `test_audio_format_and_error_types`; Deepgram/Claude/ElevenLabs failure tests (auth, 429, 5xx, timeout, unreachable)                                                                                                                             |
| STT event parsing                      | `test_transcribes_hinglish_turn_with_ordered_events`, `test_text_before_vad_and_utterance_end_without_speech_final`                                                                                                                              |
| LLM stream parsing                     | `test_streams_text_deltas_and_sends_voice_settings`, `test_tool_calls_are_reported_not_executed`, `test_refusal_is_an_error_not_an_answer`                                                                                                       |
| TTS event / audio parsing              | `test_speaks_chunks_in_order_and_finishes`, `test_invalid_audio_payload_is_rejected`                                                                                                                                                             |
| Turn detection, endpointing            | `test_voice_turns.py`: provider end-of-speech, unfinished-phrase grace, resumed speech, grace expiry, missing endpoint fallback                                                                                                                  |
| Context budget                         | `test_history_budget_prunes_oldest_and_starts_with_caller`, `test_evidence_goes_in_the_user_turn_fenced_and_budgeted`                                                                                                                            |
| Policy checks, tool validation         | `test_policy_validation_enforces_platform_caps`, `test_tool_calls_are_allowlisted_and_limited`, `test_only_policy_allowed_tools_are_offered`                                                                                                     |
| Audio chunk ordering                   | `test_full_stream_ingress_egress_marks_dtmf_and_stop`, `test_speaks_chunks_in_order_and_finishes`, chunker tests                                                                                                                                 |
| Cancellation, barge-in                 | `test_cancel_stops_the_stream_immediately`, `test_cancel_stops_audio_without_error`, `test_clear_drops_queued_and_in_flight_output_for_barge_in`, `test_barge_in_needs_real_words_not_noise`, `test_rapid_repeated_interruptions_each_fire_once` |
| Buffer limits                          | `test_bounded_queue_drops_oldest_clears_and_closes`, `test_slow_consumer_never_blocks_the_socket_and_memory_is_bounded`                                                                                                                          |
| Metric calculations                    | `test_percentiles_need_real_samples`, `test_session_metrics_collect_measured_values_only`, `test_aggregate_never_invents_percentiles`                                                                                                            |
| Opt-out phrases (en / hi / Hinglish)   | `test_opt_out_phrases_are_detected`, `test_ordinary_speech_is_not_opt_out`                                                                                                                                                                       |

## Integration

| Spec item                                   | Tests                                                                                                                                                                  |
| ------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Audio transport bridge                      | `test_voice_transport.py` (fake socket), `test_voice_stream.py` (real endpoint + PostgreSQL)                                                                           |
| Full pipeline (STT → LLM → TTS → transport) | `test_disclosure_then_a_grounded_turn_end_to_end`                                                                                                                      |
| Interruption end to end                     | `test_barge_in_cancels_everything_and_keeps_only_what_was_heard`, `test_noise_does_not_interrupt_and_disclosure_is_not_interruptible`                                  |
| Provider failure, recovery                  | `test_llm_failures_apologise_then_end_after_the_policy_limit`, `test_tts_failure_is_recovered_by_the_next_turn`, `test_stt_unavailable_ends_the_session_and_cleans_up` |
| Session init / termination / persistence    | `test_stream_lifecycle_is_bound_single_use_and_persisted`, `test_terminate_hangs_up_live_sessions_only`                                                                |
| Test-session workflow (real API, DB, WS)    | `test_ai_test_call_end_to_end_with_opt_out`, `test_engine_not_ready_without_keys`, `test_provider_without_media_streams_cannot_place_ai_calls`                         |
| Realtime monitor                            | `test_list_detail_transcript_permission_and_isolation`, `test_diagnostics_pool_real_samples_only`; web `tests/voice.test.tsx`; E2E `e2e/voice.spec.ts`                 |
| Tenant isolation                            | `test_voice_tables_are_tenant_isolated` (RLS as `kvl_app`), cross-tenant 404 in the monitor test                                                                       |

## Latency, load

| Spec item                 | Evidence                                                                                                                                |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Per-component measurement | Every session records STT partial, endpointing, LLM first token / complete, TTS first audio, egress, response, interrupt detect, cancel |
| p50/p90/p95               | Pooled from stored samples (`/diagnostics`); null below 5 samples                                                                       |
| Concurrency, backpressure | `test_concurrent_sessions_are_isolated_and_overhead_is_measured` (25 by default, 100 via env), slow-consumer bridge test                |
| Cancellation latency      | `cancel_ms` recorded in the barge-in tests                                                                                              |
| Real provider latency     | **Pending live calls** (needs keys + tunnel); recorded in the Phase 8 report when run                                                   |

## Security

| Spec item                                           | Tests                                                                                                                                                                                        |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cross-tenant session / transcript access            | `test_voice_tables_are_tenant_isolated`, `test_list_detail_transcript_permission_and_isolation`                                                                                              |
| Unauthorised stream access, hijacking               | `test_expired_unknown_and_unbound_tokens_are_refused`, `test_stream_for_another_call_is_refused_and_recorded`, single-use token in `test_stream_lifecycle_is_bound_single_use_and_persisted` |
| Credential leakage                                  | Key-not-in-error assertions in every adapter test; `test_provider_failures_never_log_keys_or_transcripts`                                                                                    |
| Prompt injection, unauthorised tools, policy bypass | `test_caller_injection_cannot_change_rules_or_run_tools`, `test_system_prompt_layers_and_fences_untrusted_text`, `test_evidence_goes_in_the_user_turn_fenced_and_budgeted`                   |
| DNC / opt-out bypass                                | `test_ai_test_call_end_to_end_with_opt_out` (consent gate, opt-out → DNC, the next call is blocked)                                                                                          |
| Rate limits, resource exhaustion                    | `test_ai_test_calls_are_rate_limited`, message-size and frame-size rejection, bounded queues and samples                                                                                     |
| Transcript retention / deletion                     | `test_transcript_retention_purge`; redaction in `test_ai_test_call_end_to_end_with_opt_out`                                                                                                  |
| Transcript permission                               | Manager sees `transcript: null`; web "hides the transcript without permission"                                                                                                               |

## Manual QA (needs provider keys and a public HTTPS tunnel)

1. Set the three keys and `PUBLIC_API_BASE_URL`, then restart. Re-test the Twilio provider.
2. Run the live check with a voice ID: all three components should show _Verified_.
3. Place an AI test call to your own verified phone with Opus 5.5, then again with Haiku 5.5. Check:
   - the disclosure plays first;
   - a Hindi, English and Hinglish question each get a relevant short answer;
   - interrupting mid-reply stops the AI at once;
   - saying "call mat karo" ends the call and the lead becomes do-not-contact.
4. Record the _Latency & health_ p50/p95 for both models. The owner picks the default model from these numbers.
