# Voice Lab (`/voice/lab`)

A studio-style voice designer that runs entirely in the browser on the live microphone. Nothing is uploaded. It does not change AI call voices: those come from Voice Studio profiles (ElevenLabs).

## Signal chain (Web Audio, `lib/audio/voice-chain.ts`)

`mic → input → pitch shifter (+ auto-tune) → 5-band EQ → warmth → compressor (+ make-up) → room → volume → speakers (Monitor) and recorder`

| Section          | Controls (all real node parameters)                                                                                                                                                                                                                    |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Templates        | Nine built-in original designs: Natural, Phone clear, Warm radio, Studio podcast, Deep & calm, Bright & energetic, Pop auto-tune, Hard tune (robotic), Large hall. **Save as template** stores your own in this browser (`localStorage`, up to 20)     |
| Core             | Input gain, Pitch (±12 semitones, no speed change), Volume                                                                                                                                                                                             |
| Equalizer        | Low shelf 100 Hz, peaking 300 Hz / 1 kHz / 3 kHz, high shelf 9 kHz, ±12 dB. The gold line is the filters' real response (`getFrequencyResponse`); the LED columns are the measured output spectrum (octave bands, with peak hold)                      |
| Dynamics & space | Compression (threshold, ratio and make-up from one amount), with the compressor's own gain reduction metered; Warmth (tanh waveshaper, 2× oversampled); Room (convolution reverb mix)                                                                  |
| Auto-tune        | On/off, key, scale (chromatic, major, natural minor, major pentatonic), retune speed (Instant = hard tune, up to ~400 ms natural). The correction comes from the measured input pitch and drives the shifter ratio; the correction readout is in cents |
| Recorder         | Records the processed voice or the original mic (MediaRecorder: Opus WebM/Ogg, or M4A). Up to 10 takes of 5 min each, in this tab's memory only; play, download, delete                                                                                |

Pitch readouts hold the last measured value for 1.5 s, so short pauses do not blank them.
