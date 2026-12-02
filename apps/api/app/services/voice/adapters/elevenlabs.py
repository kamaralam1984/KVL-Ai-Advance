"""ElevenLabs streaming TTS adapter (Phase 8.6, spec §11), ADR-801.

Protocol (elevenlabs.io/docs, checked 2026-11-30), single-context "stream-input":
- `wss://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream-input?model_id=...&output_format=...`
  with header `xi-api-key`.
- First message `{"text": " ", "voice_settings": {...}, "generation_config":
  {"chunk_length_schedule": [...]}}`; then text chunks ending in a space, optional
  `"flush": true`; `{"text": ""}` ends input.
- Server: `{"audio": "<base64>", ...}` chunks, then `{"isFinal": true}`.
- Model `eleven_flash_v2_5` (documented ~100 ms median model latency, 32 languages incl.
  Hindi); output `ulaw_8000` = Twilio's format, so no transcoding.

One connection per AI reply: barge-in closes it, so no audio from a cancelled reply can
ever reach a later one. Voices come only from the provider catalogue (no cloning).
Undocumented items (error JSON, close codes) are treated defensively: any non-audio,
non-final message with an error field, or an early close, is a provider failure.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import json
import re
from collections.abc import AsyncIterator, Callable
from typing import Any, Final
from urllib.parse import quote, urlencode

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AdapterInfo,
    AudioChunk,
    AudioFormat,
    TtsConfig,
    VoiceErrorCode,
    VoiceProviderError,
)

DEFAULT_BASE: Final = "wss://api.elevenlabs.io"
DEFAULT_MODEL: Final = "eleven_flash_v2_5"
LANGUAGE_CODE_MODELS: Final = ("eleven_flash_v2_5", "eleven_turbo_v2_5")
# Smaller first threshold = earlier first audio (docs: each value 50-500 chars).
CHUNK_SCHEDULE: Final = [50, 90, 120, 160]
INACTIVITY_TIMEOUT_S: Final = 30
MAX_AUDIO_CHUNK_BYTES: Final = 1_000_000
_VOICE_ID: Final = re.compile(r"^[A-Za-z0-9]{1,64}$")
_OUTPUT: Final = {
    TELEPHONY_MULAW_8K: "ulaw_8000",
    AudioFormat("pcm16", 16000): "pcm_16000",
}
DOCUMENTED_LANGUAGES: Final = (
    "en", "hi", "ta", "ja", "zh", "de", "fr", "ko", "pt", "it", "es", "id", "nl", "tr",
    "fil", "pl", "sv", "bg", "ro", "ar", "cs", "el", "fi", "hr", "ms", "sk", "da", "uk",
    "ru", "hu", "no", "vi",
)  # fmt: skip

Connector = Callable[..., Any]


def _status_error(status: int) -> VoiceProviderError:
    code: VoiceErrorCode
    if status in (401, 403):
        code, msg = "auth_failed", "ElevenLabs rejected the API key."
    elif status == 429:
        code, msg = "rate_limited", "ElevenLabs rate or concurrency limit reached."
    elif 400 <= status < 500:
        code, msg = "invalid_request", "ElevenLabs rejected the voice settings."
    else:
        code, msg = "unavailable", "ElevenLabs is unavailable."
    return VoiceProviderError("tts", code, msg, provider_code=str(status))


class ElevenLabsTts:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE,
        connector: Connector = connect,
    ) -> None:
        if not api_key:
            raise ValueError("ElevenLabs API key is required")
        self._key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._connect = connector

    def info(self) -> AdapterInfo:
        return AdapterInfo(
            adapter_key="elevenlabs",
            component="tts",
            model_key=self.model,
            streaming=True,
            cancellation=True,
            audio_formats=tuple(_OUTPUT),
            languages=DOCUMENTED_LANGUAGES,
            tested_languages=(),
        )

    def stream_url(self, config: TtsConfig) -> str:
        if not _VOICE_ID.match(config.voice_id):
            raise VoiceProviderError("tts", "invalid_request", "Invalid voice id.")
        if config.output not in _OUTPUT:
            raise VoiceProviderError("tts", "unsupported", "Unsupported output audio format.")
        params: dict[str, Any] = {
            "model_id": self.model,
            "output_format": _OUTPUT[config.output],
            "inactivity_timeout": INACTIVITY_TIMEOUT_S,
            # Docs disagree on the Flash default; set it explicitly so numbers, dates and
            # prices are spoken as words (correctness over a few ms).
            "apply_text_normalization": "on",
        }
        # Only the v2.5 models accept language enforcement (docs); others auto-detect.
        if config.language and config.language != "multi" and self.model in LANGUAGE_CODE_MODELS:
            params["language_code"] = config.language
        voice = quote(config.voice_id, safe="")
        return f"{self.base_url}/v1/text-to-speech/{voice}/stream-input?{urlencode(params)}"

    async def open(self, config: TtsConfig) -> ElevenLabsStream:
        url = self.stream_url(config)
        try:
            ws = await self._connect(
                url,
                additional_headers={"xi-api-key": self._key},
                open_timeout=config.timeout_s,
                max_size=2**21,
            )
        except InvalidStatus as exc:
            raise _status_error(exc.response.status_code) from None
        except TimeoutError:
            raise VoiceProviderError(
                "tts", "timeout", "ElevenLabs did not answer in time."
            ) from None
        except (OSError, WebSocketException):
            raise VoiceProviderError("tts", "unavailable", "Could not reach ElevenLabs.") from None
        stream = ElevenLabsStream(ws, config)
        try:
            await ws.send(
                json.dumps(
                    {
                        "text": " ",
                        "voice_settings": config.voice.payload(),
                        "generation_config": {"chunk_length_schedule": CHUNK_SCHEDULE},
                    }
                )
            )
        except ConnectionClosed:
            raise VoiceProviderError(
                "tts", "unavailable", "ElevenLabs closed the stream."
            ) from None
        return stream


class ElevenLabsStream:
    def __init__(self, ws: ClientConnection, config: TtsConfig) -> None:
        self.ws = ws
        self.config = config
        self._seq = 0
        self._cancelled = False
        self._input_closed = False
        self.chars_sent = 0

    async def send_text(self, text: str, *, flush: bool = False) -> None:
        if self._cancelled or self._input_closed or not text.strip():
            return
        text = text if text.endswith(" ") else text + " "  # docs: end each chunk with a space
        try:
            await self.ws.send(json.dumps({"text": text, "flush": flush}))
        except ConnectionClosed:
            if not self._cancelled:
                raise VoiceProviderError(
                    "tts", "unavailable", "ElevenLabs closed the stream."
                ) from None
            return
        self.chars_sent += len(text)

    async def end_input(self) -> None:
        """No more text for this reply: the server finishes and sends isFinal."""
        if self._cancelled or self._input_closed:
            return
        self._input_closed = True
        with contextlib.suppress(ConnectionClosed):
            await self.ws.send(json.dumps({"text": ""}))

    async def cancel(self) -> None:
        """Barge-in: stop now. Closing the socket discards everything still queued."""
        self._cancelled = True
        with contextlib.suppress(Exception):
            await self.ws.close()

    async def close(self) -> None:
        await self.cancel()

    async def audio(self) -> AsyncIterator[AudioChunk]:
        """Audio chunks in order; ends after the provider's isFinal (a last empty chunk
        with is_final=True), or silently after cancel(). Failures raise."""
        try:
            async for raw in self.ws:
                if self._cancelled:
                    return
                try:
                    msg = json.loads(raw)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    raise VoiceProviderError(
                        "tts", "protocol_error", "ElevenLabs sent an unreadable message."
                    ) from None
                if not isinstance(msg, dict):
                    continue
                audio = msg.get("audio")
                if audio:
                    yield self._chunk(audio)
                if msg.get("isFinal"):
                    self._seq += 1
                    yield AudioChunk(
                        seq=self._seq, data=b"", format=self.config.output, is_final=True
                    )
                    return
                if not audio and (msg.get("error") or msg.get("message")):
                    raise VoiceProviderError(
                        "tts", "protocol_error", "ElevenLabs reported an error."
                    )
        except ConnectionClosed:
            pass
        if not self._cancelled:
            raise VoiceProviderError(
                "tts", "unavailable", "ElevenLabs closed the stream before the reply finished."
            )

    def _chunk(self, audio_b64: Any) -> AudioChunk:
        if not isinstance(audio_b64, str) or len(audio_b64) > MAX_AUDIO_CHUNK_BYTES * 4 // 3 + 4:
            raise VoiceProviderError("tts", "protocol_error", "Invalid audio chunk.")
        try:
            data = base64.b64decode(audio_b64, validate=True)
        except (binascii.Error, ValueError):
            raise VoiceProviderError("tts", "protocol_error", "Invalid audio chunk.") from None
        if self.config.output.encoding == "pcm16" and len(data) % 2:
            raise VoiceProviderError("tts", "protocol_error", "Truncated PCM audio chunk.")
        self._seq += 1
        return AudioChunk(seq=self._seq, data=data, format=self.config.output)
