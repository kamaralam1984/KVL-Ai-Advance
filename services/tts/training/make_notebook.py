"""Build kvl_piper_train.ipynb (Kaggle / Colab) with kvl_train.py embedded, so the
notebook and the script can never drift. Run: python make_notebook.py [out_dir]"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip().splitlines(keepends=True)}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip().splitlines(keepends=True)}  # fmt: skip


def build() -> dict:
    script = (HERE / "kvl_train.py").read_text(encoding="utf-8")
    cells = [
        md("""
# KVL AI CALL — train your own voice (free GPU)

This notebook fine-tunes a **Piper** voice on the dataset you recorded in KVL
(*Voice Studio → My voice → Download training dataset*). Only **your own** recordings,
made with your recorded consent, may be used.

**Before you run (Kaggle):**
1. *Settings → Accelerator → GPU* (T4 or P100). *Settings → Internet → On*.
2. *Add data → Upload* your `kvl-voice-dataset-*.zip` (it lands under `/kaggle/input/`).
3. *Save Version → Save & Run All (Commit)*: runs in the background for up to 12 hours.

**Colab:** *Runtime → Change runtime type → T4 GPU*, then upload the zip to `/content`.

When it finishes, download `kvl-voice-model-*.zip` from the output and upload it in
KVL (*My voice → 3 · Install trained voice*).
"""),
        code("""
!nvidia-smi || echo "No GPU: enable a GPU accelerator first (training on CPU takes days)."
"""),
        md("## 1 · Install Piper training (v1.8.0, the version KVL runs)"),
        code("""
import os, sys
ROOT = "/kaggle/working" if os.path.isdir("/kaggle/working") else "/content"
%cd {ROOT}
!test -d piper1-gpl || git clone -q --depth 1 --branch v1.8.0 https://github.com/OHF-voice/piper1-gpl.git
%cd {ROOT}/piper1-gpl
!pip -q install scikit-build cmake ninja
!pip -q install -e '.[train]'
!./build_monotonic_align.sh && python setup.py -q build_ext --inplace
%cd {ROOT}
"""),
        md("## 2 · The KVL trainer (same as `services/tts/training/kvl_train.py`)"),
        code("%%writefile kvl_train.py\n" + script),
        md("""
## 3 · Train

* `--epochs 2000` is Piper's recipe for small fine-tunes. `--max-hours 11` stops cleanly
  before Kaggle's 12 h limit and still exports a usable voice.
* To continue in a new session: add the previous version's output as an input and pass
  `--resume-from /kaggle/input/<previous-output>`.
* `--base ljspeech` (default) = public-domain base: your voice can be used for real
  calls. `--base rohan` = better Hindi start but a non-commercial base (evaluation only).
"""),
        code("""
import glob
zips = sorted(glob.glob("/kaggle/input/**/kvl-voice-dataset-*.zip", recursive=True) + glob.glob(f"{ROOT}/kvl-voice-dataset-*.zip"))
assert zips, "Upload your kvl-voice-dataset-*.zip first (see the top of this notebook)."
DATASET = zips[-1]
print("dataset:", DATASET)
!python kvl_train.py --dataset "{DATASET}" --work {ROOT}/kvl --name my-voice --base ljspeech --epochs 2000 --batch 16 --max-hours 11
"""),
        md("## 4 · Your voice model"),
        code("""
import glob, shutil
out = sorted(glob.glob(f"{ROOT}/kvl/kvl-voice-model-*.zip"))[-1]
shutil.copy(out, ROOT)
print("Download this file and upload it in KVL → My voice:", out)
try:
    from IPython.display import FileLink, display
    display(FileLink(os.path.relpath(out)))
except Exception:
    pass
"""),
    ]
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                         "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    out.mkdir(parents=True, exist_ok=True)
    (out / "kvl_piper_train.ipynb").write_text(json.dumps(build(), ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "kvl_train.py").write_text((HERE / "kvl_train.py").read_text(encoding="utf-8"), encoding="utf-8")
    print("wrote", out / "kvl_piper_train.ipynb", "and kvl_train.py")
