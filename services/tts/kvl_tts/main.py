"""kvl-tts: self-hosted Piper TTS over HTTP (internal network only).

Endpoints (all but /health need `Authorization: Bearer $KVL_TTS_TOKEN`):
- GET  /health                → liveness + voice count
- GET  /v1/voices             → voices with language, licence and `commercial` flag
- POST /v1/synthesize         → audio. Formats:
    ulaw_8000  raw G.711 μ-law 8 kHz, streamed sentence by sentence (phone calls)
    pcm_16000  raw 16-bit PCM 16 kHz, streamed
    wav_8000   one WAV file, 8 kHz (what a caller hears)
    wav_full   one WAV file at the voice's native rate (studio preview)

Controls map onto real Piper synthesis parameters:
- speed 0.7–1.3     → length_scale = 1 / speed
- steadiness 0–1    → noise_scale 0.9 → 0.3 (higher = more even delivery)
- rhythm 0–1        → noise_w_scale 0.3 → 1.0 (higher = more varied timing)

CPU work runs in a thread pool behind a semaphore (KVL_TTS_MAX_CONCURRENCY) so one
long request cannot starve the others. No text or audio is stored or logged.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import json
import shutil
import tempfile

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from piper import PiperVoice
from fastapi.responses import Response, StreamingResponse
from piper import SynthesisConfig
from pydantic import BaseModel, ConfigDict, Field

from kvl_tts import audio
from kvl_tts.voices import Registry, VoiceInfo

log = logging.getLogger("kvl.tts")
TOKEN = os.environ.get("KVL_TTS_TOKEN", "")
MAX_TEXT = int(os.environ.get("KVL_TTS_MAX_TEXT", "2000"))
REG = Registry(
    Path(os.environ.get("KVL_TTS_BUILTIN_DIR", "/opt/voices")),
    Path(os.environ.get("KVL_TTS_CUSTOM_DIR", "/data/voices")),
)
SEM = asyncio.Semaphore(int(os.environ.get("KVL_TTS_MAX_CONCURRENCY", "2")))

PRELOAD = [v for v in os.environ.get("KVL_TTS_PRELOAD", "piperhirohan").split(",") if v.strip()]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Load the most-used voices before the first call so it does not pay the ~1 s cold start.
    for vid in PRELOAD:
        info = REG.get(vid.strip())
        if info is not None:
            await asyncio.to_thread(REG.load, info)
            log.info("preloaded voice=%s", info.id)
    yield


app = FastAPI(title="kvl-tts", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


def auth(authorization: Annotated[str | None, Header()] = None) -> None:
    if not TOKEN:
        raise HTTPException(503, "KVL_TTS_TOKEN is not set on the TTS service.")
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode(), TOKEN.encode()):
        raise HTTPException(401, "Invalid token.")


class SynthIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    voice_id: Annotated[str, Field(pattern=r"^[a-z0-9]{3,48}$")]
    text: Annotated[str, Field(min_length=1)]
    format: Literal["ulaw_8000", "pcm_16000", "wav_8000", "wav_full"] = "ulaw_8000"
    speed: Annotated[float, Field(ge=0.7, le=1.3)] = 1.0
    steadiness: Annotated[float, Field(ge=0.0, le=1.0)] = 0.5
    rhythm: Annotated[float, Field(ge=0.0, le=1.0)] = 0.7
    gain_db: Annotated[float, Field(ge=-12, le=6)] = 0.0


def syn_config(b: SynthIn) -> SynthesisConfig:
    return SynthesisConfig(
        length_scale=round(1.0 / b.speed, 3),
        noise_scale=round(0.9 - 0.6 * b.steadiness, 3),
        noise_w_scale=round(0.3 + 0.7 * b.rhythm, 3),
    )


@app.get("/health")
def health() -> dict[str, object]:
    return {"ok": True, "voices": len(REG.all()), "engine": "piper"}


@app.get("/v1/voices", dependencies=[Depends(auth)])
def voices() -> dict[str, object]:
    return {"voices": [v.public() for v in REG.all()]}


def _voice(voice_id: str) -> VoiceInfo:
    info = REG.get(voice_id)
    if info is None:
        raise HTTPException(404, "Unknown voice.")
    return info


def _encode(pcm: np.ndarray, rate: int, fmt: str, gain_db: float) -> tuple[bytes, int]:
    pcm = audio.gain(pcm, gain_db)
    if fmt in ("ulaw_8000", "wav_8000"):
        pcm = audio.resample(pcm, rate, 8000)
        return (audio.lin2ulaw(pcm) if fmt == "ulaw_8000" else pcm.tobytes()), 8000
    if fmt == "pcm_16000":
        return audio.resample(pcm, rate, 16000).tobytes(), 16000
    return pcm.tobytes(), rate


@app.post("/v1/synthesize", dependencies=[Depends(auth)])
async def synthesize(body: SynthIn) -> Response:
    text = body.text.strip()
    if len(text) > MAX_TEXT:
        raise HTTPException(413, f"Text is limited to {MAX_TEXT} characters.")
    info = _voice(body.voice_id)
    voice = await asyncio.to_thread(REG.load, info)
    cfg = syn_config(body)
    started = time.monotonic()

    if body.format in ("wav_8000", "wav_full"):
        async with SEM:
            chunks = await asyncio.to_thread(lambda: list(voice.synthesize(text, syn_config=cfg)))
        if not chunks:
            raise HTTPException(422, "Nothing to say.")
        rate = chunks[0].sample_rate
        pcm = np.concatenate([c.audio_int16_array for c in chunks])
        data, out_rate = _encode(pcm, rate, body.format, body.gain_db)
        log.info("synth voice=%s fmt=%s chars=%d ms=%d", info.id, body.format, len(text),
                 int((time.monotonic() - started) * 1000))  # fmt: skip
        return Response(audio.wav_bytes(np.frombuffer(data, dtype=np.int16), out_rate),
                        media_type="audio/wav", headers={"X-Voice-Licence-Commercial": str(info.commercial).lower()})  # fmt: skip

    async def stream() -> AsyncIterator[bytes]:
        # One chunk per sentence, in order; the first sentence reaches the caller as soon
        # as it is ready instead of after the whole reply.
        async with SEM:
            it = iter(voice.synthesize(text, syn_config=cfg))
            sentinel = object()
            while True:
                chunk = await asyncio.to_thread(next, it, sentinel)
                if chunk is sentinel:
                    break
                data, _ = _encode(chunk.audio_int16_array, chunk.sample_rate, body.format, body.gain_db)  # type: ignore[attr-defined]
                yield data

    media = "audio/basic" if body.format == "ulaw_8000" else "audio/L16;rate=16000"
    return StreamingResponse(stream(), media_type=media)


# ------------------------------------------------------------------ custom voices (own-voice studio)

MAX_MODEL_BYTES = int(os.environ.get("KVL_TTS_MAX_MODEL_BYTES", str(200 * 1024 * 1024)))
CUSTOM_ID = r"^kvl[a-z0-9]{8,40}$"


@app.put("/v1/voices/{voice_id}", dependencies=[Depends(auth)])
async def install_voice(
    voice_id: str,
    model: UploadFile = File(...),
    config: UploadFile = File(...),
    meta: str = Form(...),
) -> dict[str, object]:
    """Install a trained Piper voice (called only by the KVL API after its own checks).
    The model is loaded and made to speak a test line before it replaces anything."""
    import re

    if not re.match(CUSTOM_ID, voice_id):
        raise HTTPException(422, "Invalid custom voice id.")
    try:
        info = json.loads(meta)
        cfg = json.loads(await config.read(2 * 1024 * 1024))
    except ValueError:
        raise HTTPException(422, "Invalid metadata or config JSON.") from None
    if (cfg.get("audio") or {}).get("sample_rate") != 22050:
        raise HTTPException(422, "The voice config must be a 22050 Hz Piper voice.")
    tmp = Path(tempfile.mkdtemp(prefix="voice-", dir=REG.custom_dir if REG.custom_dir.is_dir() else None))
    try:
        size = 0
        with (tmp / "model.onnx").open("wb") as f:
            while chunk := await model.read(1 << 20):
                size += len(chunk)
                if size > MAX_MODEL_BYTES:
                    raise HTTPException(413, "The model is too large.")
                f.write(chunk)
        (tmp / "model.onnx.json").write_text(json.dumps(cfg), encoding="utf-8")
        try:
            voice = await asyncio.to_thread(PiperVoice.load, str(tmp / "model.onnx"))
            chunks = await asyncio.to_thread(lambda: list(voice.synthesize("नमस्ते, यह एक परीक्षण है।")))
        except Exception:  # noqa: BLE001 - any load/synthesis failure means the model is unusable
            raise HTTPException(422, "The model could not be loaded or did not speak.") from None
        if not chunks or sum(len(c.audio_int16_array) for c in chunks) < 2205:
            raise HTTPException(422, "The model produced no audio.")
        record = {
            "id": voice_id,
            "name": str(info.get("name") or voice_id)[:120],
            "language": "hi" if info.get("language") != "en" else "en",
            "gender": None,
            "licence": str(info.get("licence") or "Owner's own recordings, with recorded consent")[:300],
            "commercial": info.get("commercial") is True,
            "description": str(info.get("description") or "")[:300],
            "tenant_id": str(info.get("tenant_id") or ""),
        }
        (tmp / "voice.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        dest = REG.custom_dir / voice_id
        REG.forget(voice_id)
        if dest.exists():
            shutil.rmtree(dest)
        REG.custom_dir.mkdir(parents=True, exist_ok=True)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    out = REG.get(voice_id)
    return {"voice": out.public() if out else None}


@app.delete("/v1/voices/{voice_id}", dependencies=[Depends(auth)])
def delete_voice(voice_id: str) -> dict[str, object]:
    import re

    if not re.match(CUSTOM_ID, voice_id):
        raise HTTPException(422, "Invalid custom voice id.")
    REG.forget(voice_id)
    dest = REG.custom_dir / voice_id
    existed = dest.exists()
    if existed:
        shutil.rmtree(dest)
    return {"deleted": existed}
