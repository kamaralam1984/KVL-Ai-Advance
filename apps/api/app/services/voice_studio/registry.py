# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Voice Studio provider registry (Phase 11.1), ADR-1101.

Reviewed, code-owned capability declarations for every TTS provider/model the studio
offers. The UI is driven entirely by these entries: a control appears only when the
capability is declared here, and the server validates every value against the same
bounds. Nothing here is "verified" by assertion: `verified` comes from the Phase 8
live check (`app.services.voice.runtime.verified`).

Source: ElevenLabs documentation (models, voice settings, output formats), checked
2026-11-30. Undocumented or unsupported features are declared absent:
- **Pitch: not supported** by ElevenLabs. No pitch control is ever offered for calls.
- **Pronunciation dictionaries:** the provider has them, but the Phase 8 runtime does
  not attach them to streaming sessions, so the capability is declared absent here
  until the runtime supports it (spec §7: "only if provider/runtime supports it").
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Final, Literal, TypedDict

from app.core.config import get_settings
from app.services.voice.adapters.elevenlabs import DOCUMENTED_LANGUAGES

ProviderKey = Literal["elevenlabs", "kvl_local"]
PROVIDERS: Final = ("elevenlabs", "kvl_local")


@dataclass(frozen=True)
class Range:
    min: float
    max: float
    default: float
    step: float
    unit: str = ""
    label: str = ""
    help: str = ""


@dataclass(frozen=True)
class OutputFormat:
    key: str  # provider output_format value
    encoding: Literal["mulaw", "pcm16", "mp3"]
    sample_rate: int
    channels: int
    telephony: bool  # usable on the Phase 8 Twilio Media Streams transport as-is
    preview: bool  # browsers can play it (after server-side wrapping for μ-law)


# Twilio Media Streams: 8 kHz mono G.711 μ-law, both directions (ADR-801).
class Transport(TypedDict):
    label: str
    formats: tuple[str, ...]
    streaming: bool


TRANSPORTS: Final[dict[str, Transport]] = {
    "twilio_media_streams": {
        "label": "Twilio Media Streams (phone)",
        "formats": ("ulaw_8000",),
        "streaming": True,
    }
}

OUTPUT_FORMATS: Final = {
    "ulaw_8000": OutputFormat("ulaw_8000", "mulaw", 8000, 1, telephony=True, preview=True),
    "pcm_16000": OutputFormat("pcm_16000", "pcm16", 16000, 1, telephony=False, preview=True),
    "mp3_44100_128": OutputFormat("mp3_44100_128", "mp3", 44100, 1, telephony=False, preview=True),
}

# ElevenLabs voice_settings (identical bounds for the models below).
_SETTINGS: Final = {
    "speed": Range(0.7, 1.2, 1.0, 0.01, "x", "Speed", "Speaking rate. 1.0 is the voice's natural pace."),
    "stability": Range(0.0, 1.0, 0.5, 0.01, "", "Stability", "Lower is more expressive, higher is more even."),
    "similarity_boost": Range(0.0, 1.0, 0.75, 0.01, "", "Similarity", "How closely delivery sticks to the original voice."),
    "style": Range(0.0, 1.0, 0.0, 0.01, "", "Style", "Style exaggeration. Values above 0 add latency."),
}  # fmt: skip
GAIN: Final = Range(-12.0, 6.0, 0.0, 0.5, "dB", "Volume", "Applied by our server to call audio.")
# Self-hosted Piper (services/tts): real Piper synthesis parameters, honestly labelled.
# `stability` is Piper's steadiness (noise scale); there is no similarity/style.
_LOCAL_SETTINGS: Final = {
    "speed": Range(0.7, 1.3, 1.0, 0.01, "x", "Speed", "Speaking rate (Piper length scale)."),
    "stability": Range(0.0, 1.0, 0.5, 0.01, "", "Steadiness", "Higher = more even delivery; lower = more natural variation (Piper noise scale)."),
}  # fmt: skip
# Multilingual v2 lacks the three languages Flash/Turbo v2.5 added.
_V2_LANGUAGES: Final = tuple(x for x in DOCUMENTED_LANGUAGES if x not in ("hu", "no", "vi"))


@dataclass(frozen=True)
class ModelCaps:
    model_key: str
    display_name: str
    languages: tuple[str, ...]
    streaming: bool
    runtime_compatible: bool  # the Phase 8 runtime can use it for live calls
    latency_class: Literal["lowest", "low", "high"]
    settings: dict[str, Range]
    output_formats: tuple[str, ...]
    pitch: bool = False
    pronunciation: bool = False
    notes: tuple[str, ...] = ()
    runtime_default: bool = False

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["settings"] = {k: asdict(v) for k, v in self.settings.items()}
        d["gain"] = asdict(GAIN)
        return d


