"""Voice registry: built-in Piper voices (licence-labelled) plus custom voices a
workspace owner trained on their own recordings (Step 3). Ids are alphanumeric so they
fit the platform's voice id rules."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from piper import PiperVoice

ID_RE = re.compile(r"^[a-z0-9]{3,48}$")


@dataclass(frozen=True)
class VoiceInfo:
    id: str
    name: str
    language: str  # hi | en
    gender: str | None
    licence: str
    commercial: bool  # may this voice be used on commercial calls?
    source: str  # builtin | custom
    model_file: str
    description: str = ""
    sample_rate: int = 22050
    tenant_id: str | None = None  # custom voices belong to one workspace

    def public(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("model_file")
        return d


BUILTIN: tuple[VoiceInfo, ...] = (
    VoiceInfo("piperhirohan", "Rohan (Hindi)", "hi", "male",
              "Dataset: IIT Madras IndicTTS licence (research/non-commercial terms; review before commercial use)",
              False, "builtin", "hi_IN-rohan-medium.onnx", "Clear male Hindi voice."),
    VoiceInfo("piperhipratham", "Pratham (Hindi)", "hi", "male",
              "Dataset: CC BY-NC-SA 4.0 (non-commercial)", False, "builtin", "hi_IN-pratham-medium.onnx",
              "Male Hindi voice."),
    VoiceInfo("piperhipriyamvada", "Priyamvada (Hindi)", "hi", "female",
              "Dataset: CC BY-NC-SA 4.0 (non-commercial)", False, "builtin", "hi_IN-priyamvada-medium.onnx",
              "Female Hindi voice."),
    VoiceInfo("piperenlessac", "Lessac (English, US)", "en", "female",
              "Dataset: Blizzard 2013 Lessac licence (non-commercial research terms)", False, "builtin",
              "en_US-lessac-medium.onnx", "Neutral US English voice."),
)  # fmt: skip


class Registry:
    def __init__(self, builtin_dir: Path, custom_dir: Path) -> None:
        self.builtin_dir = builtin_dir
        self.custom_dir = custom_dir
        self._loaded: dict[str, PiperVoice] = {}
        self._lock = threading.Lock()

    def custom(self) -> list[VoiceInfo]:
        out = []
        if not self.custom_dir.is_dir():
            return out
        for meta in sorted(self.custom_dir.glob("*/voice.json")):
            try:
                d = json.loads(meta.read_text())
                if ID_RE.match(d.get("id", "")) and (meta.parent / "model.onnx").exists():
                    out.append(VoiceInfo(d["id"], d["name"][:120], d.get("language", "hi"), d.get("gender"),
                                         d.get("licence", "Owner's own recordings, with recorded consent"),
                                         bool(d.get("commercial", True)), "custom",
                                         str(meta.parent / "model.onnx"), d.get("description", "")[:300],
                                         tenant_id=d.get("tenant_id")))  # fmt: skip
            except (ValueError, KeyError, OSError):
                continue
        return out

    def all(self) -> list[VoiceInfo]:
        builtin = [v for v in BUILTIN if (self.builtin_dir / v.model_file).exists()]
        return builtin + self.custom()

    def get(self, voice_id: str) -> VoiceInfo | None:
        return next((v for v in self.all() if v.id == voice_id), None)

    def forget(self, voice_id: str) -> None:
        with self._lock:
            self._loaded.pop(voice_id, None)

    def load(self, info: VoiceInfo) -> PiperVoice:
        with self._lock:
            voice = self._loaded.get(info.id)
            if voice is None:
                path = Path(info.model_file)
                if not path.is_absolute():
                    path = self.builtin_dir / path
                voice = PiperVoice.load(str(path))
                self._loaded[info.id] = voice
            return voice
