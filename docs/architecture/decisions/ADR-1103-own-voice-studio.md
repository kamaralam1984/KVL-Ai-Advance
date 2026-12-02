# ADR-1103: Own-voice studio (consent + training recordings)

- **Status:** Proposed (implemented; awaiting owner approval)
- **Date:** 2026-12-01
- **Context:** The owner wants their **own** voice as a free, self-hosted voice (ADR-1102). Cloning third parties was declined. This step collects consented, clean training data. Training is the next step.

## Decisions

1. **Speaker-bound projects.**
   - A project belongs to the user who created it, who is the speaker. Only the speaker can record consent, record lines, play takes and export the dataset.
   - Voice Studio managers see progress only, and can revoke.
   - At most 3 active projects per person.
2. **Consent first; the record is immutable.**
   - The speaker reads a fixed Hindi statement aloud. It includes their name and a one-time 6-digit code shown only to them, which discourages pre-recorded audio.
   - They also tick four attestations: own voice, voluntary, understands use (calls still disclose AI), can revoke.
   - A trigger rejects UPDATE on the consent row.
   - **The spoken code is not verified automatically** (`verification = self_attested`). The audio is kept for audit until revocation.
3. **Lossless capture in the browser.**
   - Raw PCM is captured with echo cancellation, noise suppression and AGC off, resampled to **22,050 Hz mono 16-bit WAV** (Piper's training format) and uploaded per line.
   - No Opus or MP3 is involved.
4. **Server-measured quality**, in pure Python:
   - **Fail:** clipping (>0.1 % of samples, or peak > −0.3 dBFS), no speech, noise floor > −45 dBFS, or SNR < 20 dB.
   - **Warn:** quiet, loud or noisy recordings, and speaking rate that does not fit the line.
   - Failed takes are kept and shown, but excluded from the dataset. A retake replaces the earlier file.
5. **Script `hi1`:** 140 Devanagari lines (Hinglish loanwords written in Devanagari), with numbers written as words. They cover call phrases, questions, prices, dates, objections, emotions and a wide spread of sounds. 120 usable lines (about 12–15 min) are recommended before training.
6. **Dataset export** in Piper/LJSpeech layout: `wavs/<id>.wav`, `metadata.csv` (`id|text`), `consent.json` and `README.txt`. Only the speaker can export, and the export is audited.
7. **Revocation** deletes every recording and the consent audio. The consent metadata row stays as an audit record.
8. **Storage:** an API-only volume `/data/voice`. Keys are built from UUIDs only and confined to the tenant directory, and RLS applies to every table.

## Also fixed

The web API proxy capped every request body at 64 KB, which broke any file upload larger than that: knowledge-base documents, CRM imports and voice audio. Multipart uploads may now be up to 16 MB, with each feature's own limit enforced by the API. JSON stays at 64 KB.

## Step 3: training and installing (implemented)

The kit lives in `services/tts/training` (see its README). It is a Piper v1.8.0 warm-start fine-tune, with resume and a time budget, verified by a CPU smoke test. The output is a `kvl-voice-model` zip.

Installing (migration `0017`) works like this:

- Only the speaker can install.
- `consent_audio_sha256` must equal this project's consent recording.
- The commercial flag comes from the base: `ljspeech` → true; `rohan` or unknown → false.
- kvl-tts loads the model and makes it speak before installing it.
- The catalog entry has `tenant_id` set, so it is visible and bindable in that workspace only. Platform catalog refreshes never list or remove workspace voices. Custom voices reported by the service are never imported globally.
- Revoking deletes the model from kvl-tts and removes the entry.

The web proxy allows a 210 MB multipart body on the model route only.
