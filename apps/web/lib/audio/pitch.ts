/**
 * Real-signal audio measurements for the device UI (no simulated values).
 *
 * `detectPitch` uses the normalised square difference function (McLeod pitch method,
 * simplified): robust for speech/singing in 70–1000 Hz, returns null on silence or noise.
 */

export const NOTE_NAMES = [
  "C",
  "C#",
  "D",
  "D#",
  "E",
  "F",
  "F#",
  "G",
  "G#",
  "A",
  "A#",
  "B",
] as const;

export function rms(buf: Float32Array): number {
  let s = 0;
  for (let i = 0; i < buf.length; i++) s += buf[i]! * buf[i]!;
  return Math.sqrt(s / buf.length);
}

/** RMS → dBFS (−Infinity for digital silence). */
export function dbfs(value: number): number {
  return value > 0 ? 20 * Math.log10(value) : -Infinity;
}

/** dBFS → 0..1 meter position over a 60 dB window. */
export function meterLevel(db: number, floor = -60): number {
  if (!Number.isFinite(db)) return 0;
  return Math.min(1, Math.max(0, (db - floor) / -floor));
}

export interface Pitch {
  hz: number;
  clarity: number; // 0..1, how periodic the signal is
}

export function detectPitch(
  buf: Float32Array,
  sampleRate: number,
  { minHz = 70, maxHz = 1000, minRms = 0.01, minClarity = 0.8 } = {},
): Pitch | null {
  if (rms(buf) < minRms) return null;
  const n = buf.length;
  const minLag = Math.max(2, Math.floor(sampleRate / maxHz));
  const maxLag = Math.min(n - 1, Math.ceil(sampleRate / minHz));
  const nsdf = new Float32Array(maxLag + 2);
  for (let lag = minLag - 1; lag <= maxLag + 1 && lag < n; lag++) {
    let acf = 0;
    let energy = 0;
    for (let i = 0; i + lag < n; i++) {
      const a = buf[i]!;
      const b = buf[i + lag]!;
      acf += a * b;
      energy += a * a + b * b;
    }
    nsdf[lag] = energy > 0 ? (2 * acf) / energy : 0;
  }
  // Highest peak after the first zero crossing; take the first peak ≥ 0.9 × max (avoids octave errors).
  let start = minLag;
  while (start < maxLag && nsdf[start]! > 0) start++;
  const peaks: number[] = [];
  for (let lag = start + 1; lag < maxLag; lag++) {
    if (nsdf[lag]! > nsdf[lag - 1]! && nsdf[lag]! >= nsdf[lag + 1]! && nsdf[lag]! > 0)
      peaks.push(lag);
  }
  if (!peaks.length) return null;
  const best = Math.max(...peaks.map((p) => nsdf[p]!));
  const lag = peaks.find((p) => nsdf[p]! >= 0.9 * best)!;
  const clarity = nsdf[lag]!;
  if (clarity < minClarity) return null;
  // Parabolic interpolation for sub-sample accuracy.
  const a = nsdf[lag - 1]!;
  const b = nsdf[lag]!;
  const c = nsdf[lag + 1]!;
  const denom = a - 2 * b + c;
  const shift = denom !== 0 ? (0.5 * (a - c)) / denom : 0;
  return { hz: sampleRate / (lag + shift), clarity };
}

export interface Note {
  name: (typeof NOTE_NAMES)[number];
  octave: number;
  cents: number; // −50..+50 from the nearest equal-tempered note (A4 = 440 Hz)
  midi: number; // fractional MIDI number, for plotting
}

export function noteFromHz(hz: number): Note {
  const midi = 69 + 12 * Math.log2(hz / 440);
  const nearest = Math.round(midi);
  return {
    name: NOTE_NAMES[((nearest % 12) + 12) % 12]!,
    octave: Math.floor(nearest / 12) - 1,
    cents: Math.round((midi - nearest) * 100),
    midi,
  };
}

/** Semitones → playback pitch ratio. */
export const ratioFromSemitones = (st: number) => Math.pow(2, st / 12);
