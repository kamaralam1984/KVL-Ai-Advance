"""Deepgram streaming STT adapter (Phase 8.3), ADR-801.

Protocol (developers.deepgram.com, checked 2026-11-30):
- `wss://api.deepgram.com/v1/listen?...`, header `Authorization: Token <key>`.
- Audio is sent as binary frames. JSON control messages: `{"type":"KeepAlive"}` (at
  least every 10 s of silence, else the server closes with NET-0001), `{"type":"Finalize"}`,
  `{"type":"CloseStream"}`.
- Server messages: `Results` (`channel.alternatives[0].transcript|confidence|languages`,
  `is_final`, `speech_final`), `SpeechStarted` (needs `vad_events=true`),
  `UtteranceEnd` (needs `interim_results=true` + `utterance_end_ms`), `Metadata`, `Error`.
- `language=multi` with `model=nova-3` is code-switching (the documented list includes
  Hindi and English). Documented ≠ tested: `tested_languages` stays empty until our own
  recordings pass (8.9).

The API key never appears in logs, errors or events.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator, Callable
from typing import Any, Final
from urllib.parse import urlencode

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AdapterInfo,
    AudioChunk,
    AudioFormat,
    SttConfig,
    SttEvent,
    VoiceErrorCode,
    VoiceProviderError,
)
from app.services.voice.audio.buffer import BoundedQueue

DEFAULT_URL: Final = "wss://api.deepgram.com/v1/listen"
KEEPALIVE_EVERY_S: Final = 4.0  # docs: every 3-5 s; server closes after 10 s idle
UTTERANCE_END_MS: Final = 1000  # docs: >= 1000 (interim results arrive ~1/s)
DEFAULT_ENDPOINTING_MS: Final = 300  # tuned in 8.4 from measured data
MAX_EVENTS: Final = 1000
# From the Nova-3 multilingual row of Deepgram's language table (documented, not tested).
DOCUMENTED_LANGUAGES: Final = ("multi", "en", "hi", "bn", "gu", "kn", "mr", "ta", "te")
_ENCODING: Final = {"mulaw": "mulaw", "pcm16": "linear16"}

Connector = Callable[..., Any]


def _status_error(status: int) -> VoiceProviderError:
    code: VoiceErrorCode
    if status in (401, 403):
        code, msg = "auth_failed", "Deepgram rejected the API key."
    elif status == 429:
        code, msg = "rate_limited", "Deepgram rate limit reached."
    elif 400 <= status < 500:
        code, msg = "invalid_request", "Deepgram rejected the stream settings."
    else:
        code, msg = "unavailable", "Deepgram is unavailable."
    return VoiceProviderError("stt", code, msg, provider_code=str(status))


class DeepgramStt:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = "nova-3",
        url: str = DEFAULT_URL,
        connector: Connector = connect,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not api_key:
            raise ValueError("Deepgram API key is required")
        self._key = api_key
        self.model = model
        self.url = url
        self._connect = connector
        self.clock = clock

    def info(self) -> AdapterInfo:
        return AdapterInfo(
            adapter_key="deepgram",
            component="stt",
            model_key=self.model,
            streaming=True,
            cancellation=True,
            audio_formats=(TELEPHONY_MULAW_8K, AudioFormat("pcm16", 16000)),
            languages=DOCUMENTED_LANGUAGES,
            tested_languages=(),
        )

    def stream_url(self, config: SttConfig) -> str:
        if config.audio.encoding not in _ENCODING:
            raise VoiceProviderError("stt", "unsupported", "Unsupported audio encoding.")
        params = {
            "model": self.model,
            "language": config.language,
            "encoding": _ENCODING[config.audio.encoding],
            "sample_rate": config.audio.sample_rate,
            "channels": config.audio.channels,
            "interim_results": "true" if config.interim_results else "false",
            "endpointing": config.endpointing_ms or DEFAULT_ENDPOINTING_MS,
            "vad_events": "true",
            "punctuate": "true",
            "smart_format": "true",
        }
        if config.interim_results:
            params["utterance_end_ms"] = UTTERANCE_END_MS
        return f"{self.url}?{urlencode(params)}"

    async def open(self, config: SttConfig) -> DeepgramSession:
        try:
            ws = await self._connect(
                self.stream_url(config),
                additional_headers={"Authorization": f"Token {self._key}"},
                open_timeout=config.timeout_s,
                max_size=2**20,
            )
        except InvalidStatus as exc:
            raise _status_error(exc.response.status_code) from None
        except TimeoutError:
            raise VoiceProviderError("stt", "timeout", "Deepgram did not answer in time.") from None
        except (OSError, WebSocketException):
            raise VoiceProviderError("stt", "unavailable", "Could not reach Deepgram.") from None
        session = DeepgramSession(ws, config, self.clock)
        session.start()
        return session

    async def check(self) -> None:
        """Live credential/connectivity check: open and cleanly close a stream."""
        session = await self.open(SttConfig(language="multi", audio=TELEPHONY_MULAW_8K))
        await session.close()


class DeepgramSession:
    def __init__(self, ws: ClientConnection, config: SttConfig, clock: Callable[[], float]) -> None:
        self.ws = ws
        self.config = config
        self.clock = clock
        self._events: BoundedQueue[SttEvent] = BoundedQueue(MAX_EVENTS)
        self._seq = 0
        self._last_send = clock()
        self._in_speech = False
        self._closing = False
        self._closed = False
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._receive()),
            asyncio.create_task(self._keepalive()),
        ]

    @property
    def dropped_events(self) -> int:
        return self._events.stats.dropped

    # -------------------------------------------------------------- send

    async def send_audio(self, chunk: AudioChunk) -> None:
        if self._closing:
            return
        if chunk.format != self.config.audio:
            raise VoiceProviderError("stt", "invalid_request", "Audio format changed mid-stream.")
        try:
            await self.ws.send(chunk.data)
        except ConnectionClosed:
            self._emit_error("unavailable", "Deepgram closed the stream.")
            return
        self._last_send = self.clock()

    async def flush(self) -> None:
        """Ask for final results for the audio sent so far."""
        with contextlib.suppress(ConnectionClosed):
            await self.ws.send(json.dumps({"type": "Finalize"}))

    async def close(self) -> None:
        if self._closed:
            return
        self._closing = True
        with contextlib.suppress(ConnectionClosed, WebSocketException):
            await self.ws.send(json.dumps({"type": "CloseStream"}))
            # Let the server deliver remaining finals before we tear down.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(self._tasks[0]), 2.0)
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        with contextlib.suppress(Exception):
            await self.ws.close()
        self._closed = True
        self._events.close()

    # -------------------------------------------------------------- receive

    async def events(self) -> AsyncIterator[SttEvent]:
        while (event := await self._events.get()) is not None:
            yield event

    def _emit(self, kind: Any, **kw: Any) -> None:
        self._seq += 1
        self._events.put_nowait(SttEvent(kind=kind, seq=self._seq, at_monotonic=self.clock(), **kw))

    def _emit_error(self, code: VoiceErrorCode, message: str) -> None:
        self._emit("error", error=VoiceProviderError("stt", code, message))

    async def _keepalive(self) -> None:
        while not self._closing:
            await asyncio.sleep(KEEPALIVE_EVERY_S / 4)
            if self.clock() - self._last_send >= KEEPALIVE_EVERY_S:
                try:
                    await self.ws.send(json.dumps({"type": "KeepAlive"}))
                except ConnectionClosed:
                    return
                self._last_send = self.clock()

    async def _receive(self) -> None:
        try:
            async for raw in self.ws:
                if isinstance(raw, bytes):
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    self._emit_error("protocol_error", "Deepgram sent an unreadable message.")
                    continue
                if isinstance(msg, dict):
                    self._handle(msg)
        except ConnectionClosed:
            pass
        finally:
            # A close we did not ask for (clean or not) is a provider failure, and the
            # consumer must never wait forever: the event stream always ends here.
            if not self._closing:
                self._emit_error("unavailable", "Deepgram closed the stream unexpectedly.")
            self._events.close()

    def _handle(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "Results":
            alts = (msg.get("channel") or {}).get("alternatives") or [{}]
            alt = alts[0] if isinstance(alts[0], dict) else {}
            text = str(alt.get("transcript") or "").strip()
            langs = alt.get("languages") or []
            conf = alt.get("confidence")
            if text:
                if not self._in_speech:
                    # Some streams deliver text before SpeechStarted; keep the order sane.
                    self._in_speech = True
                    self._emit("speech_started")
                self._emit(
                    "final" if msg.get("is_final") else "partial",
                    text=text,
                    confidence=float(conf) if isinstance(conf, (int, float)) else None,
                    language=str(langs[0]) if langs else None,
                )
            if msg.get("speech_final") and self._in_speech:
                self._in_speech = False
                self._emit("speech_ended")
        elif kind == "SpeechStarted":
            if not self._in_speech:
                self._in_speech = True
                self._emit("speech_started")
        elif kind == "UtteranceEnd":
            if self._in_speech:  # docs: act only if no speech_final preceded it
                self._in_speech = False
                self._emit("speech_ended")
        elif kind == "Error":
            self._emit_error("protocol_error", "Deepgram reported a stream error.")
        # Metadata and other informational messages are ignored.
