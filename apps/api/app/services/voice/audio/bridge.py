"""Bidirectional media-stream bridge (Phase 8.2, spec §6), ADR-801.

One bridge per call. It owns the WebSocket and two bounded queues:

    WebSocket ──read loop──► inbound queue ──consumer──► sink.on_audio(...)
    engine ──send_audio/mark──► outbound queue ──egress──► WebSocket
    engine ──clear()──► drops queued output + sends `clear` (barge-in)

- The read loop never waits on the engine: a slow sink drops the oldest inbound frames
  (counted) instead of stalling the socket.
- The stream must `start` within START_TIMEOUT_S, and that start must match the call
  the session was issued for (call SID + account SID), so another call cannot attach.
- Audio counts as *played* only when Twilio echoes our `mark` (spec §5).
- Every exit path closes the queues, cancels the tasks and reports one reason.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final, Literal, Protocol

from app.services.voice.adapters.base import TELEPHONY_MULAW_8K, AudioChunk
from app.services.voice.audio import twilio_media as tm
from app.services.voice.audio.buffer import BoundedQueue
from app.services.voice.metrics import EGRESS_MS, SessionMetrics

START_TIMEOUT_S: Final = 10.0
# Twilio streams inbound audio continuously (silence included); a long gap means the
# transport is gone even if the socket has not closed yet.
IDLE_TIMEOUT_S: Final = 15.0
MAX_INBOUND_FRAMES: Final = 250  # 5 s of 20 ms frames
MAX_OUTBOUND_ITEMS: Final = 600  # 60 s of 100 ms frames
MAX_PENDING_MARKS: Final = 256

EndReason = Literal[
    "stream_stopped",
    "transport_disconnected",
    "start_timeout",
    "binding_mismatch",
    "protocol_error",
    "idle_timeout",
    "closed_by_engine",
]


class StreamClosedError(Exception):
    """The WebSocket went away (raised by the transport wrapper)."""


class WebSocketLike(Protocol):
    async def receive_text(self) -> str: ...
    async def send_text(self, data: str) -> None: ...


@dataclass(frozen=True)
class StreamBinding:
    session_id: uuid.UUID
    call_sid: str | None  # None only for sessions not tied to a provider call
    account_sid: str | None


class AudioSink(Protocol):
    """What the engine implements to consume the stream (pipeline arrives in 8.3+)."""

    async def on_start(self, bridge: MediaStreamBridge) -> None: ...
    async def on_audio(self, chunk: AudioChunk) -> None: ...
    async def on_dtmf(self, digit: str) -> None: ...
    async def on_mark(self, name: str, played_after_ms: float) -> None: ...
    async def on_stop(self, reason: str) -> None: ...


class NullSink:
    async def on_start(self, bridge: MediaStreamBridge) -> None:
        return None

    async def on_audio(self, chunk: AudioChunk) -> None:
        return None

    async def on_dtmf(self, digit: str) -> None:
        return None

    async def on_mark(self, name: str, played_after_ms: float) -> None:
        return None

    async def on_stop(self, reason: str) -> None:
        return None


@dataclass(frozen=True)
class BridgeEvent:
    event_type: str
    at_utc: datetime
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class BridgeResult:
    reason: EndReason
    stream_sid: str | None
    events: list[BridgeEvent]
    counters: dict[str, int]


# (kind, payload, queued_at, generation). `clear()` bumps the generation, so an item
# already taken off the queue but not yet sent is dropped too (no stale audio).
_Out = tuple[Literal["media"], bytes, float, int] | tuple[Literal["mark"], str, float, int]


class MediaStreamBridge:
    def __init__(
        self,
        ws: WebSocketLike,
        binding: StreamBinding,
        sink: AudioSink | None = None,
        *,
        metrics: SessionMetrics | None = None,
        start_timeout_s: float = START_TIMEOUT_S,
        idle_timeout_s: float = IDLE_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ws = ws
        self.binding = binding
        self.sink: AudioSink = sink or NullSink()
        self.metrics = metrics or SessionMetrics()
        self.start_timeout_s = start_timeout_s
        self.idle_timeout_s = idle_timeout_s
        self.clock = clock
        self.stream_sid: str | None = None
        self.start: tm.Start | None = None
        self.events: list[BridgeEvent] = []
        self._in: BoundedQueue[AudioChunk] = BoundedQueue(MAX_INBOUND_FRAMES)
        self._out: BoundedQueue[_Out] = BoundedQueue(MAX_OUTBOUND_ITEMS)
        self._pending_marks: dict[str, float] = {}
        self._send_lock = asyncio.Lock()
        self._stop = asyncio.Event()
        self._last_seq = 0
        self._in_seq = 0
        self._mark_seq = 0
        self._gen = 0

    # -------------------------------------------------------------- engine API

    @property
    def streaming(self) -> bool:
        return self.stream_sid is not None and not self._stop.is_set()

    def send_audio(self, audio: bytes) -> int:
        """Queue µ-law 8 kHz audio for the caller. Returns frames queued (0 if not live)."""
        if not self.streaming or not audio:
            return 0
        now = self.clock()
        n = 0
        for frame in tm.frames(audio):
            self._out.put_nowait(("media", frame, now, self._gen))
            n += 1
        return n

    def mark(self, name: str | None = None) -> str | None:
        """Queue a playback marker after the audio queued so far. Twilio echoes it once
        that audio has played; `sink.on_mark` then reports the confirmed delay."""
        if not self.streaming:
            return None
        if len(self._pending_marks) >= MAX_PENDING_MARKS:
            self.metrics.incr("marks_overflow")
            return None
        self._mark_seq += 1
        name = name or f"m{self._mark_seq}"
        self._pending_marks[name] = self.clock()
        self._out.put_nowait(("mark", name, self.clock(), self._gen))
        return name

    async def clear(self) -> int:
        """Barge-in: drop queued output and tell Twilio to discard buffered audio."""
        if not self.streaming or self.stream_sid is None:
            return 0
        self._gen += 1  # synchronous: nothing queued before this point can be sent
        dropped = self._out.clear()
        self._pending_marks.clear()  # Twilio returns cleared marks; they are not "played"
        await self._send(tm.clear_message(self.stream_sid))
        self.metrics.incr("audio_out_clears")
        self.metrics.incr("audio_out_cleared_frames", dropped)
        return dropped

    def close(self) -> None:
        """Engine-initiated end (policy, hangup, fatal error)."""
        self._stop.set()

    # -------------------------------------------------------------- run

    async def run(self) -> BridgeResult:
        try:
            start = await asyncio.wait_for(self._await_start(), self.start_timeout_s)
        except TimeoutError:
            return await self._finish("start_timeout", started=False)
        except tm.ProtocolError:
            self.metrics.incr("protocol_errors")
            return await self._finish("protocol_error", started=False)
        except StreamClosedError:
            return await self._finish("transport_disconnected", started=False)

        if not self._matches(start):
            return await self._finish("binding_mismatch", started=False)
        self.start, self.stream_sid = start, start.stream_sid
        self._event("stream.started", tracks=list(start.tracks))
        await self.sink.on_start(self)

        egress = asyncio.create_task(self._egress())
        consumer = asyncio.create_task(self._consume())
        reader = asyncio.create_task(self._read_loop())
        stopper = asyncio.create_task(self._stop.wait())
        try:
            done, _ = await asyncio.wait({reader, stopper}, return_when=asyncio.FIRST_COMPLETED)
            reason: EndReason = reader.result() if reader in done else "closed_by_engine"
        finally:
            self._stop.set()
            self._in.close()
            self._out.close()
            tasks: list[asyncio.Task[Any]] = [reader, stopper, egress, consumer]
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        return await self._finish(reason, started=True)

    async def _await_start(self) -> tm.Start:
        while True:
            msg = tm.parse(await self.ws.receive_text())
            if isinstance(msg, tm.Connected):
                self._event("stream.connected")
                continue
            if isinstance(msg, tm.Start):
                return msg
            raise tm.ProtocolError("Expected a start message.")

    def _matches(self, start: tm.Start) -> bool:
        b = self.binding
        ok = (b.call_sid is None or start.call_sid == b.call_sid) and (
            b.account_sid is None or start.account_sid == b.account_sid
        )
        if ok and start.custom_parameters.get("session_id") not in (None, str(b.session_id)):
            ok = False
        return ok

    async def _read_loop(self) -> EndReason:
        while True:
            try:
                raw = await asyncio.wait_for(self.ws.receive_text(), self.idle_timeout_s)
            except TimeoutError:
                return "idle_timeout"
            except StreamClosedError:
                return "transport_disconnected"
            try:
                msg = tm.parse(raw)
            except tm.ProtocolError:
                self.metrics.incr("protocol_errors")
                return "protocol_error"
            if isinstance(msg, (tm.Connected, tm.Start)):
                self.metrics.incr("protocol_errors")
                return "protocol_error"  # a second start would re-bind the stream
            if msg.seq <= self._last_seq:
                self.metrics.incr("audio_in_late")
                continue  # duplicate / out of order: never replayed
            self._last_seq = msg.seq
            if isinstance(msg, tm.Media):
                if msg.track not in ("inbound", "inbound_track"):
                    continue
                self._in_seq += 1
                self.metrics.incr("audio_in_frames")
                self.metrics.incr("audio_in_bytes", len(msg.payload))
                self._in.put_nowait(
                    AudioChunk(seq=self._in_seq, data=msg.payload, format=TELEPHONY_MULAW_8K)
                )
            elif isinstance(msg, tm.Mark):
                sent = self._pending_marks.pop(msg.name, None)
                if sent is not None:
                    self.metrics.incr("marks_confirmed")
                    await self.sink.on_mark(msg.name, round((self.clock() - sent) * 1000, 1))
            elif isinstance(msg, tm.Dtmf):
                self.metrics.incr("dtmf")
                await self.sink.on_dtmf(msg.digit)
            elif isinstance(msg, tm.Stop):
                return "stream_stopped"

    async def _consume(self) -> None:
        while (chunk := await self._in.get()) is not None:
            await self.sink.on_audio(chunk)

    async def _egress(self) -> None:
        while (item := await self._out.get()) is not None:
            if self.stream_sid is None:
                return
            if item[0] == "media":
                _, audio, queued_at, gen = item
                if await self._send(tm.media_message(self.stream_sid, audio), gen=gen):
                    self.metrics.observe_ms(EGRESS_MS, queued_at, self.clock())
                    self.metrics.incr("audio_out_frames")
                    self.metrics.incr("audio_out_bytes", len(audio))
                else:
                    self.metrics.incr("audio_out_stale_dropped")
            elif await self._send(tm.mark_message(self.stream_sid, item[1]), gen=item[3]):
                self.metrics.incr("marks_sent")

    async def _send(self, text: str, *, gen: int | None = None) -> bool:
        """Send one message. With `gen`, skip it if a clear() happened since it was
        queued (checked under the lock, right before the socket write)."""
        async with self._send_lock:
            if gen is not None and gen != self._gen:
                return False
            try:
                await self.ws.send_text(text)
            except StreamClosedError:
                self._stop.set()
                return False
            return True

    # -------------------------------------------------------------- finish

    def _event(self, event_type: str, **details: Any) -> None:
        self.events.append(BridgeEvent(event_type, datetime.now(UTC), details))

    async def _finish(self, reason: EndReason, *, started: bool) -> BridgeResult:
        self.metrics.incr("audio_in_dropped", self._in.stats.dropped)
        self.metrics.incr("audio_out_dropped", self._out.stats.dropped)
        self.metrics.counters["audio_in_queue_high_water"] = self._in.stats.high_water
        self.metrics.counters["audio_out_queue_high_water"] = self._out.stats.high_water
        self._event("stream.ended", reason=reason)
        if started:
            with contextlib.suppress(Exception):
                await self.sink.on_stop(reason)
        return BridgeResult(reason, self.stream_sid, self.events, dict(self.metrics.counters))


# Convenience for callers that only need an awaitable runner.
BridgeRunner = Callable[[MediaStreamBridge], Awaitable[BridgeResult]]
