"use client";

import {
  Circle,
  Download,
  Headphones,
  Mic,
  MicOff,
  Phone,
  Save,
  Square,
  Trash2,
  Wand2,
} from "lucide-react";
import {
  type ReactNode,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { DEVICE_SKIN, DeviceWell, Lamp, LedMeter, Readout } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import { Button, Panel } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { KEYS, type ScaleKey, SCALES, nextCorrection } from "@/lib/audio/autotune";
import { useMicPolicyDocument } from "@/lib/audio/mic-policy";
import {
  type Note,
  dbfs,
  detectPitch,
  meterLevel,
  noteFromHz,
  ratioFromSemitones,
  rms,
} from "@/lib/audio/pitch";
import {
  EQ_BANDS,
  EQ_RANGE_DB,
  type VoiceChain,
  characterSettings,
  compressorSettings,
  createVoiceChain,
  dbToGain,
  effectSettings,
  eqResponseDb,
  warmthCurve,
} from "@/lib/audio/voice-chain";

import {
  BUILT_IN_TEMPLATES,
  DEFAULT_SETTINGS,
  MAX_CUSTOM,
  type VoiceSettings,
  type VoiceTemplate,
  customSnapshot,
  loadCustom,
  subscribeCustom,
  saveCustom,
} from "./templates";
import { type Take, MAX_TAKES, extFor, useRecorder } from "./use-recorder";

/**
 * Voice Lab: a studio-style voice designer over the real microphone signal.
 *
 * Chain (Web Audio, lib/audio/voice-chain.ts): mic → input → pitch shifter (+ auto-tune)
 * → 5-band EQ → warmth → compressor → room → volume → speakers (only when monitoring) and
 * the recorder. Every number and light on screen is measured from the live analysers or
 * read from the real nodes; nothing is simulated. Audio and recordings stay in this
 * browser; nothing is uploaded.
 */

const HISTORY = 240; // points on the scope (~4 s at 60 fps)
const MIDI_LOW = 40; // E2
const MIDI_HIGH = 76; // E5
const HOLD_MS = 1500; // a measured pitch stays on the readout this long after it was heard
const UI_EVERY = 4; // React readouts update every N animation frames
// Light equalizer: octave bands (centre Hz) measured from the OUTPUT analyser.
const SPEC_BANDS = [63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];
const SPEC_LABELS = ["63", "125", "250", "500", "1k", "2k", "4k", "8k", "16k"];
const SPEC_FLOOR_DB = -90;
const SPEC_CEIL_DB = -25;
const PEAK_FALL = 0.012;
const LED_ROWS = 16;
const CURVE_POINTS = 96;

interface Reading {
  inDb: number;
  outDb: number;
  inNote: Note | null;
  outNote: Note | null;
  inHz: number | null;
  outHz: number | null;
  reductionDb: number;
  correction: number;
  bandsText: string;
}

const fmtDb = (v: number) => `${v > 0 ? "+" : ""}${v} dB`;
const fmtPct = (v: number) => (v <= 0 ? "Off" : `${v}%`);
const fmtSt = (v: number) => `${v > 0 ? "+" : ""}${v} st`;
const fmtSigned = (v: number) => (v === 0 ? "0" : `${v > 0 ? "+" : ""}${v}`);

/** Average power per octave band from analyser dB bins, mapped to 0..1. */
export function octaveLevels(freqDb: Float32Array, sampleRate: number, fftSize: number): number[] {
  const binHz = sampleRate / fftSize;
  return SPEC_BANDS.map((fc) => {
    const lo = Math.max(1, Math.floor(fc / Math.SQRT2 / binHz));
    const hi = Math.min(freqDb.length - 1, Math.ceil((fc * Math.SQRT2) / binHz));
    let p = 0;
    let k = 0;
    for (let i = lo; i <= hi; i++) {
      const v = freqDb[i]!;
      if (Number.isFinite(v)) {
        p += Math.pow(10, v / 10);
        k++;
      }
    }
    if (!k || p <= 0) return 0;
    const db = 10 * Math.log10(p / k);
    return Math.min(1, Math.max(0, (db - SPEC_FLOOR_DB) / (SPEC_CEIL_DB - SPEC_FLOOR_DB)));
  });
}

/** Number of lit LEDs for a 0..1 level. */
export const litLeds = (level: number, rows = LED_ROWS) =>
  Math.round(Math.min(1, Math.max(0, level)) * rows);

const sameSettings = (a: VoiceSettings, b: VoiceSettings) =>
  JSON.stringify(a) === JSON.stringify(b);

export function VoiceLab() {
  useMicPolicyDocument();
  const chain = useRef<VoiceChain | null>(null);
  const raf = useRef<number | null>(null);
  const scope = useRef<HTMLCanvasElement | null>(null);
  const spectrum = useRef<HTMLCanvasElement | null>(null);
  const trace = useRef<{ inp: (number | null)[]; out: (number | null)[] }>({ inp: [], out: [] });
  const curve = useRef<Float32Array | null>(null);
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [monitor, setMonitor] = useState(false);
  const [gainDb, setGainDb] = useState(0);
  const [volumeDb, setVolumeDb] = useState(-6);
  const [s, setS] = useState<VoiceSettings>(DEFAULT_SETTINGS);
  const settings = useRef(s);
  useEffect(() => {
    settings.current = s;
  }, [s]);
  const [templateId, setTemplateId] = useState("natural");
  const customRaw = useSyncExternalStore(subscribeCustom, customSnapshot, () => "[]");
  // eslint-disable-next-line react-hooks/exhaustive-deps -- re-parse only when storage changes
  const custom = useMemo(() => loadCustom(), [customRaw]);
  const [reading, setReading] = useState<Reading | null>(null);
  const [sampleRate, setSampleRate] = useState<number | null>(null);
  const [recSource, setRecSource] = useState<Take["source"]>("processed");
  const recorder = useRecorder();

  const templates = useMemo(() => [...BUILT_IN_TEMPLATES, ...custom], [custom]);
  const current = templates.find((x) => x.id === templateId) ?? null;
  const modified = current ? !sameSettings(current.settings, s) : true;

  // ---------------------------------------------------------------- knobs → real nodes
  useEffect(() => {
    const c = chain.current;
    if (c) c.input.gain.setTargetAtTime(dbToGain(gainDb), c.ctx.currentTime, 0.02);
  }, [gainDb, live]);
  useEffect(() => {
    const c = chain.current;
    if (c)
      c.volume.gain.setTargetAtTime(
        volumeDb <= -60 ? 0 : dbToGain(volumeDb),
        c.ctx.currentTime,
        0.02,
      );
  }, [volumeDb, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c || s.autotune.on) return; // with auto-tune on, the analysis loop drives the ratio
    // Glide to the new pitch (~30 ms) instead of jumping, so turning the knob never clicks.
    c.shifter.parameters
      .get("ratio")!
      .setTargetAtTime(ratioFromSemitones(s.pitch), c.ctx.currentTime, 0.03);
  }, [s.pitch, s.autotune.on, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    const p = characterSettings(s.character);
    const t = c.ctx.currentTime;
    const ch = c.character;
    ch.body.gain.setTargetAtTime(p.bodyDb, t, 0.03);
    ch.tilt.gain.setTargetAtTime(p.tiltDb, t, 0.03);
    ch.rolloff.frequency.setTargetAtTime(p.rolloffHz, t, 0.03);
    ch.deess.gain.setTargetAtTime(p.deessDb, t, 0.03);
    ch.phoneLow.frequency.setTargetAtTime(p.phoneLowHz, t, 0.03);
    ch.phoneHigh.frequency.setTargetAtTime(p.phoneHighHz, t, 0.03);
  }, [s.character, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    const p = effectSettings(s.effects);
    const t = c.ctx.currentTime;
    const fx = c.effects;
    fx.doubleMix.gain.setTargetAtTime(p.doubleMix, t, 0.05);
    fx.echoMix.gain.setTargetAtTime(p.echoMix, t, 0.05);
    fx.echoFeedback.gain.setTargetAtTime(p.echoFeedback, t, 0.05);
    fx.echoDelay.delayTime.setTargetAtTime(p.echoSeconds, t, 0.05);
  }, [s.effects, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    EQ_BANDS.forEach((b, i) => c.eq[i]!.gain.setTargetAtTime(s.eq[b.key], c.ctx.currentTime, 0.02));
    const freqs = new Float32Array(CURVE_POINTS);
    for (let i = 0; i < CURVE_POINTS; i++)
      freqs[i] = 40 * Math.pow(16000 / 40, i / (CURVE_POINTS - 1));
    // Read the response after the targets settle (a real reading of the filters).
    const id = setTimeout(() => {
      if (chain.current === c) curve.current = eqResponseDb(c.eq, freqs);
    }, 150);
    return () => clearTimeout(id);
  }, [s.eq, live]);
  useEffect(() => {
    const c = chain.current;
    if (c) c.warmth.curve = warmthCurve(s.warmth / 100) as Float32Array<ArrayBuffer>;
  }, [s.warmth, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    const p = compressorSettings(s.compression / 100);
    const t = c.ctx.currentTime;
    c.compressor.threshold.setValueAtTime(p.threshold, t);
    c.compressor.ratio.setValueAtTime(p.ratio, t);
    c.compressor.knee.setValueAtTime(p.knee, t);
    c.compressor.attack.setValueAtTime(p.attack, t);
    c.compressor.release.setValueAtTime(p.release, t);
    c.makeup.gain.setTargetAtTime(dbToGain(p.makeupDb), t, 0.05);
  }, [s.compression, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    const r = s.room / 100;
    c.wet.gain.setTargetAtTime(r * 0.9, c.ctx.currentTime, 0.05);
    c.dry.gain.setTargetAtTime(1 - r * 0.45, c.ctx.currentTime, 0.05);
  }, [s.room, live]);
  useEffect(() => {
    const c = chain.current;
    if (!c) return;
    if (monitor) c.outA.connect(c.ctx.destination);
    else
      try {
        c.outA.disconnect(c.ctx.destination);
      } catch {
        /* not connected */
      }
  }, [monitor, live]);

  const stop = useCallback(() => {
    if (raf.current !== null) cancelAnimationFrame(raf.current);
    raf.current = null;
    const c = chain.current;
    chain.current = null;
    if (c) {
      c.stream.getTracks().forEach((t) => t.stop());
      void c.ctx.close();
    }
    trace.current = { inp: [], out: [] };
    curve.current = null;
    setLive(false);
    setReading(null);
    setSampleRate(null);
    setMonitor(false);
  }, []);
  useEffect(() => stop, [stop]);
  const stopRecording = recorder.stop;
  useEffect(() => {
    if (!live) stopRecording();
  }, [live, stopRecording]);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        // Studio capture: the browser's call filters are off. Echo cancellation in
        // particular ducks and gates the voice while you speak (it cut the voice in and
        // out, worst with the monitor on). Use headphones to monitor.
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      chain.current = await createVoiceChain(stream);
      setSampleRate(chain.current.ctx.sampleRate);
      setLive(true);
      loop();
    } catch (err) {
      stop();
      setError(
        err instanceof DOMException && err.name === "NotAllowedError"
          ? "Microphone permission was denied. Allow it in the browser's site settings and try again."
          : "Could not start the microphone on this device.",
      );
    } finally {
      setBusy(false);
    }
  }

  function loop() {
    const c = chain.current;
    if (!c) return;
    const a = new Float32Array(c.inA.fftSize);
    const b = new Float32Array(c.outA.fftSize);
    const spec = new Float32Array(c.outA.frequencyBinCount);
    let peaks = SPEC_BANDS.map(() => 0);
    let correction = 0;
    let frame = 0;
    const held = { inHz: null as number | null, inAt: 0, outHz: null as number | null, outAt: 0 };
    const tick = () => {
      if (chain.current !== c) return;
      c.inA.getFloatTimeDomainData(a);
      c.outA.getFloatTimeDomainData(b);
      const pin = detectPitch(a, c.ctx.sampleRate);
      const pout = detectPitch(b, c.ctx.sampleRate);
      const now = performance.now();
      if (pin) Object.assign(held, { inHz: pin.hz, inAt: now });
      if (pout) Object.assign(held, { outHz: pout.hz, outAt: now });
      // Auto-tune: correction toward the nearest scale note, applied to the real shifter.
      const st = settings.current;
      if (st.autotune.on) {
        correction = nextCorrection({
          inHz: pin ? pin.hz : null,
          manual: st.pitch,
          key: st.autotune.key,
          scale: st.autotune.scale,
          speed: st.autotune.speed,
          previous: correction,
        });
        const semis = Math.max(-12, Math.min(12, st.pitch + correction));
        // Smooth glide toward the corrected pitch (a jump every frame sounded choppy).
        c.shifter.parameters
          .get("ratio")!
          .setTargetAtTime(ratioFromSemitones(semis), c.ctx.currentTime, 0.015);
      } else correction = 0;
      const t = trace.current;
      t.inp.push(pin ? noteFromHz(pin.hz).midi : null);
      t.out.push(pout ? noteFromHz(pout.hz).midi : null);
      if (t.inp.length > HISTORY) t.inp.shift();
      if (t.out.length > HISTORY) t.out.shift();
      drawScope();
      c.outA.getFloatFrequencyData(spec);
      const bands = octaveLevels(spec, c.ctx.sampleRate, c.outA.fftSize);
      peaks = peaks.map((p, i) => Math.max(bands[i]!, p - PEAK_FALL));
      drawSpectrum(bands, peaks);
      if (frame++ % UI_EVERY === 0) {
        const inHz = now - held.inAt < HOLD_MS ? held.inHz : null;
        const outHz = now - held.outAt < HOLD_MS ? held.outHz : null;
        setReading({
          inDb: dbfs(rms(a)),
          outDb: dbfs(rms(b)),
          inNote: pin ? noteFromHz(pin.hz) : null,
          outNote: pout ? noteFromHz(pout.hz) : null,
          inHz,
          outHz,
          reductionDb: c.compressor.reduction,
          correction,
          bandsText: SPEC_LABELS.map((l, i) => `${l} Hz ${Math.round(bands[i]! * 100)}%`).join(
            ", ",
          ),
        });
      }
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
  }

  function prep(el: HTMLCanvasElement | null) {
    const g = el?.getContext("2d");
    if (!el || !g) return null;
    const dpr = window.devicePixelRatio || 1;
    const w = el.clientWidth;
    const h = el.clientHeight;
    if (el.width !== Math.round(w * dpr)) {
      el.width = Math.round(w * dpr);
      el.height = Math.round(h * dpr);
    }
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    return { g, w, h };
  }

  function drawScope() {
    const p = prep(scope.current);
    if (!p) return;
    const { g, w, h } = p;
    const y = (m: number) => h - ((m - MIDI_LOW) / (MIDI_HIGH - MIDI_LOW)) * h;
    g.font = "10px ui-monospace, monospace";
    for (let m = MIDI_LOW; m <= MIDI_HIGH; m++) {
      const isC = m % 12 === 0;
      g.strokeStyle = isC ? "rgba(154,161,178,.35)" : "rgba(154,161,178,.08)";
      g.beginPath();
      g.moveTo(0, y(m));
      g.lineTo(w, y(m));
      g.stroke();
      if (isC) {
        g.fillStyle = "#9aa1b2";
        g.fillText(`C${m / 12 - 1}`, 4, y(m) - 2);
      }
    }
    const plot = (pts: (number | null)[], color: string, width: number) => {
      g.strokeStyle = color;
      g.lineWidth = width;
      g.beginPath();
      let pen = false;
      pts.forEach((m, i) => {
        const x = (i / (HISTORY - 1)) * w;
        if (m === null || m < MIDI_LOW - 2 || m > MIDI_HIGH + 2) {
          pen = false;
          return;
        }
        if (pen) g.lineTo(x, y(m));
        else g.moveTo(x, y(m));
        pen = true;
      });
      g.stroke();
    };
    plot(trace.current.inp, "rgba(200,205,215,.55)", 1.5);
    plot(trace.current.out, "#f3c64d", 2.5);
  }

  function drawSpectrum(bands: number[], peaks: number[]) {
    const p = prep(spectrum.current);
    if (!p) return;
    const { g, w, h } = p;
    const n = bands.length;
    const gap = 3;
    const colW = (w - gap * (n - 1)) / n;
    const cellH = (h - (LED_ROWS - 1) * 2) / LED_ROWS;
    for (let col = 0; col < n; col++) {
      const lit = litLeds(bands[col]!);
      const peak = litLeds(peaks[col]!);
      for (let row = 0; row < LED_ROWS; row++) {
        const f = row / LED_ROWS;
        const on = row < lit || (peak > 0 && row === peak - 1);
        g.fillStyle = on
          ? f >= 0.8
            ? "#ff6b6b"
            : f >= 0.55
              ? "#ffc857"
              : "#3ddc97"
          : "rgba(50,55,68,.55)";
        g.fillRect(col * (colW + gap), h - (row + 1) * (cellH + 2) + 2, colW, cellH);
      }
    }
    // The EQ's real frequency response (gold), ±12 dB across the height.
    const r = curve.current;
    if (r) {
      g.strokeStyle = "#f3c64d";
      g.lineWidth = 2;
      g.shadowColor = "rgba(255,206,84,.7)";
      g.shadowBlur = 6;
      g.beginPath();
      for (let i = 0; i < r.length; i++) {
        const x = (i / (r.length - 1)) * w;
        const yy =
          h / 2 -
          (Math.max(-EQ_RANGE_DB, Math.min(EQ_RANGE_DB, r[i]!)) / EQ_RANGE_DB) * (h / 2 - 4);
        if (i) g.lineTo(x, yy);
        else g.moveTo(x, yy);
      }
      g.stroke();
      g.shadowBlur = 0;
    }
  }

  // ---------------------------------------------------------------- templates
  function applyTemplate(id: string) {
    const tpl = templates.find((x) => x.id === id);
    if (!tpl) return;
    setTemplateId(id);
    setS(structuredClone(tpl.settings));
  }
  const [saveName, setSaveName] = useState("");
  const [tplMsg, setTplMsg] = useState<string | null>(null);
  function saveTemplate() {
    const name = saveName.trim().slice(0, 40);
    if (!name) return;
    if (custom.length >= MAX_CUSTOM) {
      setTplMsg(`At most ${MAX_CUSTOM} saved templates.`);
      return;
    }
    const tpl: VoiceTemplate = {
      id: `custom-${Date.now()}`,
      name,
      description: "Saved in this browser",
      builtIn: false,
      settings: structuredClone(s),
    };
    const next = [...custom, tpl];
    if (!saveCustom(next)) {
      setTplMsg("This browser blocked saving (storage unavailable).");
      return;
    }
    setTemplateId(tpl.id);
    setSaveName("");
    setTplMsg(`Saved “${name}” in this browser.`);
  }
  function deleteTemplate() {
    if (!current || current.builtIn) return;
    const next = custom.filter((x) => x.id !== current.id);
    saveCustom(next);
    setTemplateId("natural");
    setTplMsg(`Deleted “${current.name}”.`);
  }

  const set = <K extends keyof VoiceSettings>(k: K, v: VoiceSettings[K]) =>
    setS((p) => ({ ...p, [k]: v }));
  const setCharacter = (v: Partial<VoiceSettings["character"]>) =>
    setS((p) => ({ ...p, character: { ...p.character, ...v } }));
  const setEffects = (v: Partial<VoiceSettings["effects"]>) =>
    setS((p) => ({ ...p, effects: { ...p.effects, ...v } }));
  const note = reading?.outNote ?? reading?.inNote ?? null;
  const cents = note?.cents ?? null;
  const at = s.autotune;
  const rack = useFitToViewport();
  const fmtClock = (ms: number) =>
    `${Math.floor(ms / 60_000)}:${String(Math.floor((ms % 60_000) / 1000)).padStart(2, "0")}`;

  return (
    // One screen on desktop: separate modules in a full-width rack, each its own panel
    // (hide, collapse or reorder from its ⋯ menu). Phones and tablets stack them.
    <section
      ref={rack}
      aria-label="Voice Lab"
      style={DEVICE_SKIN}
      className="flex flex-col gap-3 text-[var(--dev-text)]"
    >
      <div className={ROW}>
        {/* Session: microphone, monitor, status lamps and templates */}
        <Module
          title="Session"
          className={W[7]}
          actions={
            <div className="flex flex-wrap items-center gap-3">
              <Lamp on={live} label={live ? "Mic live" : "Mic off"} />
              <Lamp on={live && monitor} label="Monitor" tone="warn" />
              <Lamp on={live && at.on} label="Auto-tune" />
              <Lamp on={!!recorder.recording} label="Rec" tone="bad" />
            </div>
          }
        >
          <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
            <div className="flex flex-wrap items-center gap-2">
              {live ? (
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<MicOff size={14} />}
                  onClick={stop}
                >
                  Stop microphone
                </Button>
              ) : (
                <Button size="sm" leadingIcon={<Mic size={14} />} loading={busy} onClick={start}>
                  Start microphone
                </Button>
              )}
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<Headphones size={14} />}
                aria-pressed={monitor}
                disabledReason={live ? undefined : "Start the microphone first."}
                onClick={() => setMonitor((m) => !m)}
              >
                {monitor ? "Monitor on" : "Monitor off"}
              </Button>
            </div>
            <span aria-hidden="true" className="hidden h-8 w-px bg-[var(--dev-border)] xl:block" />
            <DevSelect
              label="Template"
              value={templateId}
              onChange={applyTemplate}
              groups={[
                {
                  label: "Built-in",
                  options: BUILT_IN_TEMPLATES.map((x) => ({ value: x.id, label: x.name })),
                },
                ...(custom.length
                  ? [
                      {
                        label: "Saved in this browser",
                        options: custom.map((x) => ({ value: x.id, label: x.name })),
                      },
                    ]
                  : []),
              ]}
            />
            <label className="flex flex-col gap-1 text-[10px] font-semibold tracking-[0.16em] uppercase">
              New template name
              <input
                value={saveName}
                maxLength={40}
                onChange={(e) => setSaveName(e.target.value)}
                className="h-8 w-44 rounded-[6px] border border-[var(--dev-border)] bg-[var(--dev-face)] px-2 text-xs tracking-normal text-[var(--dev-text)] normal-case"
              />
            </label>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Save size={14} />}
              onClick={saveTemplate}
              disabledReason={saveName.trim() ? undefined : "Enter a name."}
            >
              Save as template
            </Button>
            {current && !current.builtIn ? (
              <Button
                size="sm"
                variant="ghost"
                leadingIcon={<Trash2 size={14} />}
                onClick={deleteTemplate}
              >
                Delete template
              </Button>
            ) : null}
            <span className="min-w-0 flex-1 pb-2 text-[11px] text-[var(--dev-muted)]">
              {current ? current.description : ""}
              {modified ? " · modified" : ""}
              {tplMsg ? (
                <span role="status" className="ml-2">
                  {tplMsg}
                </span>
              ) : null}
            </span>
          </div>
          <p className="mt-2 text-[11px] text-[var(--dev-muted)]">
            Use headphones when monitoring, or the speakers will feed back into the mic.
          </p>
          {error ? (
            <div className="mt-2">
              <FormAlert tone="error">{error}</FormAlert>
            </div>
          ) : null}
        </Module>

        {/* Recorder */}
        <Module
          title="Recorder"
          className={W[5]}
          note={`Takes stay in this tab only (up to ${MAX_TAKES}, 5 min each), never uploaded. Download to keep them.`}
        >
          <div className="flex flex-col gap-2">
            <div className="flex shrink-0 flex-wrap items-end gap-3">
              <DevSelect
                label="Record"
                value={recSource}
                onChange={(v) => setRecSource(v as Take["source"])}
                groups={[
                  {
                    label: "Source",
                    options: [
                      { value: "processed", label: "Processed voice" },
                      { value: "original", label: "Original mic" },
                    ],
                  },
                ]}
                disabled={!!recorder.recording}
              />
              {recorder.recording ? (
                <Button
                  size="sm"
                  variant="danger"
                  leadingIcon={<Square size={14} />}
                  onClick={recorder.stop}
                >
                  Stop recording
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<Circle size={14} className="fill-current text-red-500" />}
                  disabledReason={live ? undefined : "Start the microphone first."}
                  onClick={() => {
                    const c = chain.current;
                    if (c)
                      recorder.start(
                        (recSource === "processed" ? c.processed : c.original).stream,
                        recSource,
                      );
                  }}
                >
                  Record
                </Button>
              )}
              <span
                className="pb-1 font-mono text-sm text-[var(--dev-readout)]"
                role="timer"
                aria-label="Recording time"
              >
                {recorder.recording ? `● ${fmtClock(recorder.elapsedMs)}` : "—"}
              </span>
            </div>
            <div className="min-w-0 flex-1">
              {recorder.error ? (
                <p className="mb-2 text-[11px] text-[var(--dev-bad)]">{recorder.error}</p>
              ) : null}
              {recorder.takes.length ? (
                // Several takes scroll inside the recorder panel; the page itself does not grow.
                <ul className="flex flex-col gap-2" aria-label="Recordings">
                  {recorder.takes.map((tk) => (
                    <li
                      key={tk.id}
                      className="flex flex-wrap items-center gap-3 rounded-[8px] border border-[var(--dev-border)] bg-[var(--dev-well)] px-3 py-1.5"
                    >
                      <span className="w-16 text-xs font-semibold">{tk.name}</span>
                      <span className="w-28 text-[11px] text-[var(--dev-muted)]">
                        {fmtClock(tk.durationMs)} ·{" "}
                        {tk.source === "processed" ? "processed" : "original"}
                      </span>
                      <audio
                        controls
                        src={tk.url}
                        className="h-8 min-w-0 flex-1"
                        aria-label={`Play ${tk.name}`}
                      />
                      <a
                        href={tk.url}
                        download={`voice-lab-${tk.name.toLowerCase().replace(/\s+/g, "-")}.${extFor(tk.mime)}`}
                        className="inline-flex items-center gap-1 text-xs text-[var(--dev-readout)] underline"
                      >
                        <Download size={12} aria-hidden /> Download
                      </a>
                      <button
                        type="button"
                        onClick={() => recorder.remove(tk.id)}
                        className="inline-flex items-center gap-1 text-xs text-[var(--dev-muted)] underline"
                      >
                        <Trash2 size={12} aria-hidden /> Delete
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[11px] text-[var(--dev-muted)]">No recordings yet.</p>
              )}
            </div>
          </div>
        </Module>
      </div>
      <div className={`${ROW} min-[1600px]:min-h-0 min-[1600px]:flex-[1_1_0%]`}>
        {/* Pitch scope */}
        <Module
          title="Pitch"
          className={W[4]}
          actions={
            <span className="flex gap-3 text-[11px] font-normal">
              <span className="flex items-center gap-1">
                <span
                  className="inline-block h-0.5 w-4 bg-[rgba(200,205,215,.7)]"
                  aria-hidden="true"
                />
                input
              </span>
              <span className="flex items-center gap-1">
                <span className="inline-block h-0.5 w-4 bg-[var(--dev-gold)]" aria-hidden="true" />
                output
              </span>
            </span>
          }
        >
          <DeviceWell className="flex flex-col justify-center p-2">
            <canvas
              ref={scope}
              className="block h-32 w-full"
              role="img"
              aria-label={
                note
                  ? `Pitch trace. Current note ${note.name}${note.octave}, ${cents} cents.`
                  : "Pitch trace. No voiced signal."
              }
            />
            <div className="mt-2 flex flex-wrap items-center justify-center gap-4 px-2 pb-1">
              <span className="w-16 text-right font-mono text-2xl font-bold" aria-live="off">
                {note ? `${note.name}${note.octave}` : "—"}
              </span>
              <div className="relative h-6 w-56 max-w-full" aria-hidden="true">
                <div className="absolute inset-x-0 top-1/2 h-px bg-[var(--dev-track)]" />
                {[-50, -25, 0, 25, 50].map((c) => (
                  <span
                    key={c}
                    className="absolute top-1 h-4 w-px bg-[var(--dev-tick)]"
                    style={{ left: `${50 + c}%` }}
                  />
                ))}
                {cents !== null ? (
                  <span
                    className="absolute top-0 h-6 w-1 -translate-x-1/2 rounded-full"
                    style={{
                      left: `${50 + cents}%`,
                      background: Math.abs(cents) <= 10 ? "var(--dev-ok)" : "var(--dev-warn)",
                      boxShadow: "0 0 6px currentColor",
                    }}
                  />
                ) : null}
              </div>
              <span className="w-16 font-mono text-sm text-[var(--dev-readout)]">
                {cents === null ? "—" : `${cents > 0 ? "+" : ""}${cents}c`}
              </span>
            </div>
          </DeviceWell>
        </Module>

        {/* Core */}
        <Module title="Core" className={W[3]}>
          <div className="flex h-full flex-wrap items-center justify-around gap-3">
            <Knob
              label="Input"
              value={gainDb}
              min={-24}
              max={24}
              defaultValue={0}
              bipolar
              size={64}
              onChange={setGainDb}
              format={fmtDb}
              minLabel="−24"
              maxLabel="+24"
            />
            <Knob
              label="Pitch"
              value={s.pitch}
              min={-12}
              max={12}
              defaultValue={0}
              bipolar
              size={92}
              onChange={(v) => set("pitch", v)}
              format={fmtSt}
              minLabel="Lower"
              maxLabel="Higher"
              hint="Semitones. Changes pitch, not speed."
            />
            <Knob
              label="Volume"
              value={volumeDb}
              min={-60}
              max={6}
              defaultValue={-6}
              size={64}
              onChange={setVolumeDb}
              format={(v) => (v <= -60 ? "Off" : fmtDb(v))}
              minLabel="Off"
              maxLabel="+6"
            />
          </div>
        </Module>

        {/* Levels */}
        <Module title="Character" className={W[4]}>
          <div className="flex h-full flex-col justify-center gap-2">
            <div className="flex flex-wrap items-start justify-around gap-2">
              <Knob
                label="Soft / Hard"
                value={s.character.tone}
                min={-100}
                max={100}
                step={5}
                defaultValue={0}
                bipolar
                size={64}
                onChange={(v) => setCharacter({ tone: v })}
                format={(v) => (v === 0 ? "Neutral" : v < 0 ? `Soft ${-v}` : `Hard ${v}`)}
                minLabel="Soft"
                maxLabel="Hard"
                hint="Soft rounds off the top; hard adds edge and bite."
              />
              <Knob
                label="Body"
                value={s.character.body}
                min={-100}
                max={100}
                step={5}
                defaultValue={0}
                bipolar
                size={52}
                onChange={(v) => setCharacter({ body: v })}
                format={fmtSigned}
                minLabel="Thin"
                maxLabel="Full"
              />
              <Knob
                label="De-ess"
                value={s.character.deess}
                min={0}
                max={100}
                step={5}
                defaultValue={0}
                size={52}
                onChange={(v) => setCharacter({ deess: v })}
                format={fmtPct}
                minLabel="Off"
                maxLabel="Max"
                hint="Softens sharp “s” sounds."
              />
            </div>
            <Button
              size="sm"
              variant={s.character.phone ? "primary" : "secondary"}
              leadingIcon={<Phone size={14} />}
              aria-pressed={s.character.phone}
              onClick={() => setCharacter({ phone: !s.character.phone })}
            >
              {s.character.phone ? "Phone line on (300–3400 Hz)" : "Phone line off"}
            </Button>
          </div>
        </Module>

        <Module title="Levels" className={W[3]}>
          <div className="flex h-full flex-col justify-center gap-3">
            <LedMeter
              label="Input level"
              level={reading ? meterLevel(reading.inDb) : null}
              valueText={
                reading && Number.isFinite(reading.inDb)
                  ? `${reading.inDb.toFixed(0)} dBFS`
                  : undefined
              }
            />
            <LedMeter
              label="Output level"
              level={reading ? meterLevel(reading.outDb) : null}
              valueText={
                reading && Number.isFinite(reading.outDb)
                  ? `${reading.outDb.toFixed(0)} dBFS`
                  : undefined
              }
            />
            <div className="grid grid-cols-3 gap-2">
              <Readout
                label="Input pitch"
                value={reading?.inHz ? reading.inHz.toFixed(0) : null}
                unit="Hz"
              />
              <Readout
                label="Output pitch"
                value={reading?.outHz ? reading.outHz.toFixed(0) : null}
                unit="Hz"
              />
              <Readout
                label="Sample rate"
                value={sampleRate ? String(sampleRate / 1000) : null}
                unit="kHz"
              />
            </div>
          </div>
        </Module>
      </div>
      <div className={`${ROW} min-[1600px]:min-h-0 min-[1600px]:flex-[1.3_1_0%]`}>
        {/* Equalizer */}
        <Module
          title="Equalizer"
          className={W[5]}
          note="Gold line: the EQ's real response. Lights: the measured output spectrum."
        >
          <div className="flex h-full flex-col gap-2">
            <div className="flex flex-wrap justify-around gap-x-3 gap-y-2">
              {EQ_BANDS.map((b) => (
                <Knob
                  key={b.key}
                  label={b.label}
                  value={s.eq[b.key]}
                  min={-EQ_RANGE_DB}
                  max={EQ_RANGE_DB}
                  defaultValue={0}
                  bipolar
                  size={56}
                  onChange={(v) => setS((p) => ({ ...p, eq: { ...p.eq, [b.key]: v } }))}
                  format={fmtDb}
                  minLabel={b.hz >= 1000 ? `${b.hz / 1000}k` : String(b.hz)}
                  maxLabel="Hz"
                />
              ))}
            </div>
            <DeviceWell className="flex flex-col p-2">
              <div className="mb-1 flex justify-between px-1 text-[10px] font-semibold tracking-[0.16em] uppercase">
                <span>Output equalizer</span>
                <span className="font-mono tracking-normal text-[var(--dev-readout)] normal-case">
                  {live ? "live" : "—"}
                </span>
              </div>
              <canvas
                ref={spectrum}
                className="block h-16 w-full"
                role="img"
                aria-label={
                  reading ? `Output equalizer: ${reading.bandsText}` : "Output equalizer: No signal"
                }
              />
              <div
                className="mt-1 grid px-0.5 text-center font-mono text-[9px] text-[var(--dev-muted)]"
                style={{ gridTemplateColumns: `repeat(${SPEC_LABELS.length}, minmax(0, 1fr))` }}
                aria-hidden="true"
              >
                {SPEC_LABELS.map((l) => (
                  <span key={l}>{l}</span>
                ))}
              </div>
            </DeviceWell>
          </div>
        </Module>

        {/* Dynamics & space */}
        <Module title="Dynamics & space" className={W[3]}>
          <div className="flex h-full flex-col justify-center gap-3">
            <div className="flex flex-wrap items-start justify-around gap-2">
              <Knob
                label="Compression"
                value={s.compression}
                min={0}
                max={100}
                step={5}
                defaultValue={0}
                size={56}
                onChange={(v) => set("compression", v)}
                format={fmtPct}
                minLabel="Off"
                maxLabel="Max"
                hint="Evens out loud and quiet parts."
              />
              <Knob
                label="Warmth"
                value={s.warmth}
                min={0}
                max={100}
                step={5}
                defaultValue={0}
                size={56}
                onChange={(v) => set("warmth", v)}
                format={fmtPct}
                minLabel="Clean"
                maxLabel="Driven"
                hint="Tube-style saturation."
              />
              <Knob
                label="Room"
                value={s.room}
                min={0}
                max={100}
                step={5}
                defaultValue={0}
                size={56}
                onChange={(v) => set("room", v)}
                format={fmtPct}
                minLabel="Dry"
                maxLabel="Hall"
                hint="Reverb mix."
              />
            </div>
            <LedMeter
              label="Gain reduction"
              level={reading && s.compression > 0 ? Math.min(1, -reading.reductionDb / 24) : null}
              valueText={
                reading && s.compression > 0 ? `${reading.reductionDb.toFixed(1)} dB` : "—"
              }
              segments={12}
            />
          </div>
        </Module>

        {/* Effects */}
        <Module title="Effects" className={W[3]}>
          <div className="flex h-full flex-wrap items-center justify-around gap-2">
            <Knob
              label="Double"
              value={s.effects.double}
              min={0}
              max={100}
              step={5}
              defaultValue={0}
              size={56}
              onChange={(v) => setEffects({ double: v })}
              format={fmtPct}
              minLabel="Off"
              maxLabel="Choir"
              hint="Adds detuned copies: sounds like several voices."
            />
            <Knob
              label="Echo"
              value={s.effects.echo}
              min={0}
              max={100}
              step={5}
              defaultValue={0}
              size={56}
              onChange={(v) => setEffects({ echo: v })}
              format={fmtPct}
              minLabel="Off"
              maxLabel="Max"
            />
            <Knob
              label="Echo time"
              value={s.effects.echoMs}
              min={60}
              max={900}
              step={20}
              defaultValue={280}
              size={48}
              onChange={(v) => setEffects({ echoMs: v })}
              format={(v) => `${v} ms`}
              minLabel="60"
              maxLabel="900"
            />
          </div>
        </Module>

        {/* Auto-tune */}
        <Module
          title="Auto-tune"
          className={W[3]}
          note="Snaps your pitch to the nearest note of the key, measured from your live voice."
        >
          <div className="grid h-full grid-cols-2 content-center items-end gap-x-3 gap-y-2">
            <Button
              size="sm"
              className="col-span-2"
              variant={at.on ? "primary" : "secondary"}
              leadingIcon={<Wand2 size={14} />}
              aria-pressed={at.on}
              onClick={() => set("autotune", { ...at, on: !at.on })}
            >
              {at.on ? "Auto-tune on" : "Auto-tune off"}
            </Button>
            <DevSelect
              label="Key"
              value={String(at.key)}
              onChange={(v) => set("autotune", { ...at, key: Number(v) })}
              groups={[
                { label: "Key", options: KEYS.map((k, i) => ({ value: String(i), label: k })) },
              ]}
            />
            <DevSelect
              label="Scale"
              value={at.scale}
              onChange={(v) => set("autotune", { ...at, scale: v as ScaleKey })}
              groups={[
                {
                  label: "Scale",
                  options: Object.entries(SCALES).map(([k, v]) => ({ value: k, label: v.label })),
                },
              ]}
            />
            <div className="flex justify-center">
              <Knob
                label="Retune speed"
                value={at.speed}
                min={0}
                max={100}
                step={5}
                defaultValue={40}
                size={52}
                onChange={(v) => set("autotune", { ...at, speed: v })}
                format={(v) => (v === 0 ? "Instant" : `${v}`)}
                minLabel="Hard"
                maxLabel="Natural"
              />
            </div>
            <Readout
              label="Correction"
              value={
                live && at.on && reading
                  ? `${reading.correction >= 0 ? "+" : ""}${Math.round(reading.correction * 100)}`
                  : null
              }
              unit="cents"
            />
          </div>
        </Module>
      </div>
    </section>
  );
}

/**
 * Rows are flex lines: modules share a row by weight, so hiding one lets its neighbours
 * grow into the space (no holes). Below 1600px rows wrap two per line, then stack on phones.
 */
const ROW = "flex flex-col gap-3 md:flex-row md:max-[1599px]:flex-wrap";
const W: Record<number, string> = {
  3: "md:max-[1599px]:basis-[calc(50%-0.375rem)] md:max-[1599px]:grow min-[1600px]:basis-0 min-[1600px]:grow-[3]",
  4: "md:max-[1599px]:basis-[calc(50%-0.375rem)] md:max-[1599px]:grow min-[1600px]:basis-0 min-[1600px]:grow-[4]",
  5: "md:max-[1599px]:basis-[calc(50%-0.375rem)] md:max-[1599px]:grow min-[1600px]:basis-0 min-[1600px]:grow-[5]",
  6: "md:max-[1599px]:basis-[calc(50%-0.375rem)] md:max-[1599px]:grow min-[1600px]:basis-0 min-[1600px]:grow-[6]",
  7: "md:max-[1599px]:basis-[calc(50%-0.375rem)] md:max-[1599px]:grow min-[1600px]:basis-0 min-[1600px]:grow-[7]",
};

/**
 * Desktop: the rack takes exactly the space left below it in the window, so the whole lab
 * is on one screen. Modules scroll inside only if the window is very short.
 */
function useFitToViewport() {
  // Callback ref with cleanup (React 19): set up when the rack mounts, undone on unmount.
  return useCallback((el: HTMLElement | null) => {
    if (!el) return;
    const mq = window.matchMedia(`(min-width: ${FIT_MIN_PX}px)`);
    const main = document.getElementById("main");
    const bottom = main ? parseFloat(getComputedStyle(main).paddingBottom) || 0 : 0;
    const fit = () => {
      if (!mq.matches) {
        el.style.height = "";
        return;
      }
      const top = el.getBoundingClientRect().top + window.scrollY;
      el.style.height = `${Math.max(MIN_RACK_PX, Math.floor(window.innerHeight - top - bottom))}px`;
    };
    fit();
    window.addEventListener("resize", fit);
    mq.addEventListener("change", fit);
    // Things above the rack (e.g. the hidden-panels bar) move it; refit when they do.
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(fit);
    if (main && ro) ro.observe(main);
    return () => {
      window.removeEventListener("resize", fit);
      mq.removeEventListener("change", fit);
      ro?.disconnect();
      el.style.height = "";
    };
  }, []);
}

const MIN_RACK_PX = 600;
/** Wide screens get the one-screen rack; narrower ones wrap modules and scroll the page. */
const FIT_MIN_PX = 1600;

/** One Voice Lab module: a device-skinned panel the user can hide, collapse or reorder. */
function Module({
  title,
  note,
  actions,
  className,
  children,
}: {
  title: string;
  note?: string;
  actions?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Panel
      title={title}
      headingLevel="h3"
      actions={actions}
      style={DEVICE_SKIN}
      className={`text-[var(--dev-text)] ${className ?? ""}`}
      bodyClassName="flex min-h-0 flex-col overflow-y-auto p-3 text-[var(--dev-text)]"
    >
      {note ? <p className="mb-2 text-[10.5px] text-[var(--dev-muted)]">{note}</p> : null}
      <div className="min-h-0 flex-1">{children}</div>
    </Panel>
  );
}

function DevSelect({
  label,
  value,
  onChange,
  groups,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  groups: { label: string; options: { value: string; label: string }[] }[];
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-[10px] font-semibold tracking-[0.16em] uppercase">
        {label}
      </label>
      <select
        id={id}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 rounded-[6px] border border-[var(--dev-border)] bg-[var(--dev-face)] px-2 text-xs text-[var(--dev-text)] disabled:opacity-50"
      >
        {groups.length === 1
          ? groups[0]!.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))
          : groups.map((g) => (
              <optgroup key={g.label} label={g.label}>
                {g.options.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </optgroup>
            ))}
      </select>
    </div>
  );
}
