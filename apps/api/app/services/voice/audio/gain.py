"""Output gain for G.711 μ-law telephony audio (Phase 11 device controls).

Python 3.13 removed `audioop`, so μ-law is decoded/encoded here with the standard
ITU-T G.711 algorithm. A gain becomes a 256-entry byte translation table, so applying
it is a single `bytes.translate` per chunk (no per-sample Python work on the hot path).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Final

MIN_GAIN_DB: Final = -12.0
MAX_GAIN_DB: Final = 6.0
_BIAS: Final = 0x84
_CLIP: Final = 32635


def ulaw_decode(byte: int) -> int:
    u = ~byte & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    sample = (((mantissa << 3) + _BIAS) << exponent) - _BIAS
    return -sample if sign else sample


def ulaw_encode(sample: int) -> int:
    sign = 0x80 if sample < 0 else 0
    s = min(_CLIP, -sample if sample < 0 else sample) + _BIAS
    exponent = 7
    mask = 0x4000
    while exponent > 0 and not (s & mask):
        exponent -= 1
        mask >>= 1
    mantissa = (s >> (exponent + 3)) & 0x0F
    return ~(sign | (exponent << 4) | mantissa) & 0xFF


@lru_cache(maxsize=64)
def gain_table(gain_db: float) -> bytes:
    factor = 10 ** (gain_db / 20)
    return bytes(
        ulaw_encode(max(-32768, min(32767, round(ulaw_decode(b) * factor)))) for b in range(256)
    )


def apply_gain(data: bytes, gain_db: float) -> bytes:
    """Scale μ-law audio by `gain_db` (clamped to the supported range), with clipping."""
    g = max(MIN_GAIN_DB, min(MAX_GAIN_DB, round(gain_db, 1)))
    return data if g == 0 else data.translate(gain_table(g))
