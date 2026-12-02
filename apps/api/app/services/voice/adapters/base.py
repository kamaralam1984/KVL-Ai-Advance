"""Provider-neutral STT / LLM / TTS contracts (Phase 8 spec §7, §10, §11, §15).

The runtime only ever talks to these protocols. Vendor code (Deepgram, Claude,
ElevenLabs, ...) lives in sibling modules and must:
- declare capabilities honestly (`verified=False` until a live check passes),
- normalise every failure to `VoiceProviderError`,
- support cancellation (or declare `cancellation=False`),
- never log or return credentials or raw audio.

All calls are async: the real-time path is one event loop per session with bounded
queues, no database or queue hops (spec §4.3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Protocol

Component = Literal["stt", "llm", "tts", "transport"]
VoiceErrorCode = Literal[
    "auth_failed",
    "rate_limited",
    "timeout",
    "unavailable",
    "invalid_request",
    "unsupported",
    "protocol_error",
    "cancelled",
    "refused",  # the model/provider declined the content (e.g. LLM refusal)
]
# Failures worth one bounded retry; everything else goes straight to recovery policy.
RETRYABLE: Final[frozenset[str]] = frozenset({"rate_limited", "timeout", "unavailable"})


class VoiceProviderError(Exception):
    def __init__(
        self,
        component: Component,
        code: VoiceErrorCode,
        message: str,
        *,
        provider_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.component = component
        self.code = code
        self.message = message  # safe to show/log: no secrets, no transcript text
        self.provider_code = provider_code

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE


# ------------------------------------------------------------------ audio


AudioEncoding = Literal["mulaw", "pcm16"]


@dataclass(frozen=True)
class AudioFormat:
    encoding: AudioEncoding
    sample_rate: int
    channels: int = 1

    @property
    def bytes_per_second(self) -> int:
        width = 1 if self.encoding == "mulaw" else 2
        return self.sample_rate * width * self.channels


# Twilio Media Streams: 8 kHz, mono, G.711 µ-law (ADR-801).
TELEPHONY_MULAW_8K: Final = AudioFormat("mulaw", 8000, 1)


@dataclass(frozen=True)
class AudioChunk:
    seq: int  # strictly increasing within one stream
    data: bytes
    format: AudioFormat
    is_final: bool = False  # last chunk of an utterance / synthesis


# ------------------------------------------------------------------ capabilities


@dataclass(frozen=True)
class AdapterInfo:
    """Registry entry (spec §15). `languages` lists what the vendor documents;
    `tested_languages` only what our own tests verified. The UI shows the second."""

    adapter_key: str  # e.g. "deepgram", "anthropic", "elevenlabs"
    component: Component
    model_key: str
    streaming: bool
    cancellation: bool
    audio_formats: tuple[AudioFormat, ...] = ()
    languages: tuple[str, ...] = ()
    tested_languages: tuple[str, ...] = ()
    timeout_s: float = 10.0
    extra: dict[str, Any] = field(default_factory=dict)
    verified: bool = False  # set only by a successful live check


# ------------------------------------------------------------------ STT


SttEventKind = Literal["speech_started", "partial", "final", "speech_ended", "error"]


@dataclass(frozen=True)
class SttConfig:
    language: str  # BCP-47, or "multi" for code-switching (e.g. Hindi + English)
    audio: AudioFormat
    interim_results: bool = True
    endpointing_ms: int | None = None  # provider endpointing, when supported
    timeout_s: float = 10.0


@dataclass(frozen=True)
class SttEvent:
    kind: SttEventKind
    seq: int
    at_monotonic: float
    text: str = ""
    confidence: float | None = None  # only when the provider reports it
    language: str | None = None  # only when the provider detects it
    error: VoiceProviderError | None = None


class SttSession(Protocol):
    async def send_audio(self, chunk: AudioChunk) -> None: ...
    def events(self) -> AsyncIterator[SttEvent]: ...
    async def flush(self) -> None: ...
    async def close(self) -> None: ...


class SttAdapter(Protocol):
    def info(self) -> AdapterInfo: ...
    async def open(self, config: SttConfig) -> SttSession: ...


# ------------------------------------------------------------------ LLM


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class LlmMessage:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class LlmRequest:
    system: str  # tenant-approved instructions + policy; never user text
    messages: tuple[LlmMessage, ...]
    max_output_tokens: int
    tools: tuple[ToolSpec, ...] = ()
    timeout_s: float = 10.0


LlmDeltaKind = Literal["text", "tool_call", "done", "error"]


@dataclass(frozen=True)
class LlmDelta:
    kind: LlmDeltaKind
    at_monotonic: float
    text: str = ""
    tool_name: str | None = None
    tool_input: dict[str, Any] | None = None
    stop_reason: str | None = None
    usage: dict[str, int] | None = None
    error: VoiceProviderError | None = None


class LlmStream(Protocol):
    def deltas(self) -> AsyncIterator[LlmDelta]: ...
    async def cancel(self) -> None: ...


class LlmAdapter(Protocol):
    def info(self) -> AdapterInfo: ...
    async def start(self, request: LlmRequest) -> LlmStream: ...


# ------------------------------------------------------------------ TTS


@dataclass(frozen=True)
class VoiceSettings:
    """Provider voice controls (ElevenLabs `voice_settings`), set from the device knobs.

    There is deliberately no pitch: the provider has no pitch control, and the UI must
    not offer one for live calls.
    """

    stability: float = 0.5  # 0..1: lower = more expressive, higher = more consistent
    similarity_boost: float = 0.75  # 0..1: closeness to the original voice
    style: float = 0.0  # 0..1: style exaggeration (adds latency when > 0)
    speed: float = 1.0  # 0.7..1.2 speaking rate

    def validate(self) -> VoiceSettings:
        for name in ("stability", "similarity_boost", "style"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"Voice {name.replace('_', ' ')} must be between 0 and 1.")
        if not 0.7 <= self.speed <= 1.2:
            raise ValueError("Voice speed must be between 0.7 and 1.2.")
        return self

    def payload(self) -> dict[str, float]:
        return {
            "stability": self.stability,
            "similarity_boost": self.similarity_boost,
            "style": self.style,
            "speed": self.speed,
        }


@dataclass(frozen=True)
class TtsConfig:
    voice_id: str  # a voice from the provider's catalogue: no cloning (spec §11, §20)
    language: str
    output: AudioFormat
    timeout_s: float = 10.0
    voice: VoiceSettings = VoiceSettings()


class TtsStream(Protocol):
    async def send_text(self, text: str, *, flush: bool = False) -> None: ...
    async def end_input(self) -> None: ...  # reply text complete; audio then finishes
    def audio(self) -> AsyncIterator[AudioChunk]: ...
    async def cancel(self) -> None: ...
    async def close(self) -> None: ...


class TtsAdapter(Protocol):
    def info(self) -> AdapterInfo: ...
    async def open(self, config: TtsConfig) -> TtsStream: ...
