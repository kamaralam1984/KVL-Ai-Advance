"""Voice session state machine (Phase 8 spec §5).

Rules:
- Only the transitions in `TRANSITIONS` are allowed; anything else is rejected and
  reported, never silently applied.
- `completed` and `failed` are terminal: nothing leaves them.
- Every applied transition keeps a timestamp (monotonic seconds for latency maths,
  wall-clock UTC for storage).
- Events carry a sequence number. A duplicate or older sequence is ignored, so a
  late event can never overwrite newer state (out-of-order safety).
- `speaking` means audio was *handed to the transport*. Delivery is confirmed by the
  transport (mark events), not assumed from LLM/TTS output.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final, Literal

State = Literal[
    "created",
    "initializing",
    "ready",
    "listening",
    "transcribing",
    "processing",
    "speaking",
    "interrupted",
    "recovering",
    "ending",
    "completed",
    "failed",
]
STATES: Final[tuple[State, ...]] = (
    "created",
    "initializing",
    "ready",
    "listening",
    "transcribing",
    "processing",
    "speaking",
    "interrupted",
    "recovering",
    "ending",
    "completed",
    "failed",
)
TERMINAL: Final[frozenset[State]] = frozenset({"completed", "failed"})
# States in which the caller's line is live and the engine is in conversation.
CONVERSING: Final[frozenset[State]] = frozenset(
    {"listening", "transcribing", "processing", "speaking", "interrupted", "recovering"}
)


def _to(*states: State) -> frozenset[State]:
    return frozenset(states)


_ABORT: Final = _to("ending", "failed")
TRANSITIONS: Final[dict[State, frozenset[State]]] = {
    "created": _to("initializing") | _ABORT,
    "initializing": _to("ready") | _ABORT,
    "ready": _to("listening", "speaking") | _ABORT,  # speaking: opening disclosure
    "listening": _to("transcribing", "processing", "speaking", "recovering") | _ABORT,
    "transcribing": _to("listening", "processing", "recovering") | _ABORT,
    "processing": _to("speaking", "listening", "interrupted", "recovering") | _ABORT,
    "speaking": _to("listening", "processing", "interrupted", "recovering") | _ABORT,
    "interrupted": _to("listening", "transcribing", "processing") | _ABORT,
    "recovering": _to("listening", "speaking") | _ABORT,
    "ending": _to("completed", "failed"),
    "completed": _to(),
    "failed": _to(),
}

HISTORY_MAX: Final = 256  # bounded: long calls must not grow memory without limit


@dataclass(frozen=True)
class Transition:
    from_state: State
    to_state: State
    seq: int
    reason: str | None
    at_monotonic: float
    at_utc: datetime


@dataclass
class ApplyResult:
    applied: bool
    # "ok", "duplicate", "stale", "invalid", "terminal"
    outcome: str
    transition: Transition | None = None


@dataclass
class SessionStateMachine:
    state: State = "created"
    last_seq: int = 0
    history: deque[Transition] = field(default_factory=lambda: deque(maxlen=HISTORY_MAX))
    # First time each state was entered (for latency/lifecycle timestamps).
    first_entered: dict[State, datetime] = field(default_factory=dict)
    rejected: int = 0

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    def can(self, to: State) -> bool:
        return to in TRANSITIONS[self.state]

    def apply(
        self,
        to: State,
        *,
        seq: int | None = None,
        reason: str | None = None,
        now_monotonic: float | None = None,
        now_utc: datetime | None = None,
    ) -> ApplyResult:
        """Apply a transition. `seq=None` means a locally generated event: it gets the
        next sequence number. A provided `seq` at or below the last one is stale."""
        if seq is not None and seq <= self.last_seq:
            return ApplyResult(False, "duplicate" if seq == self.last_seq else "stale")
        if self.terminal:
            self.rejected += 1
            return ApplyResult(False, "terminal")
        if to == self.state:
            if seq is not None:
                self.last_seq = seq
            return ApplyResult(False, "duplicate")
        if to not in TRANSITIONS[self.state]:
            self.rejected += 1
            return ApplyResult(False, "invalid")
        self.last_seq = seq if seq is not None else self.last_seq + 1
        t = Transition(
            from_state=self.state,
            to_state=to,
            seq=self.last_seq,
            reason=reason,
            at_monotonic=time.monotonic() if now_monotonic is None else now_monotonic,
            at_utc=now_utc or datetime.now(UTC),
        )
        self.state = to
        self.history.append(t)
        self.first_entered.setdefault(to, t.at_utc)
        return ApplyResult(True, "ok", t)

    def end(self, reason: str, *, failed: bool = False) -> None:
        """Safe termination from any non-terminal state (hangup, policy, fatal error)."""
        if self.terminal:
            return
        if self.state != "ending":
            self.apply("ending", reason=reason)
        self.apply("failed" if failed else "completed", reason=reason)
