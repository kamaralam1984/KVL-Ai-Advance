"""Measure real CPU speed of self-hosted TTS / STT on this machine.

RTF (real-time factor) = processing seconds / audio seconds. RTF < 1 means faster than
real time; a phone call needs the first audio in well under ~1 s.
"""
import json, os, sys, time, wave
import numpy as np
import psutil
import soundfile as sf

OUT = "/bench/out"
os.makedirs(OUT, exist_ok=True)
LINE_HI = "नमस्ते, मैं आशा बोल रही हूँ। क्या अभी आपसे दो मिनट बात हो सकती है?"
LINE_EN = "Hello, this is an AI assistant calling about your water purifier service."
results = {"cpu_threads": os.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1)}

def rss():
    return round(psutil.Process().memory_info().rss / 1e9, 2)

which = sys.argv[1:] or ["piper", "whisper", "chatterbox"]

if "piper" in which:
    from piper import PiperVoice
    from piper.download_voices import download_voice
    for voice in ("hi_IN-rohan-medium", "en_US-lessac-medium"):
        from pathlib import Path; Path("/models/piper").mkdir(parents=True, exist_ok=True); download_voice(voice, Path("/models/piper"))
        t0 = time.time(); v = PiperVoice.load(f"/models/piper/{voice}.onnx"); load = time.time() - t0
        text = LINE_HI if voice.startswith("hi") else LINE_EN
        v.synthesize_wav  # api check
        path = f"{OUT}/piper-{voice}.wav"
        t0 = time.time()
        with wave.open(path, "wb") as w:
            v.synthesize_wav(text, w)
        dt = time.time() - t0
        dur = sf.info(path).duration
        # first-chunk latency (streaming)
        t0 = time.time(); first = None
        for chunk in v.synthesize(text):
            first = time.time() - t0; break
        results[f"piper:{voice}"] = {"load_s": round(load, 2), "synth_s": round(dt, 2), "audio_s": round(dur, 2),
                                     "rtf": round(dt / dur, 3), "first_chunk_s": round(first or 0, 3), "rss_gb": rss()}
        print(voice, results[f"piper:{voice}"], flush=True)

if "whisper" in which:
    from faster_whisper import WhisperModel
    src = f"{OUT}/piper-hi_IN-rohan-medium.wav"
    for size in ("base", "small"):
        t0 = time.time(); m = WhisperModel(size, device="cpu", compute_type="int8", download_root="/models/whisper"); load = time.time() - t0
        t0 = time.time(); segs, info = m.transcribe(src, language="hi", beam_size=1, vad_filter=False)
        text = " ".join(s.text for s in segs); dt = time.time() - t0
        results[f"whisper:{size}"] = {"load_s": round(load, 2), "stt_s": round(dt, 2), "audio_s": round(info.duration, 2),
                                      "rtf": round(dt / info.duration, 3), "text": text.strip(), "rss_gb": rss()}
        print(size, results[f"whisper:{size}"], flush=True)

if "chatterbox" in which:
    import torch
    torch.set_num_threads(os.cpu_count() or 4)
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    t0 = time.time(); tts = ChatterboxMultilingualTTS.from_pretrained(device="cpu"); load = time.time() - t0
    ref = f"{OUT}/piper-hi_IN-rohan-medium.wav"  # stand-in "your voice" reference (a synthetic voice, not a person)
    for label, text in (("short", "नमस्ते, आप कैसे हैं?"), ("line", LINE_HI)):
        t0 = time.time()
        wav = tts.generate(text, language_id="hi", audio_prompt_path=ref)
        dt = time.time() - t0
        audio = wav.squeeze().numpy(); dur = len(audio) / tts.sr
        sf.write(f"{OUT}/chatterbox-{label}.wav", audio, tts.sr)
        results[f"chatterbox:{label}"] = {"load_s": round(load, 1), "synth_s": round(dt, 1), "audio_s": round(dur, 2),
                                          "rtf": round(dt / dur, 2), "rss_gb": rss()}
        print(label, results[f"chatterbox:{label}"], flush=True)

json.dump(results, open(f"{OUT}/results-{'-'.join(which)}.json", "w"), indent=2, ensure_ascii=False)
print(json.dumps(results, indent=2, ensure_ascii=False))
