# ADR-1102: Self-hosted TTS ("KVL Local")

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Context:** The owner wants zero per-character voice cost and, later, their own voice. ElevenLabs is paid.

## Decisions

1. **Engine: Piper (VITS, ONNX) on CPU.** It was measured on the target hardware (see `services/tts/README.md`).
   - Piper is faster than real time with about 0.3 s to first audio, so it is suitable for live calls.
   - Chatterbox (zero-shot cloning) ran 35–40× slower than real time and used 5 GB of RAM, so it was rejected for this hardware.
2. **Separate internal service** (`services/tts`, FastAPI, Python 3.11).
   - No host port, bearer-token auth and a concurrency semaphore. It stores and logs no text or audio.
   - Piper's GPL-3.0 code stays in its own process.
3. **Integrated as a Voice Studio provider** (`kvl_local`, model `piper`) through the existing registry.
   - Controls are real Piper parameters: speed → length scale, steadiness → noise scale. Similarity and style are absent.
   - The catalog comes from the service and records each voice's `licence` and `commercial` flag.
   - Previews are free, though they still count toward the existing preview quota.
4. **Call runtime.** `RuntimeConfig.tts_provider` selects the adapter.
   - `LocalTts` streams 8 kHz μ-law sentence by sentence, preserves order and supports cancel.
   - Engine readiness is provider-aware: a self-hosted voice does not need an ElevenLabs key.
5. **Licence gate.** Self-hosted voices whose licence is not commercial (all built-ins) get a warning in Voice Studio validation. In the auto dialer they are **blocked for live modes**, with a warning only in sandbox. An unknown licence fails closed.
6. **Own voice (next steps):** consent recording, a recording studio, Piper fine-tuning on a free cloud GPU, and model upload into `/data/voices`.
   - The service already loads custom voices from that directory, marked `source=custom`.
   - Only the owner's own recordings with recorded consent are allowed. There is no path to clone third parties.

## Consequences

- Built-in Hindi voices sound clearly synthetic next to ElevenLabs, and they cannot be used commercially.
- Fine-tuning from a checkpoint trained on non-commercial data may inherit that restriction. The training step will document the base checkpoint's licence.
- About 0.25 GB of RAM per loaded voice. Two voices are preloaded by default (`KVL_TTS_PRELOAD`).
