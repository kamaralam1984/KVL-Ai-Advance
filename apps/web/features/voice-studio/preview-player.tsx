"use client";

import { Pause, Play, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { DeviceStrip, LedMeter } from "@/components/device/device";
import { Button } from "@/components/ui";
import { describeError } from "@/features/auth/schemas";
import { dbfs, meterLevel, rms } from "@/lib/audio/pitch";

export type PlayerState = "idle" | "loading" | "playing" | "paused" | "error";

/**
 * User-triggered audio player (never autoplays on load). `load` fetches audio and
 * returns a Blob; it receives an AbortSignal so Cancel really aborts the request.
 * The output meter is measured from the audio actually playing (Web Audio analyser).
 */
export function PreviewPlayer({
  label,
  load,
  disabledReason,
  note,
  onLoaded,
}: {
  label: string;
  load: (signal: AbortSignal) => Promise<Blob>;
  disabledReason?: string;
  note?: string;
  onLoaded?: () => void;
}) {
  const [state, setState] = useState<PlayerState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState<number | null>(null);
  const [db, setDb] = useState<number | null>(null);
  const [time, setTime] = useState<{ at: number; total: number } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const url = useRef<string | null>(null);
  const raf = useRef<number | null>(null);

  function teardown() {
    abort.current?.abort();
    abort.current = null;
    if (raf.current !== null) cancelAnimationFrame(raf.current);
    raf.current = null;
    audio.current?.pause();
    audio.current = null;
    void ctx.current?.close().catch(() => undefined);
    ctx.current = null;
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = null;
    setLevel(null);
    setDb(null);
  }
  useEffect(() => teardown, []);

  async function play() {
    teardown();
    setError(null);
    setTime(null);
    setState("loading");
    const ac = new AbortController();
    abort.current = ac;
    let blob: Blob;
    try {
      blob = await load(ac.signal);
    } catch (err) {
      if (ac.signal.aborted) {
        setState("idle");
        return;
      }
      setError(describeError(err));
      setState("error");
      return;
    }
    abort.current = null;
    onLoaded?.();
    const src = URL.createObjectURL(blob);
    url.current = src;
    const el = new Audio(src);
    audio.current = el;
    try {
      const context = new AudioContext();
      ctx.current = context;
      const node = context.createMediaElementSource(el);
      const analyser = context.createAnalyser();
      analyser.fftSize = 2048;
      node.connect(analyser);
      analyser.connect(context.destination);
      const buf = new Float32Array(analyser.fftSize);
      const tick = () => {
        analyser.getFloatTimeDomainData(buf);
        const d = dbfs(rms(buf));
        setLevel(meterLevel(d));
        setDb(Number.isFinite(d) ? d : null);
        setTime({ at: el.currentTime, total: Number.isFinite(el.duration) ? el.duration : 0 });
        raf.current = requestAnimationFrame(tick);
      };
      raf.current = requestAnimationFrame(tick);
    } catch {
      // No Web Audio: still play, just without a meter.
    }
    el.onended = () => {
      if (raf.current !== null) cancelAnimationFrame(raf.current);
      raf.current = null;
      setLevel(null);
      setDb(null);
      setState("idle");
    };
    try {
      await el.play();
      setState("playing");
    } catch {
      setError("The browser could not play this audio.");
      setState("error");
    }
  }

  function stop() {
    teardown();
    setState("idle");
  }

  function pauseResume() {
    const el = audio.current;
    if (!el) return;
    if (el.paused) {
      void el.play();
      setState("playing");
    } else {
      el.pause();
      setState("paused");
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {state === "loading" ? (
          <Button size="sm" variant="secondary" leadingIcon={<X size={14} />} onClick={stop}>
            Cancel
          </Button>
        ) : (
          <Button
            size="sm"
            leadingIcon={<Play size={14} />}
            disabledReason={disabledReason}
            onClick={() => void play()}
          >
            {label}
          </Button>
        )}
        {state === "playing" || state === "paused" ? (
          <>
            <Button
              size="sm"
              variant="ghost"
              leadingIcon={state === "playing" ? <Pause size={14} /> : <Play size={14} />}
              onClick={pauseResume}
            >
              {state === "playing" ? "Pause" : "Resume"}
            </Button>
            <Button size="sm" variant="ghost" leadingIcon={<Square size={13} />} onClick={stop}>
              Stop
            </Button>
          </>
        ) : null}
        <span className="text-xs text-panel-muted" role="status" aria-live="polite">
          {state === "loading"
            ? "Generating…"
            : state === "playing"
              ? `Playing ${time ? `${time.at.toFixed(1)} / ${time.total.toFixed(1)} s` : ""}`
              : state === "paused"
                ? "Paused"
                : ""}
        </span>
      </div>
      {state === "playing" || state === "paused" ? (
        <DeviceStrip>
          <LedMeter
            label="Playback level"
            level={level}
            valueText={db === null ? "—" : `${db.toFixed(0)} dBFS`}
          />
        </DeviceStrip>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}
      {note ? <p className="text-xs text-panel-muted">{note}</p> : null}
    </div>
  );
}
