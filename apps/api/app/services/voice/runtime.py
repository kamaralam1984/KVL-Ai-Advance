# ruff: noqa: E501
"""Voice engine runtime assembly (Phase 8.7), ADR-801.

- `engine_status()` reports, per component, whether the engine can run and if not, why
  (missing key). It never claims a provider works: `verified` stays false until a live
  check passes (8.8 diagnostics).
- `RuntimeConfig` is what a session stores (no credentials): instructions, voice,
  language and model choice. `build_pipeline` turns a session into a `VoicePipeline`
  with real adapters; tests inject their own adapters instead.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any, Final

from app.core.config import get_settings
from app.services.voice.adapters.base import (
    TELEPHONY_MULAW_8K,
    SttConfig,
    TtsConfig,
    VoiceSettings,
)
from app.services.voice.adapters.claude import EFFORTS, SUPPORTED_MODELS, ClaudeLlm
from app.services.voice.adapters.deepgram import DeepgramStt
from app.services.voice.adapters.elevenlabs import ElevenLabsTts
from app.services.voice.adapters.kvl_local import LocalTts
from app.services.voice.audio.gain import MAX_GAIN_DB, MIN_GAIN_DB
from app.services.voice.context import CallContext
from app.services.voice.metrics import SessionMetrics
from app.services.voice.pipeline import PipelineConfig, Retriever, VoicePipeline
from app.services.voice.policy import SessionPolicy
from app.services.voice.state_machine import SessionStateMachine

LANGUAGES: Final = ("multi", "hi", "en")
MAX_INSTRUCTIONS: Final = 4000
MAX_KB_COLLECTIONS: Final = 10
_VOICE_ID: Final = re.compile(r"^[A-Za-z0-9]{1,64}$")
# Runtime-compatible ElevenLabs models (Phase 11 registry); Flash is the default.
TTS_MODELS: Final = ("eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_multilingual_v2", "piper")
# Which TTS service speaks the call: the ElevenLabs API, or the self-hosted kvl-tts
# service (Piper on CPU, zero per-character cost).
TTS_PROVIDERS: Final = {"elevenlabs": ("eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_multilingual_v2"),
                        "kvl_local": ("piper",)}  # fmt: skip


class EngineUnavailableError(RuntimeError):
    """Safe, user-facing reason (no secrets)."""


@dataclass(frozen=True)
class RuntimeConfig:
    voice_id: str
    language: str = "multi"
    instructions: str = ""
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "low"
    caller_first_name: str | None = None
    # Knowledge collections this call may draw evidence from (Phase 9), validated as
    # visible + active to the user who placed the call.
    kb_collection_ids: tuple[str, ...] = ()
    # Phase 10: spoken when the caller asks for a person; empty = handoff not configured.
    handoff_message: str = ""
    # Phase 11 device knobs: provider voice settings + output gain (real, applied per call).
    voice_stability: float = 0.5
    voice_similarity: float = 0.75
    voice_style: float = 0.0
    voice_speed: float = 1.0
    output_gain_db: float = 0.0
    # Phase 11: TTS model and the voice profile version this call is pinned to.
    tts_model: str = "eleven_flash_v2_5"
    voice_profile_id: str | None = None
    voice_profile_version_id: str | None = None
    tts_provider: str = "elevenlabs"

    def voice_settings(self) -> VoiceSettings:
        return VoiceSettings(
            stability=self.voice_stability,
            similarity_boost=self.voice_similarity,
            style=self.voice_style,
            speed=self.voice_speed,
        )

    def validate(self) -> RuntimeConfig:
        if not _VOICE_ID.match(self.voice_id):
            raise ValueError("Choose a voice from the provider's catalogue (letters/digits id).")
        if self.language not in LANGUAGES:
            raise ValueError(f"Language must be one of {', '.join(LANGUAGES)}.")
        if len(self.instructions) > MAX_INSTRUCTIONS:
            raise ValueError(f"Instructions are limited to {MAX_INSTRUCTIONS} characters.")
        if self.llm_model not in SUPPORTED_MODELS:
            raise ValueError(f"Model must be one of {', '.join(SUPPORTED_MODELS)}.")
        if self.llm_effort not in EFFORTS:
            raise ValueError(f"Effort must be one of {', '.join(EFFORTS)}.")
        if len(self.kb_collection_ids) > MAX_KB_COLLECTIONS:
            raise ValueError(f"At most {MAX_KB_COLLECTIONS} knowledge collections per call.")
        for cid in self.kb_collection_ids:
            uuid.UUID(cid)  # ValueError on anything else
        if len(self.handoff_message) > 300:
            raise ValueError("The handoff message is limited to 300 characters.")
        self.voice_settings().validate()
        if self.tts_model not in TTS_MODELS:
            raise ValueError(f"TTS model must be one of {', '.join(TTS_MODELS)}.")
        if self.tts_model not in TTS_PROVIDERS.get(self.tts_provider, ()):
            raise ValueError("The TTS model does not belong to the chosen voice provider.")
        if not MIN_GAIN_DB <= self.output_gain_db <= MAX_GAIN_DB:
            raise ValueError(
                f"Output volume must be between {MIN_GAIN_DB:+.0f} and {MAX_GAIN_DB:+.0f} dB."
            )
        return self

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kb_collection_ids"] = list(self.kb_collection_ids)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuntimeConfig:
        fields = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        fields["kb_collection_ids"] = tuple(str(x) for x in fields.get("kb_collection_ids") or ())
        return cls(**fields).validate()


def policy_from_snapshot(data: dict[str, Any]) -> SessionPolicy:
    data = dict(data)
    data["allowed_tools"] = frozenset(data.get("allowed_tools") or [])
    return SessionPolicy(**data).validate()


def _keys() -> dict[str, str | None]:
    s = get_settings()
    return {
        "stt": s.deepgram_api_key.get_secret_value() if s.deepgram_api_key else None,
        "llm": s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else None,
        "tts": s.elevenlabs_api_key.get_secret_value() if s.elevenlabs_api_key else None,
    }


def local_tts() -> tuple[str, str] | None:
    """(url, token) of the self-hosted kvl-tts service, when configured."""
    s = get_settings()
    token = s.kvl_tts_token.get_secret_value() if s.kvl_tts_token else ""
    return (s.kvl_tts_url, token) if s.kvl_tts_url and token else None


_COMPONENTS: Final = {
    "stt": ("deepgram", "nova-3", "DEEPGRAM_API_KEY"),
    "llm": ("anthropic", "claude-opus-5-5", "ANTHROPIC_API_KEY"),
    "tts": ("elevenlabs", "eleven_flash_v2_5", "ELEVENLABS_API_KEY"),
}
_LOCAL_TTS: Final = ("kvl_local", "piper", "KVL_TTS_URL / KVL_TTS_TOKEN")


def engine_status(tts_provider: str = "elevenlabs") -> dict[str, Any]:
    """Readiness for calls whose voice comes from `tts_provider`."""
    keys = _keys()
    components = {}
    for name, (provider, model, env) in _COMPONENTS.items():
        if name == "tts" and tts_provider == "kvl_local":
            provider, model, env = _LOCAL_TTS
            configured = local_tts() is not None
        else:
            configured = bool(keys[name])
        components[name] = {
            "provider": provider,
            "model": model,
            "configured": configured,
            "verified": configured and verified(name),  # only from a recent live check
            "reason": None if configured else f"{env} is not set on the server.",
        }
    ready = all(c["configured"] for c in components.values())
    return {
        "ready": ready,
        "components": components,
        "reason": None if ready else "Add the missing provider keys to enable AI calls.",
    }


def require_ready(tts_provider: str = "elevenlabs") -> None:
    status = engine_status(tts_provider)
    if not status["ready"]:
        missing = [c["reason"] for c in status["components"].values() if c["reason"]]
        raise EngineUnavailableError(" ".join(missing))


def _tts_adapter(runtime: RuntimeConfig) -> Any:
    if runtime.tts_provider == "kvl_local":
        url, token = local_tts() or ("", "")
        return LocalTts(url, token)
    return ElevenLabsTts(_keys()["tts"] or "", model=runtime.tts_model)


def build_pipeline(
    *,
    runtime: RuntimeConfig,
    policy: SessionPolicy,
    sm: SessionStateMachine,
    metrics: SessionMetrics,
    retrieve: Retriever | None = None,
    on_opt_out: Callable[[], Awaitable[None]] | None = None,
    on_handoff: Callable[[], Awaitable[None]] | None = None,
) -> VoicePipeline:
    require_ready(runtime.tts_provider)
    keys = _keys()
    return VoicePipeline(
        stt=DeepgramStt(keys["stt"] or ""),
        llm=ClaudeLlm(keys["llm"], model=runtime.llm_model, effort=runtime.llm_effort),
        tts=_tts_adapter(runtime),
        config=PipelineConfig(
            stt=SttConfig(language=runtime.language, audio=TELEPHONY_MULAW_8K),
            tts=TtsConfig(
                voice_id=runtime.voice_id,
                language=runtime.language,
                output=TELEPHONY_MULAW_8K,
                voice=runtime.voice_settings(),
            ),
            policy=policy,
            tenant_instructions=runtime.instructions,
            call_context=CallContext(
                caller_first_name=runtime.caller_first_name,
                language_hint=None if runtime.language == "multi" else runtime.language,
            ),
            default_line_language="hi" if runtime.language == "hi" else "en",
            handoff_message=runtime.handoff_message,
            output_gain_db=runtime.output_gain_db,
        ),
        sm=sm,
        metrics=metrics,
        retrieve=retrieve,
        on_opt_out=on_opt_out,
        on_handoff=on_handoff,
    )


# ------------------------------------------------------------------ live checks

CHECK_VALID_FOR: Final = 24 * 60 * 60
# Process-local: a check proves the key worked from this server recently. Restarting
# the API clears it (verified is never assumed).
_LAST_CHECK: dict[str, dict[str, Any]] = {}


async def check_providers(
    voice_id: str, *, clock: Callable[[], float] | None = None
) -> dict[str, Any]:
    """Free live checks: Deepgram stream open/close, Claude model lookup (no tokens),
    ElevenLabs stream open for the voice, closed before any text (no characters)."""
    import time as _time

    import anthropic

    from app.services.voice.adapters.base import VoiceProviderError

    require_ready()
    if not _VOICE_ID.match(voice_id):
        raise ValueError("Choose a voice from the provider's catalogue (letters/digits id).")
    now = (clock or _time.time)()
    keys = _keys()

    async def stt() -> None:
        await DeepgramStt(keys["stt"] or "").check()

    async def llm() -> None:
        client = anthropic.AsyncAnthropic(api_key=keys["llm"], max_retries=0, timeout=10.0)
        try:
            await client.models.retrieve(_COMPONENTS["llm"][1])
        except anthropic.APIError as exc:
            from app.services.voice.adapters.claude import _error

            raise _error(exc) from None
        finally:
            await client.close()

    async def tts() -> None:
        stream = await ElevenLabsTts(keys["tts"] or "").open(
            TtsConfig(voice_id=voice_id, language="multi", output=TELEPHONY_MULAW_8K)
        )
        await stream.close()

    results: dict[str, Any] = {}
    for name, fn in (("stt", stt), ("llm", llm), ("tts", tts)):
        try:
            await fn()
            results[name] = {"ok": True, "code": None, "message": None, "checked_at": now}
        except VoiceProviderError as exc:
            results[name] = {
                "ok": False,
                "code": exc.code,
                "message": exc.message,
                "checked_at": now,
            }
        _LAST_CHECK[name] = results[name]
    return results


def verified(component: str, *, now: float | None = None) -> bool:
    import time as _time

    last = _LAST_CHECK.get(component)
    current = now if now is not None else _time.time()
    return bool(last and last["ok"] and current - last["checked_at"] < CHECK_VALID_FOR)