@dataclass(frozen=True)
class ProviderCaps:
    key: ProviderKey
    display_name: str
    secret_env: str  # the server setting that holds the key (the value never leaves it)
    models: tuple[ModelCaps, ...] = field(default_factory=tuple)
    catalog: bool = True
    preview: bool = True
    self_hosted: bool = False
    cost: str = ""


REGISTRY: Final[dict[str, ProviderCaps]] = {
    "elevenlabs": ProviderCaps(
        key="elevenlabs",
        display_name="ElevenLabs",
        secret_env="ELEVENLABS_API_KEY",  # noqa: S106 - a setting name, not a secret
        models=(
            ModelCaps(
                "eleven_flash_v2_5",
                "Flash v2.5",
                DOCUMENTED_LANGUAGES,
                streaming=True,
                runtime_compatible=True,
                latency_class="lowest",
                settings=_SETTINGS,
                output_formats=("ulaw_8000", "pcm_16000", "mp3_44100_128"),
                notes=("Phase 8 default for live calls (lowest latency).",),
                runtime_default=True,
            ),
            ModelCaps(
                "eleven_turbo_v2_5",
                "Turbo v2.5",
                DOCUMENTED_LANGUAGES,
                streaming=True,
                runtime_compatible=True,
                latency_class="low",
                settings=_SETTINGS,
                output_formats=("ulaw_8000", "pcm_16000", "mp3_44100_128"),
                notes=("Higher quality than Flash with more latency.",),
            ),
            ModelCaps(
                "eleven_multilingual_v2",
                "Multilingual v2",
                _V2_LANGUAGES,
                streaming=True,
                runtime_compatible=True,
                latency_class="high",
                settings=_SETTINGS,
                output_formats=("ulaw_8000", "pcm_16000", "mp3_44100_128"),
                notes=("Most expressive; latency is noticeably higher on live calls.",),
            ),
        ),
    ),
    "kvl_local": ProviderCaps(
        key="kvl_local",
        display_name="KVL Local (self-hosted)",
        secret_env="KVL_TTS_TOKEN",  # noqa: S106 - a setting name, not a secret
        models=(
            ModelCaps(
                "piper",
                "Piper (CPU, self-hosted)",
                ("hi", "en"),
                streaming=True,
                runtime_compatible=True,
                latency_class="low",
                settings=_LOCAL_SETTINGS,
                output_formats=("ulaw_8000", "pcm_16000"),
                notes=(
                    "Runs on this server's CPU: no per-character cost.",
                    "Built-in voices are for evaluation only (non-commercial dataset licences); use your own trained voice for real calls.",
                ),
                runtime_default=True,
            ),
        ),
        self_hosted=True,
        cost="Free (self-hosted, CPU)",
    ),
}


def provider(key: str) -> ProviderCaps | None:
    return REGISTRY.get(key)


def model(provider_key: str, model_key: str) -> ModelCaps | None:
    p = REGISTRY.get(provider_key)
    return next((m for m in p.models if m.model_key == model_key), None) if p else None


def platform_allowed_models() -> set[str]:
    """VOICE_PROVIDER_ALLOWED_MODELS (comma list); empty = every registered model."""
    raw = get_settings().voice_provider_allowed_models
    allowed = {m.strip() for m in raw.split(",") if m.strip()}
    every = {m.model_key for p in REGISTRY.values() for m in p.models}
    return every & allowed if allowed else every


def configured(provider_key: str) -> bool:
    s = get_settings()
    if provider_key == "elevenlabs":
        return bool(s.elevenlabs_api_key and s.elevenlabs_api_key.get_secret_value())
    if provider_key == "kvl_local":
        return bool(s.kvl_tts_url and s.kvl_tts_token and s.kvl_tts_token.get_secret_value())
    return False


def api_key(provider_key: str) -> str | None:
    s = get_settings()
    if provider_key == "elevenlabs" and s.elevenlabs_api_key:
        return s.elevenlabs_api_key.get_secret_value() or None
    if provider_key == "kvl_local" and s.kvl_tts_token:
        return s.kvl_tts_token.get_secret_value() or None
    return None


def verified(provider_key: str) -> bool:
    from app.services.voice.runtime import verified as live_verified

    if provider_key == "kvl_local":
        # Verified = the last catalog refresh from the running service succeeded.
        from app.db.session import _session_factory
        from app.services.voice_studio.catalog import state

        if not configured(provider_key):
            return False
        db = _session_factory()()
        try:
            st = state(db, provider_key)
            return bool(st and st.ok)
        finally:
            db.close()
    return provider_key == "elevenlabs" and configured(provider_key) and live_verified("tts")
