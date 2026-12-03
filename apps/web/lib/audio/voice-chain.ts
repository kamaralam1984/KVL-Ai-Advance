/**
 * Voice Lab signal chain (Web Audio, all in the browser; nothing is uploaded).
 *
 *   mic → input gain → [inA] → pitch shifter → 5-band EQ
 *       → character (body, soft/hard tilt + top roll-off, de-ess, phone band)
 *       → warmth (waveshaper) → compressor → makeup
 *       → effects (dry + doubler/chorus + echo) → dry/room (convolver) → volume → [outA]
 *       → speakers (only when monitoring) and → recorder destination
 *
 * Every control maps to a real node parameter; the analysers feed every meter.
 */
import { createPitchShifter } from "@/lib/audio/pitch-shifter";

export const EQ_BANDS = [
  { key: "low", label: "Low", hz: 100, type: "lowshelf" },
  { key: "lowmid", label: "Low-mid", hz: 300, type: "peaking" },
  { key: "mid", label: "Mid", hz: 1000, type: "peaking" },
  { key: "presence", label: "Presence", hz: 3000, type: "peaking" },
  { key: "air", label: "Air", hz: 9000, type: "highshelf" },
] as const satisfies ReadonlyArray<{
  key: string;
  label: string;
  hz: number;
  type: BiquadFilterType;
}>;
export type EqKey = (typeof EQ_BANDS)[number]["key"];
export const EQ_RANGE_DB = 12;

export interface VoiceChain {
  ctx: AudioContext;
  stream: MediaStream;
  input: GainNode;
  shifter: AudioWorkletNode;
  eq: BiquadFilterNode[];
  warmth: WaveShaperNode;
  compressor: DynamicsCompressorNode;
  makeup: GainNode;
  character: CharacterNodes;
  effects: EffectNodes;
  dry: GainNode;
  wet: GainNode;
  volume: GainNode;
  inA: AnalyserNode;
  outA: AnalyserNode;
  /** Processed voice for the recorder. */
  processed: MediaStreamAudioDestinationNode;
  /** Unprocessed microphone (after input gain) for the recorder. */
  original: MediaStreamAudioDestinationNode;
}

export interface CharacterNodes {
  body: BiquadFilterNode;
  tilt: BiquadFilterNode;
  rolloff: BiquadFilterNode;
  deess: BiquadFilterNode;
  phoneLow: BiquadFilterNode;
  phoneHigh: BiquadFilterNode;
}

export interface EffectNodes {
  doubleDelay: DelayNode;
  doubleMix: GainNode;
  echoDelay: DelayNode;
  echoFeedback: GainNode;
  echoMix: GainNode;
}

export const dbToGain = (db: number) => Math.pow(10, db / 20);

/** Transparent edges used when a band-limit is switched off. */
const OPEN_LOW_HZ = 20;
const OPEN_HIGH_HZ = 20000;

/**
 * Voice character → real filter settings.
 * - tone −100 (soft) … +100 (hard): a high shelf at 2.5 kHz (±8 dB); the soft side also
 *   rolls the top end off (down to ~6 kHz) so the voice sounds rounder.
 * - body −100 … +100: chest resonance at 180 Hz (±6 dB).
 * - deess 0 … 100: a static cut at 6.5 kHz (up to −10 dB) for sharp "s" sounds.
 * - phone: telephone band (300–3400 Hz) to hear how the voice lands on a call.
 */
export function characterSettings(c: {
  tone: number;
  body: number;
  deess: number;
  phone: boolean;
}) {
  const tone = Math.max(-100, Math.min(100, c.tone)) / 100;
  return {
    bodyDb: (Math.max(-100, Math.min(100, c.body)) / 100) * 6,
    tiltDb: tone * 8,
    rolloffHz: tone < 0 ? Math.round(OPEN_HIGH_HZ * Math.pow(2, tone * 1.75)) : OPEN_HIGH_HZ,
    deessDb: -(Math.max(0, Math.min(100, c.deess)) / 100) * 10,
    phoneLowHz: c.phone ? 300 : OPEN_LOW_HZ,
    phoneHighHz: c.phone ? 3400 : OPEN_HIGH_HZ,
  };
}

/** Effects → real node settings (mix levels 0..1, echo time in seconds). */
export function effectSettings(e: { double: number; echo: number; echoMs: number }) {
  return {
    doubleMix: (Math.max(0, Math.min(100, e.double)) / 100) * 0.8,
    echoMix: (Math.max(0, Math.min(100, e.echo)) / 100) * 0.7,
    echoSeconds: Math.max(0.06, Math.min(0.9, e.echoMs / 1000)),
    // Feedback rises with the mix but stays well below 1, so echoes always die away.
    echoFeedback: 0.25 + (Math.max(0, Math.min(100, e.echo)) / 100) * 0.3,
  };
}

/** Soft-clip curve: `amount` 0 = linear (bypass), 1 = strong tube-like saturation. */
export function warmthCurve(amount: number, n = 2048): Float32Array {
  const curve = new Float32Array(n);
  const k = 1 + amount * 12;
  const norm = Math.tanh(k);
  for (let i = 0; i < n; i++) {
    const x = (i / (n - 1)) * 2 - 1;
    curve[i] = amount <= 0 ? x : Math.tanh(k * x) / norm;
  }
  return curve;
}

/** Compressor settings for an amount 0..1 (0 = effectively off). */
export function compressorSettings(amount: number) {
  return {
    threshold: -6 - amount * 34, // dB
    ratio: 1 + amount * 9,
    knee: 8,
    attack: 0.004,
    release: 0.18,
    makeupDb: amount * 10,
  };
}

