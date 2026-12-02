# ruff: noqa: E501
"""Self-hosted TTS adapter (kvl-tts service, Piper on CPU): zero per-character cost.

Same streaming contract as the ElevenLabs adapter: the pipeline sends sentence chunks
(`send_text(..., flush=True)`), then `end_input()`; `audio()` yields 8 kHz μ-law chunks
in order and ends with an empty `is_final` chunk. Each text chunk becomes one streamed
HTTP request to the internal service, processed strictly in order by one worker task,
so the first sentence is spoken while later ones are still being written. `cancel()`
(barge-in) stops the worker; nothing from a cancelled reply can reach a later one.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import AsyncIterator
from typing import Final

import httpx

from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    AdapterInfo,
    AudioChunk,
    AudioFormat,
    TtsConfig,
    VoiceErrorCode,
    VoiceProviderError,
)

MODEL: Final = "piper"
LANGUAGES: Final = ("hi", "en")
_VOICE_ID: Final = re.compile(r"^[a-z0-9]{3,48}$")
_FORMATS: Final = {TELEPHONY_MULAW_8K: "ulaw_8000", AudioFormat("pcm16", 16000): "pcm_16000"}
_END: Final = object()
# Test hook: tests inject an httpx MockTransport (never used in production).
_TEST_TRANSPORT: dict[str, httpx.AsyncBaseTransport | None] = {"kvl_local": None}
_SYNC_TEST_TRANSPORT: dict[str, httpx.BaseTransport | None] = {"kvl_local": None}


def steadiness(stability: float) -> float:
    """The profile's `stability` control is Piper's steadiness (0..1, higher = more even)."""
    return min(1.0, max(0.0, stability))


class LocalTts:
    def __init__(self, base_url: str, token: str) -> None:
        if not base_url or not token:
            raise ValueError("KVL_TTS_URL and KVL_TTS_TOKEN are required")
        self.base_url = base_url.rstrip("/")
        self._token = token
        self.model = MODEL

    def info(self) -> AdapterInfo:
        return AdapterInfo(
            adapter_key="kvl_local",
            component="tts",
            model_key=MODEL,
            streaming=True,
            cancellation=True,
            audio_formats=tuple(_FORMATS),
            languages=LANGUAGES,
        )

    async def open(self, config: TtsConfig) -> LocalStream:
        if not _VOICE_ID.match(config.voice_id):
            raise VoiceProviderError("tts", "invalid_request", "Invalid voice id.")
        if config.output not in _FORMATS:
            raise VoiceProviderError("tts", "unsupported", "Unsupported output audio format.")
        client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(config.timeout_s, read=max(config.timeout_s, 30.0)),
            headers={"Authorization": f"Bearer {self._token}"},
            transport=_TEST_TRANSPORT["kvl_local"],
        )
        return LocalStream(client, config)

    async def check(self) -> None:
        """Live check: the service answers and lists voices (no synthesis)."""
        async with httpx.AsyncClient(
            base_url=self.base_url, timeout=5.0, headers={"Authorization": f"Bearer {self._token}"},
            transport=_TEST_TRANSPORT["kvl_local"],
        ) as c:  # fmt: skip
            try:
                res = await c.get("/v1/voices")
            except httpx.HTTPError:
                raise VoiceProviderError(
                    "tts", "unavailable", "Could not reach the local TTS service."
                ) from None
        if res.status_code == 401:
            raise VoiceProviderError(
                "tts", "auth_failed", "The local TTS service rejected the token."
            )
        if res.status_code != 200:
            raise VoiceProviderError("tts", "unavailable", "The local TTS service is not ready.")


class LocalStream:
    def __init__(self, client: httpx.AsyncClient, config: TtsConfig) -> None:
        self.client = client
        self.config = config
        self._texts: asyncio.Queue[object] = asyncio.Queue()
        self._out: asyncio.Queue[object] = asyncio.Queue()
        self._seq = 0
        self._cancelled = False
        self._input_closed = False
        self.chars_sent = 0
        self._worker = asyncio.create_task(self._run())

    async def send_text(self, text: str, *, flush: bool = False) -> None:
        if self._cancelled or self._input_closed or not text.strip():
            return
        self.chars_sent += len(text)
        await self._texts.put(text.strip())

    async def end_input(self) -> None:
        if self._cancelled or self._input_closed:
            return
        self._input_closed = True
        await self._texts.put(_END)

    async def _run(self) -> None:
        body = {
            "voice_id": self.config.voice_id,
            "format": _FORMATS[self.config.output],
            "speed": min(1.3, max(0.7, self.config.voice.speed)),
            "steadiness": steadiness(self.config.voice.stability),
        }
        try:
            while True:
                item = await self._texts.get()
                if item is _END:
                    break
                async with self.client.stream(
                    "POST", "/v1/synthesize", json={**body, "text": item}
                ) as res:
                    if res.status_code != 200:
                        code: VoiceErrorCode = "auth_failed" if res.status_code == 401 else (
                            "invalid_request" if 400 <= res.status_code < 500 else "unavailable")  # fmt: skip
                        raise VoiceProviderError("tts", code, "The local TTS service could not speak this text.",
                                                 provider_code=str(res.status_code))  # fmt: skip
                    async for data in res.aiter_bytes():
                        if self._cancelled:
                            return
                        if data:
                            if self.config.output.encoding == "pcm16" and len(data) % 2:
                                data = data[:-1]
                            self._seq += 1
                            await self._out.put(
                                AudioChunk(seq=self._seq, data=data, format=self.config.output)
                            )
            self._seq += 1
            await self._out.put(
                AudioChunk(seq=self._seq, data=b"", format=self.config.output, is_final=True)
            )
        except VoiceProviderError as exc:
            await self._out.put(exc)
        except httpx.TimeoutException:
            await self._out.put(
                VoiceProviderError(
                    "tts", "timeout", "The local TTS service did not answer in time."
                )
            )
        except httpx.HTTPError:
            await self._out.put(
                VoiceProviderError("tts", "unavailable", "Could not reach the local TTS service.")
            )

    async def audio(self) -> AsyncIterator[AudioChunk]:
        while True:
            item = await self._out.get()
            if self._cancelled:
                return
            if isinstance(item, VoiceProviderError):
                raise item
            if not isinstance(item, AudioChunk):
                return
            yield item
            if item.is_final:
                return

    async def cancel(self) -> None:
        self._cancelled = True
        self._worker.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self._worker
        await self.client.aclose()
        await self._out.put(_END)  # wake a waiting audio() reader

    async def close(self) -> None:
        await self.cancel()
