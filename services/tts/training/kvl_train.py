#!/usr/bin/env python3
"""KVL own-voice trainer: fine-tune a Piper (VITS) voice on a KVL dataset zip.

Runs anywhere piper1-gpl v1.8.0 training is installed (Kaggle / Colab GPU, or a CPU for a
smoke test). Steps:

  1. check   - unzip + validate the dataset (22.05 kHz mono 16-bit WAVs, metadata.csv, consent.json)
  2. base    - download the base checkpoint (default: LJSpeech medium, public-domain data)
  3. train   - `python -m piper.train fit` (resumes from the newest checkpoint if one exists)
  4. export  - ONNX + config + kvl-voice.json → kvl-voice-model.zip, ready to upload in KVL

Usage:
  python kvl_train.py --dataset kvl-voice-dataset.zip --work /kaggle/working/kvl --epochs 2000
  python kvl_train.py --dataset ... --work ... --export-only     # export the newest checkpoint

Only the speaker's own recordings, with their recorded consent, may be used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import wave
import zipfile
from datetime import UTC, datetime
from pathlib import Path

PIPER_VERSION = "1.8.0"
HF = "https://huggingface.co/datasets/rhasspy/piper-checkpoints/resolve/main"
BASES = {
    # Public-domain data (LJ Speech), checkpoint repo MIT: the result may be used commercially
    # (together with the speaker's own consented recordings).
    "ljspeech": {
        "url": f"{HF}/en/en_US/ljspeech/medium/lj-med_1000.ckpt",
        "licence": "Base: Piper LJSpeech medium checkpoint (LJ Speech dataset, public domain; checkpoint repo MIT)",
        "commercial": True,
    },
    # Better Hindi accent from the start, but the IndicTTS dataset licence is research /
    # non-commercial: the resulting voice is marked evaluation-only.
    "rohan": {
        "url": f"{HF}/hi/hi_IN/rohan/medium/epoch%3D2399-step%3D710400.ckpt",
        "licence": "Base: Piper hi_IN rohan medium (IIT Madras IndicTTS dataset licence, non-commercial)",
        "commercial": False,
    },
}
RATE = 22050


def log(msg: str) -> None:
    print(f"[kvl] {msg}", flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check(dataset: Path, work: Path) -> tuple[Path, Path, dict, float]:
    data = work / "dataset"
    if data.exists():
        shutil.rmtree(data)
    with zipfile.ZipFile(dataset) as z:
        for name in z.namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                sys.exit(f"Unsafe path in zip: {name}")
        z.extractall(data)
    meta = data / "metadata.csv"
    consent = json.loads((data / "consent.json").read_text(encoding="utf-8"))
    rows = [r.split("|", 1) for r in meta.read_text(encoding="utf-8").splitlines() if r.strip()]
    seconds = 0.0
    for fname, text in rows:
        wav_path = data / "wavs" / fname
        if not wav_path.exists() or not text.strip():
            sys.exit(f"Missing audio or text for {fname}")
        with wave.open(str(wav_path)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                sys.exit(f"{fname}: expected {RATE} Hz mono 16-bit")
            seconds += w.getnframes() / RATE
    log(f"dataset OK: {len(rows)} clips, {seconds / 60:.1f} min, speaker {consent.get('speaker_name')!r}")
    if len(rows) < 100:
        log("WARNING: fewer than 100 clips; expect a rough voice. 120+ lines recommended.")
    return meta, data / "wavs", consent, seconds


def base_ckpt(work: Path, base: str) -> Path:
    dest = work / f"base-{base}.ckpt"
    if not dest.exists():
        log(f"downloading base checkpoint ({base}) ...")
        tmp = dest.with_suffix(".part")
        urllib.request.urlretrieve(BASES[base]["url"], tmp)  # noqa: S310 - fixed https URL
        tmp.replace(dest)
    return dest


def _trusted_ckpt_env() -> dict[str, str]:
    """PyTorch >= 2.6 loads checkpoints weights-only by default, and Piper/Lightning
    checkpoints contain plain Python objects (e.g. PosixPath). The only checkpoints this
    script ever loads are the fixed base checkpoints above (rhasspy/piper-checkpoints) and
    the ones your own training run writes, so full loading is allowed for them only."""
    import os

    return {**os.environ, "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1"}


# Lightning passes weights_only=True explicitly, so the env var is not enough: run Piper's
# module with the plain-Python types its checkpoints contain allow-listed for torch.load.
_SAFE_RUN = (
    "import pathlib, runpy, sys, torch; "
    "torch.serialization.add_safe_globals([pathlib.PosixPath, pathlib.Path]); "
    "mod = sys.argv.pop(1); sys.argv[0] = mod; "
    "runpy.run_module(mod, run_name='__main__', alter_sys=True)"
)


def ckpt_epoch(path: Path) -> int:
    import torch

    state = torch.load(path, map_location="cpu", weights_only=False)
    return int(state.get("epoch", 0))


def newest_ckpt(work: Path) -> Path | None:
    found = sorted((work / "logs").rglob("*.ckpt"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def train(args: argparse.Namespace, meta: Path, wavs: Path) -> None:
    if args.resume_from:
        # Continue a run from an earlier session (e.g. the previous Kaggle notebook output).
        prev = sorted(Path(args.resume_from).rglob("*.ckpt"), key=lambda p: p.stat().st_mtime)
        if not prev:
            sys.exit(f"No .ckpt found under {args.resume_from}")
        dest = args.work / "logs" / "resumed" / prev[-1].name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy(prev[-1], dest)
    resume = newest_ckpt(args.work)
    target = args.target_epochs or args.epochs
    # Fresh fine-tune: copy the base weights and start a new optimizer/schedule at epoch 0
    # (--model.warmstart_ckpt). The public base checkpoints come from older Piper training
    # code whose saved hyper-parameters v1.8.0 rejects, so they cannot be used with
    # --ckpt_path. A run interrupted by the platform resumes from its own checkpoint.
    start = ["--ckpt_path", str(resume)] if resume else ["--model.warmstart_ckpt", str(base_ckpt(args.work, args.base))]
    log(f"{'resuming from ' + resume.name if resume else 'fine-tuning from base ' + args.base}; training until epoch {target}")
    cmd = [
        sys.executable, "-c", _SAFE_RUN, "piper.train", "fit",
        "--data.voice_name", args.name,
        "--data.csv_path", str(meta),
        "--data.audio_dir", str(wavs),
        "--model.sample_rate", str(RATE),
        "--data.espeak_voice", "hi",
        "--data.cache_dir", str(args.work / "cache"),
        "--data.config_path", str(args.work / "config.json"),
        "--data.batch_size", str(args.batch),
        "--trainer.max_epochs", str(target),
        "--trainer.default_root_dir", str(args.work / "logs"),
        "--trainer.check_val_every_n_epoch", str(args.val_every),
        *start,
    ]  # fmt: skip
    if args.max_hours:
        # Stop cleanly before a platform session limit (e.g. Kaggle's 12 h); resume later.
        h = int(args.max_hours)
        m = int(round((args.max_hours - h) * 60))
        cmd += ["--trainer.max_time", f"00:{h:02d}:{m:02d}:00"]
    if args.cpu:
        cmd += ["--trainer.accelerator", "cpu"]
    log("running: " + " ".join(cmd))
    subprocess.run(cmd, check=True, env=_trusted_ckpt_env())  # noqa: S603 - fixed argv


def export(args: argparse.Namespace, consent: dict, seconds: float, dataset: Path) -> Path:
    ckpt = newest_ckpt(args.work)
    if ckpt is None:
        sys.exit("No trained checkpoint found under work/logs.")
    out = args.work / "export"
    out.mkdir(parents=True, exist_ok=True)
    onnx = out / "model.onnx"
    subprocess.run([sys.executable, "-c", _SAFE_RUN, "piper.train.export_onnx", "--checkpoint", str(ckpt),
                    "--output-file", str(onnx)], check=True, env=_trusted_ckpt_env())  # noqa: S603 - fixed argv  # fmt: skip
    shutil.copy(args.work / "config.json", out / "model.onnx.json")
    epoch = ckpt_epoch(ckpt)
    meta = {
        "kind": "kvl-voice-model",
        "version": 1,
        "name": args.name,
        "language": "hi",
        "engine": f"piper {PIPER_VERSION}",
        "base": args.base,
        "licence": f"Speaker's own recordings with recorded consent. {BASES[args.base]['licence']}",
        "commercial": bool(BASES[args.base]["commercial"]),
        "epoch": epoch,
        "trained_at": datetime.now(UTC).isoformat(timespec="minutes"),
        "audio_minutes": round(seconds / 60, 1),
        "dataset_sha256": sha256(dataset),
        "consent_audio_sha256": consent.get("consent_audio_sha256"),
        "speaker_name": consent.get("speaker_name"),
        "onnx_sha256": sha256(onnx),
    }
    (out / "kvl-voice.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", args.name).strip("-") or "voice"
    zpath = args.work / f"kvl-voice-model-{safe}.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in ("model.onnx", "model.onnx.json", "kvl-voice.json"):
            z.write(out / f, f)
    log(f"exported {zpath} ({zpath.stat().st_size / 1e6:.1f} MB) from epoch {epoch}")
    return zpath


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, required=True, help="kvl-voice-dataset-*.zip from KVL (My voice)")
    ap.add_argument("--work", type=Path, required=True, help="working directory (checkpoints, cache, export)")
    ap.add_argument("--name", default="my-voice")
    ap.add_argument("--base", choices=sorted(BASES), default="ljspeech")
    ap.add_argument("--epochs", type=int, default=2000, help="epochs to train (piper's recipe for small fine-tunes: 2000)")
    ap.add_argument("--target-epochs", type=int, default=0, help="alias of --epochs (absolute final epoch)")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--val-every", type=int, default=50)
    ap.add_argument("--max-hours", type=float, default=0, help="stop training after this many hours (then export)")
    ap.add_argument("--resume-from", type=Path, default=None, help="directory holding a checkpoint from an earlier session")
    ap.add_argument("--cpu", action="store_true", help="force CPU (smoke tests only)")
    ap.add_argument("--export-only", action="store_true")
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    meta, wavs, consent, seconds = check(args.dataset, args.work)
    if not args.export_only:
        train(args, meta, wavs)
    export(args, consent, seconds, args.dataset)


if __name__ == "__main__":
    main()
