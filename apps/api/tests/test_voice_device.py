"""Phase 11 device knobs: provider voice settings + μ-law output gain (real effects)."""

from __future__ import annotations

import dataclasses

import pytest

from app.services.voice.adapters import elevenlabs as el
from app.services.voice.adapters.base import TELEPHONY_MULAW_8K, TtsConfig, VoiceSettings
from app.services.voice.audio.gain import apply_gain, gain_table, ulaw_decode, ulaw_encode
from app.services.voice.runtime import RuntimeConfig
from tests.test_voice_tts import KEY, FakeEleven, collect, start

pytestmark = pytest.mark.anyio


def test_ulaw_round_trip_matches_g711() -> None:
    # Every code decodes and re-encodes to itself (except the duplicate zero codes).
    for b in range(256):
        assert ulaw_decode(ulaw_encode(ulaw_decode(b))) == ulaw_decode(b)
    assert ulaw_decode(0xFF) == 0 and ulaw_decode(0x80) == 32124 and ulaw_decode(0x00) == -32124


def test_gain_really_scales_the_signal_and_clips() -> None:
    loud = bytes([ulaw_encode(8000), ulaw_encode(-8000)])
    up = apply_gain(loud, 6.0)
    down = apply_gain(loud, -12.0)
    assert apply_gain(loud, 0.0) == loud  # unity: untouched
    ratio_up = ulaw_decode(up[0]) / 8000
    ratio_down = ulaw_decode(down[0]) / 8000
    assert 1.85 < ratio_up < 2.15  # +6 dB ~ x2 (μ-law quantisation)
    assert 0.22 < ratio_down < 0.28  # -12 dB ~ x0.25
    assert ulaw_decode(up[1]) < 0  # sign kept
    peak = bytes([ulaw_encode(30000)])
    assert ulaw_decode(apply_gain(peak, 6.0)[0]) == 32124  # clipped, not wrapped
    assert len(apply_gain(bytes(range(256)), 3.0)) == 256  # length (timing) unchanged
    assert apply_gain(loud, 99) == apply_gain(loud, 6.0)  # clamped to the range
    assert gain_table(6.0) is gain_table(6.0)  # cached


def test_voice_settings_validation() -> None:
    VoiceSettings(stability=0, similarity_boost=1, style=0.5, speed=0.7).validate()
    for bad in (
        VoiceSettings(stability=1.2),
        VoiceSettings(style=-0.1),
        VoiceSettings(speed=1.5),
        VoiceSettings(speed=0.5),
    ):
        with pytest.raises(ValueError):
            bad.validate()
    base = RuntimeConfig(voice_id="VoiceAbc123")
    assert base.validate().voice_settings() == VoiceSettings()
    with pytest.raises(ValueError, match="Output volume"):
        dataclasses.replace(base, output_gain_db=9).validate()
    with pytest.raises(ValueError, match="speed"):
        dataclasses.replace(base, voice_speed=2).validate()
    # Stored with the session and restored.
    tuned = dataclasses.replace(base, voice_speed=1.1, output_gain_db=-3).validate()
    assert RuntimeConfig.from_dict(tuned.as_dict()) == tuned


async def test_elevenlabs_receives_the_knob_values() -> None:
    fake = await start(FakeEleven())
    cfg = TtsConfig(
        voice_id="VoiceAbc123",
        language="hi",
        output=TELEPHONY_MULAW_8K,
        voice=VoiceSettings(stability=0.3, similarity_boost=0.9, style=0.2, speed=1.15),
    )
    stream = await el.ElevenLabsTts(KEY, base_url=fake.base).open(cfg)
    await stream.send_text("Namaste.", flush=True)
    await stream.end_input()
    await collect(stream)
    assert fake.received[0]["voice_settings"] == {
        "stability": 0.3,
        "similarity_boost": 0.9,
        "style": 0.2,
        "speed": 1.15,
    }
    assert fake.server is not None
    fake.server.close()
