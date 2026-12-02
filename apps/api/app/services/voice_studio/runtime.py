# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Voice profile → Phase 8 runtime (Phase 11.7), ADR-1101.

`resolve()` turns a profile version into the structured TTS settings the call runtime
uses. Order (spec §9): profile + pinned version (tenant-scoped) → profile usable
(published, not disabled/archived) → provider enabled for the workspace and configured
→ model allowed and runtime-compatible → format/transport compatible → settings within
capability bounds. Any failure raises `VoiceUnavailableError` with an actionable
message. **There is no fallback voice**: a call never silently switches to another
voice; it is refused instead (spec §8 "no assumed fallback").

`binding_checks()` adds the Phase 10 agent-validation checks for a bound profile.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models_voice_studio import VoiceProfile, VoiceProfileVersion
from app.services.agents.compile import Report
from app.services.voice.adapters.base import VoiceSettings
from app.services.voice_studio import providers, registry
from app.services.voice_studio.schema import ProfileConfig, parse


class VoiceUnavailableError(AppError):
    code = "voice_profile_unavailable"


@dataclass(frozen=True)
class ResolvedVoice:
    profile_id: uuid.UUID
    profile_name: str
    version_id: uuid.UUID
    version_number: int
    config: ProfileConfig

    @property
    def settings(self) -> VoiceSettings:
        s = self.config.settings
        return VoiceSettings(stability=s.stability, similarity_boost=s.similarity_boost,
                             style=s.style, speed=s.speed)  # fmt: skip


def _load(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID) -> VoiceProfile | None:
    p: VoiceProfile | None = db.scalar(
        select(VoiceProfile).where(
            VoiceProfile.id == profile_id, VoiceProfile.tenant_id == tenant_id
        )
    )
    return p


def _version(
    db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID, version_id: uuid.UUID
) -> VoiceProfileVersion | None:
    v: VoiceProfileVersion | None = db.scalar(
        select(VoiceProfileVersion).where(
            VoiceProfileVersion.id == version_id,
            VoiceProfileVersion.profile_id == profile_id,
            VoiceProfileVersion.tenant_id == tenant_id,
        )
    )
    return v


def runtime_problems(db: Session, tenant_id: uuid.UUID, c: ProfileConfig) -> list[str]:
    out: list[str] = []
    p = registry.provider(c.provider)
    m = registry.model(c.provider, c.model)
    if p is None or m is None:
        return ["The voice provider or model is no longer offered."]
    eff = providers.effective(db, tenant_id, c.provider)
    if not eff.enabled:
        out.append(f"{p.display_name} is disabled for this workspace.")
    if c.model not in eff.allowed_models:
        out.append(f"{m.display_name} is no longer allowed for this workspace.")
    if not m.runtime_compatible:
        out.append(f"{m.display_name} cannot be used on live calls.")
    transport = registry.TRANSPORTS[c.output.transport]
    if c.output.format not in transport["formats"] or not c.output.streaming:
        out.append(
            "The profile's audio format does not match phone calls (8 kHz μ-law, streaming)."
        )
    for key, rng in m.settings.items():
        if not rng.min <= getattr(c.settings, key) <= rng.max:
            out.append(f"{rng.label} is outside the provider's range.")
    if c.language != "multi" and c.language not in m.languages:
        out.append(f"{m.display_name} does not support the profile language.")
    return out


def resolve(
    db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID, version_id: uuid.UUID | None = None
) -> ResolvedVoice:
    p = _load(db, tenant_id, profile_id)
    if p is None:
        raise VoiceUnavailableError("The voice profile does not exist.")
    if p.status == "disabled":
        raise VoiceUnavailableError(
            f"Voice profile '{p.name}' is disabled. Enable it or bind another voice."
        )
    if p.status == "archived":
        raise VoiceUnavailableError(f"Voice profile '{p.name}' is archived. Bind another voice.")
    vid = version_id or p.published_version_id
    v = _version(db, tenant_id, p.id, vid) if vid else None
    if v is None:
        raise VoiceUnavailableError(f"Voice profile '{p.name}' has no such published version.")
    c = parse(v.configuration)
    problems = runtime_problems(db, tenant_id, c)
    if problems:
        raise VoiceUnavailableError(
            f"Voice profile '{p.name}' v{v.version_number}: " + " ".join(problems)
        )
    return ResolvedVoice(p.id, p.name, v.id, v.version_number, c)


def binding_checks(db: Session, tenant_id: uuid.UUID, profile_id: str | None, version_id: str | None,
                   agent_language: str, r: Report) -> None:  # fmt: skip
    if not profile_id:
        r.add("voice.none", "voice", "info",
              "No voice profile bound: the voice is chosen each time a call is placed.")  # fmt: skip
        return
    try:
        pid = uuid.UUID(profile_id)
        vid = uuid.UUID(version_id) if version_id else None
    except ValueError:
        r.add("voice.invalid", "voice", "blocked", "The voice binding is invalid.")
        return
    p = _load(db, tenant_id, pid)
    if p is None:
        r.add("voice.missing", "voice", "blocked", "The bound voice profile no longer exists.")
        return
    if p.status in ("disabled", "archived"):
        r.add("voice.status", "voice", "blocked", f"Voice profile '{p.name}' is {p.status}.")
        return
    if vid is None:
        r.add("voice.version", "voice", "blocked", f"Pick a published version of '{p.name}'.")
        return
    v = _version(db, tenant_id, pid, vid)
    if v is None:
        r.add("voice.version", "voice", "blocked", f"That version of '{p.name}' does not exist.")
        return
    c = parse(v.configuration)
    for problem in runtime_problems(db, tenant_id, c):
        r.add("voice.runtime", "voice", "blocked", problem)
    if not registry.configured(c.provider):
        r.add(
            "voice.key",
            "voice",
            "warning",
            "ELEVENLABS_API_KEY is not set: calls cannot speak until it is.",
        )
    if c.language != "multi" and agent_language != c.language:
        sev: Literal["warning", "blocked"] = "warning" if agent_language == "multi" else "blocked"
        r.add("voice.language", "voice", sev,
              f"The agent speaks '{agent_language}' but voice '{p.name}' is set to '{c.language}'.")  # fmt: skip
    if p.published_version_id and p.published_version_id != v.id:
        cur = _version(db, tenant_id, pid, p.published_version_id)
        r.add("voice.newer", "voice", "warning",
              f"'{p.name}' v{cur.version_number if cur else '?'} is published; this agent stays on "
              f"v{v.version_number} until you update the binding.")  # fmt: skip
    else:
        r.add(
            "voice.pinned",
            "voice",
            "info",
            f"Calls will use '{p.name}' v{v.version_number} (pinned).",
        )
