"""Bounded async queues for the real-time audio path (Phase 8 spec §6, §19).

Memory never grows without limit: when a queue is full the *oldest* item is dropped
(for live audio, fresh frames matter more than stale ones) and counted. `clear()`
empties the queue at once (barge-in), and `close()` wakes every waiting reader.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass


@dataclass
class QueueStats:
    put: int = 0
    got: int = 0
    dropped: int = 0
    cleared: int = 0
    high_water: int = 0


class BoundedQueue[T]:
    def __init__(self, max_items: int) -> None:
        if max_items < 1:
            raise ValueError("max_items must be >= 1")
        self.max_items = max_items
        self._items: deque[T] = deque()
        self._ready = asyncio.Event()
        self._closed = False
        self.stats = QueueStats()

    def __len__(self) -> int:
        return len(self._items)

    @property
    def closed(self) -> bool:
        return self._closed

    def put_nowait(self, item: T) -> bool:
        """Never blocks. Returns False when the queue is closed (item discarded)."""
        if self._closed:
            return False
        if len(self._items) >= self.max_items:
            self._items.popleft()
            self.stats.dropped += 1
        self._items.append(item)
        self.stats.put += 1
        self.stats.high_water = max(self.stats.high_water, len(self._items))
        self._ready.set()
        return True

    async def get(self) -> T | None:
        """Next item, or None once the queue is closed and drained."""
        while not self._items:
            if self._closed:
                return None
            self._ready.clear()
            await self._ready.wait()
        self.stats.got += 1
        return self._items.popleft()

    def clear(self) -> int:
        n = len(self._items)
        self._items.clear()
        self.stats.cleared += n
        return n

    def close(self) -> None:
        self._closed = True
        self._ready.set()
