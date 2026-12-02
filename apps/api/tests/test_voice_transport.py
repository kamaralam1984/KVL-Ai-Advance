"""Phase 8.2 — media-stream transport (spec §6): Twilio Media Streams protocol
validation, bounded audio queues and the bidirectional bridge (start binding, ingress,
egress, marks, clear/barge-in, timeouts, disconnects, out-of-order frames, cleanup).
Pure asyncio with a fake socket; no network, no database."""

from __future__ import annotations

import asyncio
import base64
import json
import uuid
import xml.etree.ElementTree as ET
from typing import Any

import pytest

from app.services.voice.adapters.base import AudioChunk
from app.services.voice.audio import twilio_media as tm
from app.services.voice.audio.bridge import (
    MediaStreamBridge,
    StreamBinding,
    StreamClosedError,
)
from app.services.voice.audio.buffer import BoundedQueue

SID = "MZ" + "a" * 32
CALL = "CA" + "b" * 32
ACCOUNT = "AC" + "c" * 32
SESSION = uuid.uuid4()
BINDING = StreamBinding(SESSION, CALL, ACCOUNT)
FRAME = bytes(range(160))  # 20 ms of µ-law
DISCONNECT = object()
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def start_msg(seq: int = 1, **over: Any) -> str:
    start = {
        "streamSid": SID,
        "callSid": CALL,
        "accountSid": ACCOUNT,
        "tracks": ["inbound"],
        "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
        "customParameters": {"session_id": str(SESSION)},
        **over,
    }
    return json.dumps({"event": "start", "sequenceNumber": str(seq), "start": start})


def media_msg(seq: int, payload: bytes = FRAME, track: str = "inbound") -> str:
    return json.dumps(
        {
            "event": "media",
            "sequenceNumber": str(seq),
            "streamSid": SID,
            "media": {
                "track": track,
                "chunk": str(seq),
                "timestamp": str(seq * 20),
                "payload": base64.b64encode(payload).decode(),
            },
        }
    )


def event(name: str, seq: int, **body: Any) -> str:
    return json.dumps({"event": name, "sequenceNumber": str(seq), "streamSid": SID, **body})


class FakeSocket:
    def __init__(self) -> None:
        self.incoming: asyncio.Queue[object] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.closed_on_send = False

    def feed(self, *items: object) -> None:
        for item in items:
            self.incoming.put_nowait(item)

    async def receive_text(self) -> str:
        item = await self.incoming.get()
        if item is DISCONNECT:
            raise StreamClosedError
        return str(item)

    async def send_text(self, data: str) -> None:
        if self.closed_on_send:
            raise StreamClosedError
        self.sent.append(json.loads(data))


class RecordingSink:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.started = False
        self.audio: list[AudioChunk] = []
        self.dtmf: list[str] = []
        self.marks: list[tuple[str, float]] = []
        self.stopped: str | None = None

    async def on_start(self, bridge: MediaStreamBridge) -> None:
        self.started = True

    async def on_audio(self, chunk: AudioChunk) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        self.audio.append(chunk)

    async def on_dtmf(self, digit: str) -> None:
        self.dtmf.append(digit)

    async def on_mark(self, name: str, played_after_ms: float) -> None:
        self.marks.append((name, played_after_ms))

    async def on_stop(self, reason: str) -> None:
        self.stopped = reason


async def until(cond: Any, timeout: float = 2.0) -> None:
    async def wait() -> None:
        while not cond():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(wait(), timeout)


# ------------------------------------------------------------------ protocol


def test_parse_valid_messages() -> None:
    assert isinstance(tm.parse('{"event":"connected","protocol":"Call"}'), tm.Connected)
    s = tm.parse(start_msg())
    assert isinstance(s, tm.Start) and s.stream_sid == SID and s.call_sid == CALL
    assert s.custom_parameters == {"session_id": str(SESSION)}
    m = tm.parse(media_msg(2))
    assert isinstance(m, tm.Media) and m.payload == FRAME and m.timestamp_ms == 40
    assert tm.parse(event("mark", 3, mark={"name": "m1"})) == tm.Mark(3, "m1")
    assert tm.parse(event("dtmf", 4, dtmf={"digit": "5"})) == tm.Dtmf(4, "5")
    assert tm.parse(event("stop", 5, stop={"callSid": CALL})) == tm.Stop(5, CALL)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[1,2]",
        '{"event":"media"}',  # no sequence number
        event("unknown", 1),
        start_msg(mediaFormat={"encoding": "audio/l16", "sampleRate": 16000, "channels": 1}),
        start_msg(callSid="CA/../x"),
        media_msg(2, payload=b""),
        media_msg(2, payload=b"x" * 9000),  # > 1 s of audio in one frame
        event("media", 2, media={"payload": "%%%not-base64%%%", "chunk": "1", "timestamp": "1"}),
        event("dtmf", 2, dtmf={"digit": "X"}),
        event("mark", 2, mark={"name": ""}),
        "x" * (tm.MAX_MESSAGE_BYTES + 1),
    ],
)
def test_parse_rejects_malformed_messages(raw: str) -> None:
    with pytest.raises(tm.ProtocolError):
        tm.parse(raw)


