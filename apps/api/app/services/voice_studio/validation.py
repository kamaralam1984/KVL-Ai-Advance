# ruff: noqa: E501  (reviewed messages read better unwrapped)
"""Voice profile validation (Phase 11.5/11.6/11.8), ADR-1101.

blocked = cannot publish; warnings = publish only after acknowledging; info = notes.
Checks run against the registry's declared capabilities, the workspace's provider
settings and the cached provider catalog. Nothing is assumed: when the catalog cannot
be checked, that is reported as a warning, never as a pass.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.services.agents.compile import Report
from app.services.voice_studio import catalog, providers, registry
from app.services.voice_studio.schema import ProfileConfig, parse

LANG_NAMES = {"multi": "Hinglish (multi)", "hi": "Hindi", "en": "English"}


def parse_or_report(raw: dict[str, Any]) -> tuple[ProfileConfig | None, Report]:
    r = Report()
    try:
        return parse(raw), r
    except ValidationError as exc:
        err = exc.errors()[0]
        loc = ".".join(str(x) for x in err["loc"])
        r.add("schema", loc or "configuration", "blocked", f"Invalid configuration: {err['msg']}")
        return None, r


def validate(db: Session, tenant_id: uuid.UUID, raw: dict[str, Any]) -> Report:
    c, r = parse_or_report(raw)
    if c is None:
        return r
    p = registry.provider(c.provider)
    if p is None:  # pragma: no cover - schema restricts providers
        r.add("provider.unknown", "provider", "blocked", "Unknown voice provider.")
        return r
    eff = providers.effective(db, tenant_id, c.provider)
    if not eff.enabled:
        r.add("provider.disabled", "provider", "blocked",
              f"{p.display_name} is disabled for this workspace (Voice Studio settings).")  # fmt: skip
    if not registry.configured(c.provider):
        r.add("provider.key", "provider", "warning",
              f"{p.secret_env} is not set on the server: previews and calls cannot use this voice until it is.")  # fmt: skip

    m = registry.model(c.provider, c.model)
    if m is None:
        r.add("model.unknown", "model", "blocked", f"Model '{c.model}' is not offered.")
        return r
    if c.model not in eff.allowed_models:
        r.add("model.not_allowed", "model", "blocked",
              f"{m.display_name} is not allowed for this workspace.")  # fmt: skip
    if not m.runtime_compatible:
        r.add(
            "model.runtime", "model", "blocked", f"{m.display_name} cannot be used on live calls."
        )
    elif m.latency_class == "high":
        r.add("model.latency", "model", "warning",
              f"{m.display_name} has noticeably higher latency on live calls than Flash v2.5.")  # fmt: skip

    # Voice: must be a premade catalog voice (no cloning, no arbitrary ids).
    if not c.voice_id:
        r.add("voice.missing", "voice", "blocked", "Choose a voice from the catalog.")
    else:
        e = catalog.entry(db, c.voice_id, c.provider, tenant_id)
        st = catalog.state(db, c.provider)
        if e is not None and e.status == "available":
            if c.provider == "kvl_local" and e.data.get("commercial") is not True:
                r.add("voice.licence", "voice", "warning",
                      f"Evaluation-only voice ({e.data.get('licence') or 'licence unknown'}). "
                      "Fine for previews and sandbox tests; live campaigns are blocked. "
                      "Train your own voice for real calls.")  # fmt: skip
            voice_langs = {x["language"] for x in e.data.get("languages", [])}
            if c.language != "multi" and voice_langs and c.language not in voice_langs:
                r.add("voice.language", "voice", "warning",
                      f"The provider has not verified this voice for {LANG_NAMES[c.language]}.")  # fmt: skip
            models = e.data.get("models") or []
            if models and c.model not in models:
                r.add("voice.model", "voice", "info",
                      f"The provider lists this voice's best models as {', '.join(models)}.")  # fmt: skip
        elif e is not None:
            r.add(
                "voice.removed",
                "voice",
                "blocked",
                "This voice was removed from the provider catalog.",
            )
        elif st is not None and st.ok:
            r.add("voice.unknown", "voice", "blocked",
                  "This voice is not in the provider's premade catalog.")  # fmt: skip
        else:
            r.add("voice.unverified", "voice", "warning",
                  "The voice could not be checked against the provider catalog (catalog unavailable).")  # fmt: skip

    # Language (11.6): the call runtime handles multi/hi/en; the model must support it.
    if c.language != "multi" and c.language not in m.languages:
        r.add("language.model", "language", "blocked",
              f"{m.display_name} does not support {LANG_NAMES[c.language]}.")  # fmt: skip

    # Controls (11.5): only declared capabilities, within declared bounds.
    for key, rng in m.settings.items():
        value = getattr(c.settings, key)
        if not rng.min <= value <= rng.max:
            r.add(f"controls.{key}", "controls", "blocked",
                  f"{rng.label} must be between {rng.min:g} and {rng.max:g}.")  # fmt: skip
    if 0.7 <= c.settings.speed < 0.8 or 1.15 < c.settings.speed <= 1.2:
        r.add("controls.speed_extreme", "controls", "warning",
              "Very slow or fast speech can be hard to follow on a phone line.")  # fmt: skip
    if c.settings.style > 0:
        r.add("controls.style_latency", "controls", "info", "Style above 0 adds some latency.")
    if c.gain_db > 3:
        r.add("controls.gain", "controls", "warning", "Volume above +3 dB can clip loud syllables.")
    r.add("controls.pitch", "controls", "info",
          f"No pitch control: {p.display_name} does not offer one for live calls.")  # fmt: skip

    # Format & transport (11.6).
    fmt = registry.OUTPUT_FORMATS[c.output.format]
    transport = registry.TRANSPORTS[c.output.transport]
    if c.output.format not in m.output_formats:
        r.add(
            "output.model",
            "output",
            "blocked",
            f"{m.display_name} cannot produce {c.output.format}.",
        )
    if c.output.format not in transport["formats"]:
        r.add("output.transport", "output", "blocked",
              f"{transport['label']} needs {', '.join(transport['formats'])} audio "
              f"(8 kHz μ-law); {c.output.format} would need transcoding.")  # fmt: skip
    if transport["streaming"] and not (c.output.streaming and m.streaming):
        r.add("output.streaming", "output", "blocked", "Live calls need streaming audio.")
    if fmt.telephony and c.output.streaming:
        r.add("output.ok", "output", "info",
              "Phone audio is 8 kHz: previews in 'Telephone' mode play exactly this format.")  # fmt: skip
    return r


def capability_snapshot(c: ProfileConfig) -> dict[str, Any]:
    p = registry.provider(c.provider)
    m = registry.model(c.provider, c.model)
    return {
        "provider": c.provider,
        "provider_name": p.display_name if p else c.provider,
        "model": m.as_dict() if m else None,
        "output_format": registry.OUTPUT_FORMATS[c.output.format].__dict__,
        "transport": {"key": c.output.transport, **registry.TRANSPORTS[c.output.transport]},
        "source": "registry (ElevenLabs docs, checked 2026-11-30)",
    }
