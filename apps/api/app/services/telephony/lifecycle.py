"""Normalised call lifecycle (spec §11) and its transition rules.

Forward-only by rank; terminal states never regress (late/out-of-order events are
recorded but not applied); `unknown` is never treated as success and may resolve
to any state once the provider confirms it.
"""

from __future__ import annotations

from typing import Final

RANK: Final[dict[str, int]] = {
    "created": 0,
    "queued": 1,
    "initiating": 2,
    "ringing": 3,
    "answered": 4,
    "in_progress": 5,
}
TERMINAL: Final = frozenset({"completed", "busy", "no_answer", "failed", "cancelled", "rejected"})
ACTIVE: Final = frozenset(RANK) - {"created"}
SUCCESSFUL_CONNECT: Final = frozenset({"answered", "in_progress", "completed"})

EVENT_FOR_STATUS: Final[dict[str, str]] = {
    "queued": "call.created",
    "initiating": "call.created",
    "ringing": "call.ringing",
    "answered": "call.answered",
    "in_progress": "call.answered",
    "completed": "call.completed",
    "busy": "call.failed",
    "no_answer": "call.failed",
    "failed": "call.failed",
    "rejected": "call.failed",
    "cancelled": "call.cancelled",
    "unknown": "call.status_unknown",
}


def can_transition(current: str, new: str) -> bool:
    if new == current:
        return False
    if current in TERMINAL:
        return False
    if current == "unknown":
        return True
    if new in TERMINAL:
        return True
    if new == "unknown":
        return False  # never downgrade known progress to unknown
    return RANK.get(new, -1) > RANK.get(current, -1)


def is_terminal(status: str) -> bool:
    return status in TERMINAL
