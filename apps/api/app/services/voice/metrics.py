"""Voice pipeline latency metrics (Phase 8 spec §17).

Every value is measured from monotonic timestamps taken in the pipeline; nothing is
estimated. Percentiles are reported only when enough samples exist (spec: "do not
display metrics without actual collected data").
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Final

# Metric keys (milliseconds unless the name says otherwise).
STT_PARTIAL_MS: Final = "stt_partial_ms"  # speech start -> first partial transcript
STT_FINAL_MS: Final = "stt_final_ms"  # speech end -> final transcript
ENDPOINTING_MS: Final = "endpointing_ms"  # last speech audio -> turn declared complete
LLM_FIRST_TOKEN_MS: Final = "llm_first_token_ms"  # noqa: S105 - request -> first text delta
LLM_COMPLETE_MS: Final = "llm_complete_ms"  # request -> done
TTS_FIRST_AUDIO_MS: Final = "tts_first_audio_ms"  # first text sent -> first audio chunk
EGRESS_MS: Final = "egress_ms"  # audio chunk ready -> written to transport
RESPONSE_MS: Final = "response_ms"  # end-to-end: turn complete -> first AI audio out
INTERRUPT_DETECT_MS: Final = "interrupt_detect_ms"  # caller speech start -> barge-in
CANCEL_MS: Final = "cancel_ms"  # barge-in -> output cleared/acknowledged by transport
RETRIEVAL_MS: Final = "retrieval_ms"  # knowledge lookup for a turn (Phase 9)

LATENCY_KEYS: Final = (
    STT_PARTIAL_MS,
    STT_FINAL_MS,
    ENDPOINTING_MS,
    LLM_FIRST_TOKEN_MS,
    LLM_COMPLETE_MS,
    TTS_FIRST_AUDIO_MS,
    EGRESS_MS,
    RESPONSE_MS,
    INTERRUPT_DETECT_MS,
    CANCEL_MS,
    RETRIEVAL_MS,
)
MIN_SAMPLES_FOR_PERCENTILES: Final = 5
MAX_SAMPLES_PER_KEY: Final = 2000  # bounded per session


def percentile(sorted_values: list[float], p: float) -> float:
    """Nearest-rank percentile on an ascending list (p in (0, 100])."""
    if not sorted_values:
        raise ValueError("no samples")
    if not 0 < p <= 100:
        raise ValueError("p must be in (0, 100]")
    rank = math.ceil(p / 100 * len(sorted_values))
    return sorted_values[rank - 1]


@dataclass(frozen=True)
class LatencySummary:
    count: int
    p50: float | None
    p90: float | None
    p95: float | None
    max: float | None

    def as_dict(self) -> dict[str, float | int | None]:
        return {
            "count": self.count,
            "p50": self.p50,
            "p90": self.p90,
            "p95": self.p95,
            "max": self.max,
        }


def summarise(values: list[float]) -> LatencySummary:
    if len(values) < MIN_SAMPLES_FOR_PERCENTILES:
        return LatencySummary(len(values), None, None, None, max(values) if values else None)
    s = sorted(values)
    return LatencySummary(len(s), percentile(s, 50), percentile(s, 90), percentile(s, 95), s[-1])


@dataclass
class SessionMetrics:
    """Per-session collector. Counters + bounded latency samples; flushed as one
    aggregate row at session end (no per-frame database writes, spec §22)."""

    samples: dict[str, deque[float]] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

    def observe_ms(self, key: str, start_monotonic: float, end_monotonic: float) -> float:
        if key not in LATENCY_KEYS:
            raise KeyError(key)
        ms = round(max(0.0, end_monotonic - start_monotonic) * 1000, 1)
        self.samples.setdefault(key, deque(maxlen=MAX_SAMPLES_PER_KEY)).append(ms)
        return ms

    def incr(self, key: str, by: int = 1) -> None:
        self.counters[key] = self.counters.get(key, 0) + by

    def summary(self, *, keep_samples: int = 0) -> dict[str, Any]:
        """Per-key percentiles; with `keep_samples`, also the newest raw samples (bounded)
        so diagnostics can compute true percentiles across sessions."""
        out: dict[str, Any] = {}
        for k, v in self.samples.items():
            if not v:
                continue
            entry: dict[str, Any] = summarise(list(v)).as_dict()
            if keep_samples:
                entry["samples"] = list(v)[-keep_samples:]
            out[k] = entry
        return out


def aggregate(per_session: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """True percentiles across sessions from their stored samples (never an average
    of averages). Keys without enough samples report null percentiles."""
    pooled: dict[str, list[float]] = {}
    for summary in per_session:
        for key, entry in (summary or {}).items():
            if key in LATENCY_KEYS and isinstance(entry, dict):
                pooled.setdefault(key, []).extend(
                    float(x) for x in entry.get("samples") or [] if isinstance(x, (int, float))
                )
    return {k: summarise(v).as_dict() for k, v in pooled.items() if v}