def test_outbound_messages_and_twiml() -> None:
    assert json.loads(tm.clear_message(SID)) == {"event": "clear", "streamSid": SID}
    media = json.loads(tm.media_message(SID, b"\x01\x02"))
    assert base64.b64decode(media["media"]["payload"]) == b"\x01\x02"
    assert [len(f) for f in tm.frames(b"x" * 2000)] == [800, 800, 400]
    url = 'wss://h/api/v1/voice/stream/t"<x>'
    twiml = tm.connect_stream_twiml(url, {"session_id": "s&1"})
    stream = ET.fromstring(twiml).find("./Connect/Stream")  # noqa: S314 - our own TwiML
    assert stream is not None and stream.get("url") == url
    param = stream.find("Parameter")
    assert param is not None and param.get("value") == "s&1"


# ------------------------------------------------------------------ buffer


async def test_bounded_queue_drops_oldest_clears_and_closes() -> None:
    q: BoundedQueue[int] = BoundedQueue(3)
    for i in range(5):
        q.put_nowait(i)
    assert len(q) == 3 and q.stats.dropped == 2 and q.stats.high_water == 3
    assert await q.get() == 2  # oldest kept item
    assert q.clear() == 2 and len(q) == 0
    waiter = asyncio.create_task(q.get())
    await asyncio.sleep(0)
    q.close()
    assert await waiter is None
    assert q.put_nowait(9) is False
    with pytest.raises(ValueError):
        BoundedQueue(0)


# ------------------------------------------------------------------ bridge


async def test_full_stream_ingress_egress_marks_dtmf_and_stop() -> None:
    ws, sink = FakeSocket(), RecordingSink()
    bridge = MediaStreamBridge(ws, BINDING, sink)
    ws.feed('{"event":"connected","protocol":"Call"}', start_msg(1))
    task = asyncio.create_task(bridge.run())
    await until(lambda: sink.started)

    ws.feed(media_msg(2), media_msg(3), event("dtmf", 4, dtmf={"digit": "7"}))
    await until(lambda: len(sink.audio) == 2 and sink.dtmf == ["7"])
    assert [c.seq for c in sink.audio] == [1, 2] and sink.audio[0].data == FRAME

    assert bridge.send_audio(b"\xff" * 1600) == 2  # 2 x 100 ms frames
    mark = bridge.mark()
    await until(lambda: len(ws.sent) == 3)
    assert [m["event"] for m in ws.sent] == ["media", "media", "mark"]
    assert all(m["streamSid"] == SID for m in ws.sent)
    ws.feed(event("mark", 5, mark={"name": mark}))  # Twilio: that audio has played
    await until(lambda: len(sink.marks) == 1)
    assert sink.marks[0][0] == mark and sink.marks[0][1] >= 0

    ws.feed(event("stop", 6, stop={"callSid": CALL}))
    result = await asyncio.wait_for(task, 2)
    assert result.reason == "stream_stopped" and sink.stopped == "stream_stopped"
    c = result.counters
    assert c["audio_in_frames"] == 2 and c["audio_in_bytes"] == 320
    assert c["audio_out_frames"] == 2 and c["audio_out_bytes"] == 1600
    assert c["marks_sent"] == 1 and c["marks_confirmed"] == 1 and c["dtmf"] == 1
    assert [e.event_type for e in result.events] == [
        "stream.connected",
        "stream.started",
        "stream.ended",
    ]
    assert bridge.send_audio(FRAME) == 0  # nothing is queued after the stream ended


async def test_start_must_match_the_sessions_call() -> None:
    for wrong in (
        start_msg(callSid="CA" + "9" * 32),
        start_msg(accountSid="AC" + "9" * 32),
        start_msg(customParameters={"session_id": str(uuid.uuid4())}),
    ):
        ws, sink = FakeSocket(), RecordingSink()
        ws.feed(wrong)
        result = await MediaStreamBridge(ws, BINDING, sink).run()
        assert result.reason == "binding_mismatch" and not sink.started and not ws.sent


