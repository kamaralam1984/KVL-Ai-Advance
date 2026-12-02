"""Audio conversions (numpy only): resampling and G.711 μ-law for phone lines."""

from __future__ import annotations

import io
import wave
from math import gcd

import numpy as np
from scipy.signal import resample_poly

_BIAS = 0x84
_CLIP = 32635


def resample(pcm16: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Band-limited polyphase resampling (anti-aliasing included)."""
    if src_rate == dst_rate:
        return pcm16.astype(np.int16)
    g = gcd(src_rate, dst_rate)
    y = resample_poly(pcm16.astype(np.float32), dst_rate // g, src_rate // g)
    return np.clip(np.round(y), -32768, 32767).astype(np.int16)


def lin2ulaw(pcm16: np.ndarray) -> bytes:
    """ITU-T G.711 μ-law encode (same as the classic audioop.lin2ulaw)."""
    x = pcm16.astype(np.int32)
    sign = np.where(x < 0, 0x80, 0)
    mag = np.minimum(np.abs(x), _CLIP) + _BIAS
    exponent = np.floor(np.log2(np.maximum(mag, 1))).astype(np.int32) - 7
    exponent = np.clip(exponent, 0, 7)
    mantissa = (mag >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa) & 0xFF).astype(np.uint8).tobytes()


def ulaw2lin(data: bytes) -> np.ndarray:
    u = ~np.frombuffer(data, dtype=np.uint8).astype(np.int32) & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    mag = ((mantissa << 3) + _BIAS) << exponent
    return np.where(sign, _BIAS - mag, mag - _BIAS).astype(np.int16)


def gain(pcm16: np.ndarray, db: float) -> np.ndarray:
    if not db:
        return pcm16
    y = pcm16.astype(np.float32) * (10 ** (db / 20))
    return np.clip(y, -32768, 32767).astype(np.int16)


def wav_bytes(pcm16: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm16.astype("<i2").tobytes())
    return buf.getvalue()
