"""Turn detection & endpointing (Phase 8.4, spec §8, §12), ADR-801.

Pure and clock-driven: feed STT events with `on_event(event, now)` and call
`tick(now)` periodically; both return actions. No I/O, so behaviour is reproducible
in tests and tunable from recorded timings.

Decisions:
- **Turn complete:** the STT provider's end-of-speech (Deepgram `speech_final` /
  `UtteranceEnd`) after at least one final transcript. If the last words sound
  unfinished ("and", "lekin", "matlab", a trailing comma, ...), wait `grace_ms` for
  more speech before answering. If finals arrive but end-of-speech never does, answer
  after `max_final_wait_ms` (provider endpoint missed).
- **Barge-in:** while the AI is responding, VAD alone is not enough (noise). The caller
  must produce transcript text of at least `min_barge_in_chars` (spec §12: "do not
  cancel on trivial noise").
- **Silence:** while waiting for the caller, `silence_timeout_s` without speech yields
  a `silence` action (policy decides re-prompt vs end).

Defaults are starting values, not tuned claims (spec §8: "tune endpointing using
measured test data"). 8.9 records the measured endpointing delay.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final, Literal

from app.services.voice.adapters.base import SttEvent

# Words after which a speaker usually continues (English, Hindi, romanised Hinglish).
_CONTINUATION: Final = frozenset(
    {
        "and", "but", "or", "so", "because", "if", "then", "like", "um", "uh", "hmm",
        "the", "a", "to", "of", "with", "for", "my",
        "aur", "lekin", "par", "magar", "ya", "toh", "ki", "ke", "ka", "matlab",
        "kyunki", "jaise", "phir", "fir", "agar", "mera", "meri",
        "और", "लेकिन", "पर", "मगर", "या", "तो", "कि", "के", "का", "मतलब", "क्योंकि",
        "जैसे", "फिर", "अगर", "मेरा", "मेरी",
    }
)  # fmt: skip
_TRAILING_OPEN: Final = re.compile(r"(,|;|:|-|\.\.\.|…)\s*$")


def sounds_unfinished(text: str) -> bool:
    t = text.strip()
    if not t:
        return False
    if _TRAILING_OPEN.search(t):
        return True
    last = re.split(r"\s+", t.casefold().rstrip(".?!।"))[-1]
    return last in _CONTINUATION and not t.rstrip().endswith(("?", "!", ".", "।"))


@dataclass(frozen=True)
class TurnConfig:
    grace_ms: int = 700
    max_final_wait_ms: int = 1500
    min_barge_in_chars: int = 4
    silence_timeout_s: float = 8.0


@dataclass(frozen=True)
class TurnComplete:
    text: str
    language: str | None
    speech_started_at: float | None
    completed_at: float
    endpointing_ms: float  # end-of-speech signal -> turn declared complete
    kind: Literal["turn_complete"] = "turn_complete"


@dataclass(frozen=True)
class BargeIn:
    text: str
    speech_started_at: float | None
    detected_at: float
    kind: Literal["barge_in"] = "barge_in"


@dataclass(frozen=True)
class Silence:
    silent_for_s: float
    kind: Literal["silence"] = "silence"


Action = TurnComplete | BargeIn | Silence


@dataclass
class TurnDetector:
    config: TurnConfig = field(default_factory=TurnConfig)
    ai_active: bool = False  # AI is generating or speaking (barge-in possible)
    _finals: list[str] = field(default_factory=list)
    _language: str | None = None
    _speech_started_at: float | None = None
    _in_speech: bool = False
    _ended_at: float | None = None  # provider end-of-speech, awaiting completion
    _last_final_at: float | None = None
    _listening_since: float | None = None
    _barged: bool = False

    # -------------------------------------------------------------- AI side

    def ai_started(self, now: float) -> None:
        self.ai_active = True
        self._barged = False
        self._listening_since = None

    def ai_finished(self, now: float) -> None:
        """AI audio fully played (transport mark) or cancelled: now waiting for caller."""
        self.ai_active = False
        if not self._in_speech and not self._finals:
            self._listening_since = now

    def start_listening(self, now: float) -> None:
        self._listening_since = now

    # -------------------------------------------------------------- STT side

    def on_event(self, event: SttEvent, now: float) -> list[Action]:
        out: list[Action] = []
        if event.kind == "speech_started":
            self._in_speech = True
            self._ended_at = None  # caller resumed: keep accumulating the same turn
            self._listening_since = None
            if self._speech_started_at is None:
                self._speech_started_at = event.at_monotonic
        elif event.kind in ("partial", "final"):
            self._listening_since = None
            if event.kind == "final":
                self._finals.append(event.text)
                self._last_final_at = now
                self._language = event.language or self._language
            if self.ai_active and not self._barged:
                heard = " ".join([*self._finals, event.text if event.kind == "partial" else ""])
                if len(heard.strip()) >= self.config.min_barge_in_chars:
                    self._barged = True
                    out.append(BargeIn(heard.strip(), self._speech_started_at, now))
        elif event.kind == "speech_ended":
            self._in_speech = False
            self._ended_at = now
        out.extend(self.tick(now))
        return out

    def tick(self, now: float) -> list[Action]:
        if self._finals and not self._in_speech:
            text = " ".join(self._finals).strip()
            if self._ended_at is not None:
                wait_ms = self.config.grace_ms if sounds_unfinished(text) else 0
                if (now - self._ended_at) * 1000 >= wait_ms:
                    return [self._complete(now, self._ended_at)]
            elif (
                self._last_final_at is not None
                and (now - self._last_final_at) * 1000 >= self.config.max_final_wait_ms
            ):
                return [self._complete(now, self._last_final_at)]
        if (
            self._listening_since is not None
            and not self.ai_active
            and now - self._listening_since >= self.config.silence_timeout_s
        ):
            silent = now - self._listening_since
            self._listening_since = now  # next silence counts from here
            return [Silence(round(silent, 3))]
        return []

    def _complete(self, now: float, signal_at: float) -> TurnComplete:
        turn = TurnComplete(
            text=" ".join(self._finals).strip(),
            language=self._language,
            speech_started_at=self._speech_started_at,
            completed_at=now,
            endpointing_ms=round(max(0.0, now - signal_at) * 1000, 1),
        )
        self._finals.clear()
        self._speech_started_at = None
        self._ended_at = None
        self._last_final_at = None
        self._barged = False
        return turn