/** A decaying-noise room impulse response (stereo), ~`seconds` long. */
export function roomImpulse(ctx: BaseAudioContext, seconds = 1.6, decay = 3): AudioBuffer {
  const len = Math.max(1, Math.floor(ctx.sampleRate * seconds));
  const buf = ctx.createBuffer(2, len, ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const d = buf.getChannelData(ch);
    for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, decay);
  }
  return buf;
}

export async function createVoiceChain(stream: MediaStream): Promise<VoiceChain> {
  // "balanced" gives the audio thread a slightly larger buffer than "interactive", which
  // prevents dropouts (the voice cutting in and out) on slower laptops while keeping the
  // monitor delay small.
  const ctx = new AudioContext({ latencyHint: "balanced" });
  const src = ctx.createMediaStreamSource(stream);
  const input = ctx.createGain();
  const shifter = await createPitchShifter(ctx);
  const eq = EQ_BANDS.map((b) => {
    const f = ctx.createBiquadFilter();
    f.type = b.type;
    f.frequency.value = b.hz;
    f.Q.value = b.type === "peaking" ? 1.0 : 0.7;
    f.gain.value = 0;
    return f;
  });
  const filter = (type: BiquadFilterType, hz: number, q: number) => {
    const f = ctx.createBiquadFilter();
    f.type = type;
    f.frequency.value = hz;
    f.Q.value = q;
    f.gain.value = 0;
    return f;
  };
  const character: CharacterNodes = {
    body: filter("peaking", 180, 0.9),
    tilt: filter("highshelf", 2500, 0.7),
    rolloff: filter("lowpass", OPEN_HIGH_HZ, 0.5),
    deess: filter("peaking", 6500, 2),
    phoneLow: filter("highpass", OPEN_LOW_HZ, 0.7),
    phoneHigh: filter("lowpass", OPEN_HIGH_HZ, 0.7),
  };
  const warmth = ctx.createWaveShaper();
  warmth.curve = warmthCurve(0) as Float32Array<ArrayBuffer>;
  warmth.oversample = "2x";
  const compressor = ctx.createDynamicsCompressor();
  const makeup = ctx.createGain();
  // Effects: the dry signal plus a doubler (short delay swept by a slow LFO = chorus) and
  // an echo (delay with damped feedback). Both mixes start at 0 (off).
  const fxOut = ctx.createGain();
  const doubleDelay = ctx.createDelay(0.1);
  doubleDelay.delayTime.value = 0.018;
  const lfo = ctx.createOscillator();
  lfo.frequency.value = 0.8;
  const lfoDepth = ctx.createGain();
  lfoDepth.gain.value = 0.004;
  lfo.connect(lfoDepth).connect(doubleDelay.delayTime);
  lfo.start();
  const doubleMix = ctx.createGain();
  doubleMix.gain.value = 0;
  const echoDelay = ctx.createDelay(1);
  echoDelay.delayTime.value = 0.28;
  const echoDamp = filter("lowpass", 3500, 0.7);
  const echoFeedback = ctx.createGain();
  echoFeedback.gain.value = 0.3;
  const echoMix = ctx.createGain();
  echoMix.gain.value = 0;
  const effects: EffectNodes = { doubleDelay, doubleMix, echoDelay, echoFeedback, echoMix };
  const dry = ctx.createGain();
  const wet = ctx.createGain();
  wet.gain.value = 0;
  const reverb = ctx.createConvolver();
  reverb.buffer = roomImpulse(ctx);
  const volume = ctx.createGain();
  const inA = ctx.createAnalyser();
  const outA = ctx.createAnalyser();
  inA.fftSize = outA.fftSize = 2048;
  const processed = ctx.createMediaStreamDestination();
  const original = ctx.createMediaStreamDestination();

  src.connect(input);
  input.connect(inA);
  input.connect(original);
  let node: AudioNode = input.connect(shifter);
  for (const f of eq) node = node.connect(f);
  for (const f of [
    character.body,
    character.tilt,
    character.rolloff,
    character.deess,
    character.phoneLow,
    character.phoneHigh,
  ])
    node = node.connect(f);
  node.connect(warmth).connect(compressor).connect(makeup);
  makeup.connect(fxOut);
  makeup.connect(doubleDelay).connect(doubleMix).connect(fxOut);
  makeup.connect(echoDelay);
  echoDelay.connect(echoDamp).connect(echoFeedback).connect(echoDelay);
  echoDelay.connect(echoMix).connect(fxOut);
  fxOut.connect(dry).connect(volume);
  fxOut.connect(reverb).connect(wet).connect(volume);
  volume.connect(outA);
  volume.connect(processed);
  return {
    ctx,
    stream,
    input,
    shifter,
    eq,
    warmth,
    compressor,
    makeup,
    character,
    effects,
    dry,
    wet,
    volume,
    inA,
    outA,
    processed,
    original,
  };
}

/** Combined magnitude response (dB) of the EQ at `freqs` — read from the real filters. */
export function eqResponseDb(
  eq: BiquadFilterNode[],
  freqs: Float32Array<ArrayBuffer>,
): Float32Array {
  const total = new Float32Array(freqs.length);
  const mag = new Float32Array(freqs.length);
  const phase = new Float32Array(freqs.length);
  for (const f of eq) {
    f.getFrequencyResponse(freqs, mag, phase);
    for (let i = 0; i < freqs.length; i++) total[i]! += 20 * Math.log10(Math.max(mag[i]!, 1e-6));
  }
  return total;
}
