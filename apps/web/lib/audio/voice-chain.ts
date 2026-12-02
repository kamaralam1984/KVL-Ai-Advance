/**
 * Voice Lab signal chain (Web Audio, all in the browser; nothing is uploaded).
 *
 *   mic → input gain → [inA] → pitch shifter → 5-band EQ → warmth (waveshaper)
 *       → compressor → makeup → dry/room (convolver) → volume → [outA]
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

export const dbToGain = (db: number) => Math.pow(10, db / 20);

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
  const ctx = new AudioContext();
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
  const warmth = ctx.createWaveShaper();
  warmth.curve = warmthCurve(0) as Float32Array<ArrayBuffer>;
  warmth.oversample = "2x";
  const compressor = ctx.createDynamicsCompressor();
  const makeup = ctx.createGain();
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
  node.connect(warmth).connect(compressor).connect(makeup);
  makeup.connect(dry).connect(volume);
  makeup.connect(reverb).connect(wet).connect(volume);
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
