/**
 * Lossless microphone recorder for voice training data.
 *
 * Captures raw PCM from the mic (no Opus/MP3 compression), then resamples to 22,050 Hz
 * mono with an OfflineAudioContext and encodes 16-bit PCM WAV: the format Piper trains
 * on. Browser processing that would colour the voice (echo cancellation, noise
 * suppression, auto gain) is turned off. A live level (0..1, measured) is exposed for
 * the input meter. Audio never leaves the page until the caller uploads the WAV.
 */

export const TRAINING_RATE = 22_050;

export interface MicSession {
  stream: MediaStream;
  ctx: AudioContext;
  /** Current input peak (0..1), measured from the mic. */
  level(): number;
  start(): void;
  stop(): Promise<{ wav: Blob; seconds: number }>;
  close(): void;
}

export function encodeWav(samples: Float32Array, rate: number): Blob {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o: number, s: string) =>
    [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]!));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

export async function resample(
  samples: Float32Array,
  from: number,
  to = TRAINING_RATE,
): Promise<Float32Array> {
  if (from === to) return samples;
  const length = Math.max(1, Math.round((samples.length * to) / from));
  const off = new OfflineAudioContext(1, length, to);
  const src = off.createBufferSource();
  const b = off.createBuffer(1, samples.length, from);
  b.copyToChannel(samples as Float32Array<ArrayBuffer>, 0);
  src.buffer = b;
  src.connect(off.destination);
  src.start();
  const out = await off.startRendering();
  return out.getChannelData(0).slice();
}

export async function openMic(): Promise<MicSession> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: false,
      noiseSuppression: false,
      autoGainControl: false,
    },
  });
  const ctx = new AudioContext();
  const src = ctx.createMediaStreamSource(stream);
  // ScriptProcessor: deprecated but universally supported and needs no worklet module.
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const sink = ctx.createGain();
  sink.gain.value = 0; // keep the graph running without playing the mic back
  let chunks: Float32Array[] = [];
  let recording = false;
  let peak = 0;
  proc.onaudioprocess = (e) => {
    const data = e.inputBuffer.getChannelData(0);
    let p = 0;
    for (let i = 0; i < data.length; i++) p = Math.max(p, Math.abs(data[i]!));
    peak = p;
    if (recording) chunks.push(new Float32Array(data));
  };
  src.connect(proc).connect(sink).connect(ctx.destination);
  return {
    stream,
    ctx,
    level: () => peak,
    start() {
      chunks = [];
      recording = true;
    },
    async stop() {
      recording = false;
      const total = chunks.reduce((n, c) => n + c.length, 0);
      const all = new Float32Array(total);
      let o = 0;
      for (const c of chunks) {
        all.set(c, o);
        o += c.length;
      }
      chunks = [];
      const pcm = await resample(all, ctx.sampleRate);
      return { wav: encodeWav(pcm, TRAINING_RATE), seconds: pcm.length / TRAINING_RATE };
    },
    close() {
      proc.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
    },
  };
}
