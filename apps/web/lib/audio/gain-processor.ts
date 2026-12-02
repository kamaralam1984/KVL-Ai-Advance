/**
 * Twilio Voice SDK AudioProcessor that applies a real, adjustable gain (Web Audio).
 * Added to the mic path (`addProcessor(p)`) it changes what the caller hears from you;
 * added to the remote path (`addProcessor(p, true)`) it changes the call's speaker volume.
 */
export class GainProcessor {
  private ctx: AudioContext | null = null;
  private gain: GainNode | null = null;
  private db: number;

  constructor(initialDb = 0) {
    this.db = initialDb;
  }

  get gainDb(): number {
    return this.db;
  }

  setGainDb(db: number): void {
    this.db = db;
    if (this.gain && this.ctx) {
      this.gain.gain.setTargetAtTime(db <= -40 ? 0 : 10 ** (db / 20), this.ctx.currentTime, 0.02);
    }
  }

  async createProcessedStream(stream: MediaStream): Promise<MediaStream> {
    this.ctx = new AudioContext();
    const src = this.ctx.createMediaStreamSource(stream);
    this.gain = this.ctx.createGain();
    const dest = this.ctx.createMediaStreamDestination();
    src.connect(this.gain).connect(dest);
    this.setGainDb(this.db);
    return dest.stream;
  }

  async destroyProcessedStream(): Promise<void> {
    const ctx = this.ctx;
    this.ctx = null;
    this.gain = null;
    await ctx?.close();
  }
}
