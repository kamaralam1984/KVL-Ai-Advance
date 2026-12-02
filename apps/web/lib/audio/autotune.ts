/**
 * Auto-tune (pitch correction). Pure functions, driven by the measured input pitch:
 * the corrected note is the nearest note of the chosen key/scale to (input + manual
 * pitch), and the correction moves toward it at the retune speed. The result is
 * applied to the real pitch shifter's ratio.
 */

export const KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"] as const;
export const SCALES = {
  chromatic: { label: "Chromatic (every note)", steps: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] },
  major: { label: "Major", steps: [0, 2, 4, 5, 7, 9, 11] },
  minor: { label: "Natural minor", steps: [0, 2, 3, 5, 7, 8, 10] },
  pentatonic: { label: "Major pentatonic", steps: [0, 2, 4, 7, 9] },
} as const;
export type ScaleKey = keyof typeof SCALES;

export const midiFromHz = (hz: number) => 69 + 12 * Math.log2(hz / 440);

/** Nearest MIDI note (fractional input) that belongs to the key/scale. */
export function snapToScale(midi: number, key: number, scale: ScaleKey): number {
  const steps = SCALES[scale].steps as readonly number[];
  let best = Math.round(midi);
  let bestDist = Infinity;
  for (let n = Math.floor(midi) - 12; n <= Math.ceil(midi) + 12; n++) {
    const pc = (((n - key) % 12) + 12) % 12;
    if (!steps.includes(pc)) continue;
    const d = Math.abs(n - midi);
    if (d < bestDist) {
      bestDist = d;
      best = n;
    }
  }
  return best;
}

/**
 * Smoothing factor per animation frame for a retune speed 0..100 (0 = instant, the
 * "hard tune" effect; 100 = slow and natural, ~400 ms).
 */
export function retuneAlpha(speed: number, frameMs = 16.7): number {
  const tauMs = 1 + (Math.max(0, Math.min(100, speed)) / 100) * 400;
  return 1 - Math.exp(-frameMs / tauMs);
}

/**
 * Next correction (semitones) given the measured input pitch (Hz or null when
 * unvoiced), the manual pitch shift, and the previous correction.
 */
export function nextCorrection(opts: {
  inHz: number | null;
  manual: number;
  key: number;
  scale: ScaleKey;
  speed: number;
  previous: number;
}): number {
  const { inHz, manual, key, scale, speed, previous } = opts;
  if (!inHz) return previous * 0.9; // unvoiced: relax toward no correction
  const shifted = midiFromHz(inHz) + manual;
  const target = snapToScale(shifted, key, scale) - shifted;
  const a = retuneAlpha(speed);
  return previous + (target - previous) * a;
}
