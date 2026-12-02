# ruff: noqa: E501
"""WAV parsing and recording quality measurement (pure Python, no numpy).

Training wants clean 22.05 kHz mono 16-bit speech: no clipping, steady level, a quiet
room. Every number here is measured from the uploaded samples; thresholds are the
usual TTS-dataset guidance, applied server-side (the browser shows the same checks).
"""

from __future__ import annotations

import array
import io
import math
import sys
import wave
from dataclasses import dataclass, field
from typing import Final

SAMPLE_RATE: Final = 22050
MIN_S: Final = 0.8
MAX_S: Final = 20.0
FRAME_S: Final = 0.02
CLIP_LEVEL: Final = 32440  # ≈ -0.1 dBFS


class AudioError(ValueError):
    """Safe message."""


@dataclass(frozen=True)
class Quality:
    duration_ms: int
    peak_dbfs: float
    rms_dbfs: float  # of the voiced frames
    noise_dbfs: float  # quietest 10 % of frames
    snr_db: float
    clipped_pct: float
    verdict: str  # pass | warn | fail
    issues: list[str] = field(default_factory=list)


def _db(x: float) -> float:
    return 20 * math.log10(x / 32768) if x > 0 else -120.0


def parse_wav(data: bytes) -> array.array[int]:
    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getcomptype() != "NONE":
                raise AudioError("Recordings must be mono 16-bit PCM WAV.")
            if w.getframerate() != SAMPLE_RATE:
                raise AudioError(f"Recordings must be {SAMPLE_RATE} Hz.")
            n = w.getnframes()
            if n > int(MAX_S * SAMPLE_RATE) + SAMPLE_RATE:
                raise AudioError(f"A recording can be at most {MAX_S:.0f} seconds.")
            raw = w.readframes(n)
    except (wave.Error, EOFError):
        raise AudioError("Not a valid WAV file.") from None
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    if sys.byteorder == "big":  # pragma: no cover - WAV is little-endian
        samples.byteswap()
    return samples


def measure(samples: array.array[int], *, text_chars: int | None = None) -> Quality:
    n = len(samples)
    dur = n / SAMPLE_RATE
    if n == 0:
        raise AudioError("The recording is empty.")
    peak = max(abs(min(samples)), max(samples))
    clipped = sum(1 for s in samples if s >= CLIP_LEVEL or s <= -CLIP_LEVEL) / n * 100
    flen = int(SAMPLE_RATE * FRAME_S)
    frames = []
    for i in range(0, n - flen + 1, flen):
        seg = samples[i : i + flen]
        frames.append(math.sqrt(sum(s * s for s in seg) / flen))
    frames.sort()
    if not frames:
        frames = [0.0]
    k = max(1, len(frames) // 10)
    noise = sum(frames[:k]) / k
    voiced = [f for f in frames if f > max(noise * 3, 30)]
    speech = math.sqrt(sum(f * f for f in voiced) / len(voiced)) if voiced else 0.0
    peak_db, rms_db, noise_db = _db(peak), _db(speech), _db(noise)
    snr = rms_db - noise_db if speech else 0.0

    fails: list[str] = []
    warns: list[str] = []
    if dur < MIN_S:
        fails.append("Too short.")
    if clipped > 0.1 or peak_db > -0.3:
        fails.append(
            "Clipping: the voice is too loud for the mic. Move back or lower the input gain."
        )
    if not voiced or rms_db < -40:
        fails.append("Almost no speech detected.")
    elif rms_db < -30:
        warns.append("Quiet: speak a little closer to the mic.")
    if rms_db > -10:
        warns.append("Very loud: risk of distortion.")
    if noise_db > -45:
        fails.append("Background noise is high. Record in a quieter room.")
    elif noise_db > -55:
        warns.append("Some background noise.")
    if voiced and snr < 20:
        fails.append("Speech is not clearly above the background noise.")
    elif voiced and snr < 30:
        warns.append("Speech-to-noise ratio could be better.")
    if text_chars and dur > 0:
        cps = text_chars / dur
        if cps > 25:
            warns.append("Spoken very fast, or part of the line may be missing.")
        elif cps < 4:
            warns.append("Long pauses or extra speech: trim or retake.")
    verdict = "fail" if fails else "warn" if warns else "pass"
    return Quality(int(dur * 1000), round(peak_db, 1), round(rms_db, 1), round(noise_db, 1), round(snr, 1),
                   round(clipped, 3), verdict, fails + warns)  # fmt: skip
