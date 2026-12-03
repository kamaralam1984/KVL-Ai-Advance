/* KVL AI CALL: real-time pitch shifter (see lib/audio/pitch-shifter.ts). */
class KvlPitchShifter extends AudioWorkletProcessor {
  static get parameterDescriptors() {
    return [
      { name: "ratio", defaultValue: 1, minValue: 0.5, maxValue: 2, automationRate: "k-rate" },
      { name: "gain", defaultValue: 1, minValue: 0, maxValue: 4, automationRate: "k-rate" },
    ];
  }
  constructor() {
    super();
    this.size = Math.round(sampleRate * 0.05); // 50 ms window
    this.buf = new Float32Array(this.size * 2);
    this.w = 0;
    this.phase = 0;
  }
  process(inputs, outputs, params) {
    const input = inputs[0] && inputs[0][0];
    const out = outputs[0];
    if (!out || !out[0]) return true;
    const ratio = params.ratio[0];
    const gain = params.gain[0];
    const N = this.buf.length;
    const size = this.size;
    const step = (1 - ratio) / size; // phase advance per sample
    for (let i = 0; i < out[0].length; i++) {
      this.buf[this.w] = input ? input[i] : 0;
      let y = 0;
      for (let h = 0; h < 2; h++) {
        const p = (this.phase + h * 0.5) % 1;
        const delay = p * size;
        let r = this.w - delay;
        if (r < 0) r += N;
        const i0 = Math.floor(r);
        const frac = r - i0;
        const s = this.buf[i0 % N] * (1 - frac) + this.buf[(i0 + 1) % N] * frac;
        // sin² (Hann) weights: the two taps, half a window apart, always sum to exactly 1,
        // so the level stays constant while shifting (plain sin weights pulsed up to +3 dB
        // every window, which sounded like the voice stopping and starting).
        const wgt = Math.sin(Math.PI * p);
        y += s * wgt * wgt;
      }
      const v = y * gain;
      for (let c = 0; c < out.length; c++) out[c][i] = v;
      this.w = (this.w + 1) % N;
      this.phase = (this.phase + step + 1) % 1;
    }
    return true;
  }
}
registerProcessor("kvl-pitch-shifter", KvlPitchShifter);
