"""Per-provider circuit breaker (spec §18). In-process; resets on restart.

After FAILURE_THRESHOLD consecutive availability failures within WINDOW_S the
circuit opens for OPEN_S: calls fail fast instead of piling onto an outage.
Authentication/validation errors do not count (they are not outages).
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Final

FAILURE_THRESHOLD: Final = 5
WINDOW_S: Final = 60.0
OPEN_S: Final = 30.0


@dataclass
class _State:
    failures: int = 0
    first_failure: float = 0.0
    opened_at: float | None = None


_states: dict[uuid.UUID, _State] = {}
_lock = threading.Lock()


def is_open(provider_id: uuid.UUID) -> bool:
    with _lock:
        st = _states.get(provider_id)
        if st is None or st.opened_at is None:
            return False
        if time.monotonic() - st.opened_at >= OPEN_S:
            st.opened_at, st.failures = None, 0  # half-open: next call is a probe
            return False
        return True


def record_success(provider_id: uuid.UUID) -> None:
    with _lock:
        _states.pop(provider_id, None)


def record_failure(provider_id: uuid.UUID) -> None:
    now = time.monotonic()
    with _lock:
        st = _states.setdefault(provider_id, _State())
        if now - st.first_failure > WINDOW_S:
            st.failures, st.first_failure = 0, now
        st.failures += 1
        if st.failures >= FAILURE_THRESHOLD:
            st.opened_at = now


def state(provider_id: uuid.UUID) -> str:
    if is_open(provider_id):
        return "open"
    with _lock:
        st = _states.get(provider_id)
        return "degraded" if st and st.failures else "closed"


def reset_all() -> None:
    with _lock:
        _states.clear()
