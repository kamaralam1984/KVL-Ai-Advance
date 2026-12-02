"""Phase 8 — AI real-time voice engine (ADR-801).

Pure, provider-neutral core: the session state machine, STT/LLM/TTS adapter
contracts, the deterministic policy layer and latency metrics. Provider code lives
only under `adapters/`; nothing here talks to a network.
"""
