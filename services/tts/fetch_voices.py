"""Build step: download the built-in Piper voices into /opt/voices (fails loudly)."""

from pathlib import Path

from piper.download_voices import download_voice

DEST = Path("/opt/voices")
VOICES = ("hi_IN-rohan-medium", "hi_IN-pratham-medium", "hi_IN-priyamvada-medium", "en_US-lessac-medium")
DEST.mkdir(parents=True, exist_ok=True)
for v in VOICES:
    download_voice(v, DEST)
    assert (DEST / f"{v}.onnx").stat().st_size > 1_000_000, v
    assert (DEST / f"{v}.onnx.json").exists(), v
print("voices:", sorted(p.name for p in DEST.glob("*.onnx")))
