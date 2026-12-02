/**
 * Real-time pitch shifter (AudioWorklet): changes pitch without changing speed.
 *
 * Classic dual-tap delay-line shifter: two read heads sweep through a short delay
 * buffer at a rate set by the pitch ratio and are cross-faded with a sine window so
 * the wrap-around is inaudible. Light on CPU; good for monitoring and previews.
 * Parameters: `ratio` (0.5..2, 1 = unchanged), `gain` (linear output gain).
 *
 * Served from /worklets (same origin) so the Voice Lab CSP can allow it without blob: URLs.
 */
export const PITCH_SHIFTER_URL = "/worklets/kvl-pitch-shifter.js";

const loaded = new WeakSet<BaseAudioContext>();

export async function createPitchShifter(ctx: AudioContext): Promise<AudioWorkletNode> {
  if (!loaded.has(ctx)) {
    await ctx.audioWorklet.addModule(PITCH_SHIFTER_URL);
    loaded.add(ctx);
  }
  return new AudioWorkletNode(ctx, "kvl-pitch-shifter", { outputChannelCount: [1] });
}
