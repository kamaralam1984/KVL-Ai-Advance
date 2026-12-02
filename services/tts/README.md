# kvl-tts: self-hosted text-to-speech

The "KVL Local" voice provider. It runs Piper (VITS, ONNX) on the CPU, so it has no per-character cost and needs no GPU or paid API. It is an internal service: it has no host port, and the API and worker reach it at `http://kvl-tts:8100` using `KVL_TTS_TOKEN`.

Architecture and decisions: [ADR-1102](../../docs/architecture/decisions/ADR-1102-self-hosted-tts.md).

## Measured on the dev laptop (Intel i5-7300U, 4 threads, no GPU), 2026-12-01

| Model                        | Task        | RTF (lower is faster) | First audio                                                        | RAM     | Verdict                                     |
| ---------------------------- | ----------- | --------------------- | ------------------------------------------------------------------ | ------- | ------------------------------------------- |
| Piper hi_IN-rohan-medium     | TTS         | 0.18                  | 0.27 s warm through the call adapter (0.44 s in the raw benchmark) | 0.23 GB | Live calls ✓                                |
| Piper en_US-lessac-medium    | TTS         | 0.11                  | 0.28 s                                                             | 0.37 GB | Live calls ✓                                |
| faster-whisper base (int8)   | STT         | 0.41                  | —                                                                  | 0.65 GB | Fast, but wrote Hindi in Urdu script        |
| faster-whisper small (int8)  | STT         | 1.59                  | —                                                                  | 1.3 GB  | Correct Devanagari, too slow for live calls |
| Chatterbox multilingual 0.5B | voice clone | 34–40                 | 96–207 s per line                                                  | 5 GB    | Not usable on this CPU                      |

Reproduce: `docker build -f Dockerfile.bench -t kvl-tts-bench . && docker run --rm -v kvl_tts_models:/models -v "$PWD/bench:/bench" kvl-tts-bench python bench.py piper whisper chatterbox`

## Voices and licences

The built-in voices (Rohan, Pratham, Priyamvada, Lessac) were trained on datasets whose licences are non-commercial or research-only. They are labelled **evaluation only**. The platform allows them in previews and sandbox runs, and **blocks them on live campaigns**. Real calls should use your own voice, trained on your own recordings with recorded consent (next step). Piper itself (`piper-tts` 1.8) is GPL-3.0; it runs here as a separate network service.

## API

- `GET /health`
- `GET /v1/voices` returns `id`, `name`, `language`, `gender`, `licence`, `commercial`, `source`.
- `POST /v1/synthesize` takes `{voice_id, text, format, speed 0.7–1.3, steadiness 0–1, rhythm 0–1, gain_db}`. Formats:
  - `ulaw_8000`: streamed sentence by sentence; this is the phone format.
  - `pcm_16000`: streamed.
  - `wav_8000`: a single file.
  - `wav_full`: a single file at the voice's native rate.

Tests: `docker run --rm kvl-ai-call-kvl-tts python -m pytest -q tests`