async def test_start_timeout_protocol_error_and_disconnect_before_start() -> None:
    ws = FakeSocket()
    r = await MediaStreamBridge(ws, BINDING, start_timeout_s=0.05).run()
    assert r.reason == "start_timeout"

    ws = FakeSocket()
    ws.feed(media_msg(1))  # media before start
    assert (await MediaStreamBridge(ws, BINDING).run()).reason == "protocol_error"

    ws = FakeSocket()
    ws.feed(DISCONNECT)
    assert (await MediaStreamBridge(ws, BINDING).run()).reason == "transport_disconnected"


async def test_out_of_order_duplicate_and_outbound_track_frames_are_dropped() -> None:
    ws, sink = FakeSocket(), RecordingSink()
    ws.feed(start_msg(1), media_msg(3), media_msg(2), media_msg(3), media_msg(4, track="outbound"))
    ws.feed(media_msg(5), event("stop", 6))
    result = await MediaStreamBridge(ws, BINDING, sink).run()
    assert result.reason == "stream_stopped"
    assert len(sink.audio) == 2 and result.counters["audio_in_late"] == 2


async def test_second_start_or_garbage_mid_stream_ends_with_protocol_error() -> None:
    for bad in (start_msg(2), "garbage"):
        ws = FakeSocket()
        ws.feed(start_msg(1), bad)
        result = await MediaStreamBridge(ws, BINDING).run()
        assert result.reason == "protocol_error" and result.counters["protocol_errors"] == 1


async def test_clear_drops_queued_and_in_flight_output_for_barge_in() -> None:
    ws, sink = FakeSocket(), RecordingSink()
    bridge = MediaStreamBridge(ws, BINDING, sink)
    ws.feed(start_msg(1))
    task = asyncio.create_task(bridge.run())
    await until(lambda: sink.started)
    # Hold the send lock: egress takes a frame off the queue and waits ("in flight").
    await bridge._send_lock.acquire()
    bridge.send_audio(b"\x7f" * 8000)  # 10 frames
    bridge.mark("reply-1")
    await asyncio.sleep(0.01)  # egress now holds one popped frame, blocked on the lock
    clearing = asyncio.create_task(bridge.clear())
    await asyncio.sleep(0)
    bridge._send_lock.release()
    dropped = await clearing
    await asyncio.sleep(0.01)
    assert dropped >= 9
    assert {"event": "clear", "streamSid": SID} in ws.sent
    assert not any(m["event"] in ("media", "mark") for m in ws.sent)  # no stale audio
    ws.feed(event("mark", 2, mark={"name": "reply-1"}))  # cleared mark is not "played"
    ws.feed(event("stop", 3))
    result = await asyncio.wait_for(task, 2)
    assert sink.marks == [] and result.counters["audio_out_clears"] == 1
    assert result.counters.get("audio_out_stale_dropped", 0) >= 1
    # After the clear, new audio flows again.
    assert result.counters.get("audio_out_frames", 0) == 0


async def test_engine_close_idle_timeout_and_send_failure() -> None:
    ws, sink = FakeSocket(), RecordingSink()
    bridge = MediaStreamBridge(ws, BINDING, sink)
    ws.feed(start_msg(1))
    task = asyncio.create_task(bridge.run())
    await until(lambda: sink.started)
    bridge.close()
    assert (await asyncio.wait_for(task, 2)).reason == "closed_by_engine"

    ws = FakeSocket()
    ws.feed(start_msg(1))
    r = await MediaStreamBridge(ws, BINDING, idle_timeout_s=0.05).run()
    assert r.reason == "idle_timeout"

    ws, sink = FakeSocket(), RecordingSink()
    bridge = MediaStreamBridge(ws, BINDING, sink)
    ws.feed(start_msg(1))
    task = asyncio.create_task(bridge.run())
    await until(lambda: sink.started)
    ws.closed_on_send = True  # provider socket dies while we send
    bridge.send_audio(FRAME)
    assert (await asyncio.wait_for(task, 2)).reason == "closed_by_engine"


async def test_slow_consumer_never_blocks_the_socket_and_memory_is_bounded() -> None:
    ws, sink = FakeSocket(), RecordingSink(delay=0.05)
    n = 400  # more than the inbound queue holds
    ws.feed(start_msg(1), *(media_msg(i) for i in range(2, n + 2)), event("stop", n + 2))
    result = await asyncio.wait_for(MediaStreamBridge(ws, BINDING, sink).run(), 5)
    assert result.reason == "stream_stopped"  # reader finished while the sink lagged
    c = result.counters
    assert c["audio_in_frames"] == n
    assert c["audio_in_dropped"] > 0 and c["audio_in_queue_high_water"] <= 250
