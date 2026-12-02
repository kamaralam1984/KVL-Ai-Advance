"""Voice profile configuration (Phase 11.4-11.6), ADR-1101.

One structured document per draft/version. Field bounds here are the widest any
provider allows; the validator then applies the selected model's declared capability
bounds (registry). There is no pitch field and no pronunciation lexicon: the provider
has no pitch control and the runtime does not attach lexicons (see registry).
Unknown keys are rejected.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

VoiceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9]{0,64}$")]
# The Phase 8 runtime (STT + LLM) supports these call languages.
RUNTIME_LANGUAGES = ("multi", "hi", "en")


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VoiceControls(_M):
    speed: Annotated[float, Field(ge=0.5, le=2.0)] = 1.0
    stability: Annotated[float, Field(ge=0, le=1)] = 0.5
    similarity_boost: Annotated[float, Field(ge=0, le=1)] = 0.75
    style: Annotated[float, Field(ge=0, le=1)] = 0.0


class OutputConfig(_M):
    format: Literal["ulaw_8000", "pcm_16000", "mp3_44100_128"] = "ulaw_8000"
    transport: Literal["twilio_media_streams"] = "twilio_media_streams"
    streaming: bool = True


class ProfileConfig(_M):
    schema_version: Literal[1] = 1
    provider: Literal["elevenlabs", "kvl_local"] = "elevenlabs"
    model: Annotated[str, Field(max_length=64)] = "eleven_flash_v2_5"
    voice_id: VoiceId = ""
    voice_name: Annotated[str, Field(max_length=120)] = ""  # display snapshot only
    language: Literal["multi", "hi", "en"] = "multi"
    settings: VoiceControls = VoiceControls()
    gain_db: Annotated[float, Field(ge=-12, le=6)] = 0.0
    output: OutputConfig = OutputConfig()
    preview_text: Annotated[str, Field(max_length=1000)] = ""


def parse(raw: dict[str, object] | None) -> ProfileConfig:
    return ProfileConfig.model_validate(raw or {})
