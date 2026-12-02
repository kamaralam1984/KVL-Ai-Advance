"""Twilio Media Streams wire protocol (bidirectional `<Connect><Stream>`), ADR-801.

Inbound events: connected, start, media, mark, dtmf, stop. Outbound: media, mark,
clear. Everything inbound is validated (size, JSON shape, base64, audio format) before
the engine sees it; anything malformed raises `ProtocolError` and the stream is closed.
Raw audio bytes are never logged.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, field
from typing import Any, Final
from xml.sax.saxutils import quoteattr

from app.services.voice.adapters.base import TELEPHONY_MULAW_8K

MAX_MESSAGE_BYTES: Final = 64 * 1024
# Twilio sends 20 ms frames (160 bytes at 8 kHz µ-law). Allow generous headroom but
# refuse anything that is clearly not a telephony frame.
MAX_INBOUND_AUDIO_BYTES: Final = 8000  # 1 s
OUTBOUND_FRAME_BYTES: Final = 800  # 100 ms per outbound media message
MAX_ID_LEN: Final = 64
DTMF_DIGITS: Final = frozenset("0123456789*#ABCD")


class ProtocolError(ValueError):
    """Malformed or unexpected stream message (safe message, no payload content)."""


@dataclass(frozen=True)
class Connected:
    protocol: str


@dataclass(frozen=True)
class Start:
    seq: int
    stream_sid: str
    call_sid: str
    account_sid: str
    tracks: tuple[str, ...]
    custom_parameters: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Media:
    seq: int
    chunk: int
    timestamp_ms: int
    track: str
    payload: bytes


@dataclass(frozen=True)
class Mark:
    seq: int
    name: str


@dataclass(frozen=True)
class Dtmf:
    seq: int
    digit: str


@dataclass(frozen=True)
class Stop:
    seq: int
    call_sid: str | None


Inbound = Connected | Start | Media | Mark | Dtmf | Stop


def _int(value: Any, what: str) -> int:
    try:
        out = int(value)
    except (TypeError, ValueError):
        raise ProtocolError(f"Invalid {what}.") from None
    if out < 0:
        raise ProtocolError(f"Invalid {what}.")
    return out


def _id(value: Any, what: str) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= MAX_ID_LEN or not value.isalnum():
        raise ProtocolError(f"Invalid {what}.")
    return value


def _obj(msg: dict[str, Any], key: str) -> dict[str, Any]:
    value = msg.get(key)
    if not isinstance(value, dict):
        raise ProtocolError(f"Missing {key}.")
    return value


def parse(raw: str | bytes) -> Inbound:
    if len(raw) > MAX_MESSAGE_BYTES:
        raise ProtocolError("Message too large.")
    try:
        msg = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ProtocolError("Message is not JSON.") from None
    if not isinstance(msg, dict):
        raise ProtocolError("Message is not an object.")
    event = msg.get("event")
    if event == "connected":
        return Connected(protocol=str(msg.get("protocol", ""))[:32])
    seq = _int(msg.get("sequenceNumber"), "sequence number")
    if event == "start":
        start = _obj(msg, "start")
        fmt = start.get("mediaFormat")
        if not isinstance(fmt, dict) or (
            fmt.get("encoding"),
            _int(fmt.get("sampleRate"), "sample rate"),
            _int(fmt.get("channels"), "channels"),
        ) != ("audio/x-mulaw", TELEPHONY_MULAW_8K.sample_rate, TELEPHONY_MULAW_8K.channels):
            raise ProtocolError("Unsupported audio format.")
        tracks = start.get("tracks") or []
        params = start.get("customParameters") or {}
        if not isinstance(tracks, list) or not isinstance(params, dict):
            raise ProtocolError("Invalid start message.")
        return Start(
            seq=seq,
            stream_sid=_id(start.get("streamSid") or msg.get("streamSid"), "stream id"),
            call_sid=_id(start.get("callSid"), "call id"),
            account_sid=_id(start.get("accountSid"), "account id"),
            tracks=tuple(str(t)[:16] for t in tracks[:4]),
            custom_parameters={str(k)[:64]: str(v)[:256] for k, v in list(params.items())[:10]},
        )
    if event == "media":
        media = _obj(msg, "media")
        payload = media.get("payload")
        if not isinstance(payload, str) or len(payload) > MAX_INBOUND_AUDIO_BYTES * 4 // 3 + 4:
            raise ProtocolError("Invalid audio payload.")
        try:
            data = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError):
            raise ProtocolError("Invalid audio payload.") from None
        if not data or len(data) > MAX_INBOUND_AUDIO_BYTES:
            raise ProtocolError("Invalid audio payload size.")
        return Media(
            seq=seq,
            chunk=_int(media.get("chunk"), "chunk"),
            timestamp_ms=_int(media.get("timestamp"), "timestamp"),
            track=str(media.get("track", "inbound"))[:16],
            payload=data,
        )
    if event == "mark":
        name = _obj(msg, "mark").get("name")
        if not isinstance(name, str) or not 0 < len(name) <= MAX_ID_LEN:
            raise ProtocolError("Invalid mark.")
        return Mark(seq=seq, name=name)
    if event == "dtmf":
        digit = _obj(msg, "dtmf").get("digit")
        if digit not in DTMF_DIGITS:
            raise ProtocolError("Invalid DTMF digit.")
        return Dtmf(seq=seq, digit=str(digit))
    if event == "stop":
        stop = msg.get("stop")
        call_sid = stop.get("callSid") if isinstance(stop, dict) else None
        return Stop(seq=seq, call_sid=call_sid if isinstance(call_sid, str) else None)
    raise ProtocolError("Unknown event.")


# ------------------------------------------------------------------ outbound


def media_message(stream_sid: str, audio: bytes) -> str:
    return json.dumps(
        {
            "event": "media",
            "streamSid": stream_sid,
            "media": {"payload": base64.b64encode(audio).decode("ascii")},
        }
    )


def mark_message(stream_sid: str, name: str) -> str:
    return json.dumps({"event": "mark", "streamSid": stream_sid, "mark": {"name": name}})


def clear_message(stream_sid: str) -> str:
    return json.dumps({"event": "clear", "streamSid": stream_sid})


def frames(audio: bytes, size: int = OUTBOUND_FRAME_BYTES) -> list[bytes]:
    return [audio[i : i + size] for i in range(0, len(audio), size)]


def connect_stream_twiml(stream_url: str, parameters: dict[str, str] | None = None) -> str:
    """TwiML that bridges the answered call into the bidirectional media stream."""
    params = "".join(
        f"<Parameter name={quoteattr(k)} value={quoteattr(v)}/>"
        for k, v in (parameters or {}).items()
    )
    return (
        f"<Response><Connect><Stream url={quoteattr(stream_url)}>{params}"
        "</Stream></Connect></Response>"
    )
