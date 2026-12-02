"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Records a MediaStream from the Voice Lab chain with MediaRecorder. Takes live only in
 * this tab's memory (object URLs); they are never uploaded and vanish on reload.
 */
export interface Take {
  id: string;
  name: string;
  url: string;
  mime: string;
  sizeBytes: number;
  durationMs: number;
  source: "processed" | "original";
  at: number;
}

export const MAX_TAKES = 10;
export const MAX_TAKE_MS = 5 * 60_000;

export function pickMime(): string | null {
  if (typeof MediaRecorder === "undefined") return null;
  for (const m of ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm", "audio/mp4"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return null;
}

export function extFor(mime: string): string {
  return mime.includes("ogg") ? "ogg" : mime.includes("mp4") ? "m4a" : "webm";
}

export function useRecorder() {
  const rec = useRef<{
    r: MediaRecorder;
    chunks: Blob[];
    started: number;
    source: Take["source"];
  } | null>(null);
  const [takes, setTakes] = useState<Take[]>([]);
  const [recording, setRecording] = useState<null | { started: number; source: Take["source"] }>(
    null,
  );
  const [now, setNow] = useState(() => Date.now());
  const [error, setError] = useState<string | null>(null);
  const urls = useRef<string[]>([]);

  useEffect(() => {
    if (!recording) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [recording]);

  const stop = useCallback(() => {
    const cur = rec.current;
    if (cur && cur.r.state !== "inactive") cur.r.stop();
  }, []);

  useEffect(() => {
    if (recording && now - recording.started >= MAX_TAKE_MS) stop();
  }, [now, recording, stop]);

  const start = useCallback((stream: MediaStream, source: Take["source"]) => {
    setError(null);
    const mime = pickMime();
    if (!mime) {
      setError("This browser cannot record audio (MediaRecorder unsupported).");
      return;
    }
    const r = new MediaRecorder(stream, { mimeType: mime, audioBitsPerSecond: 128_000 });
    const state = { r, chunks: [] as Blob[], started: Date.now(), source };
    r.ondataavailable = (e) => e.data.size && state.chunks.push(e.data);
    r.onstop = () => {
      const blob = new Blob(state.chunks, { type: mime });
      rec.current = null;
      setRecording(null);
      if (!blob.size) {
        setError("Nothing was recorded.");
        return;
      }
      const url = URL.createObjectURL(blob);
      urls.current.push(url);
      setTakes((list) => {
        const n = list.length ? Number(list[0]!.name.replace(/\D/g, "")) + 1 : 1;
        const take: Take = {
          id: `${state.started}`,
          name: `Take ${n}`,
          url,
          mime,
          sizeBytes: blob.size,
          durationMs: Date.now() - state.started,
          source,
          at: state.started,
        };
        const next = [take, ...list];
        for (const old of next.slice(MAX_TAKES)) URL.revokeObjectURL(old.url);
        return next.slice(0, MAX_TAKES);
      });
    };
    rec.current = state;
    r.start(250);
    setNow(Date.now());
    setRecording({ started: state.started, source });
  }, []);

  const remove = useCallback((id: string) => {
    setTakes((list) => {
      const t = list.find((x) => x.id === id);
      if (t) URL.revokeObjectURL(t.url);
      return list.filter((x) => x.id !== id);
    });
  }, []);

  useEffect(
    () => () => {
      const cur = rec.current;
      if (cur && cur.r.state !== "inactive") cur.r.stop();
      urls.current.forEach((u) => URL.revokeObjectURL(u));
    },
    [],
  );

  return {
    takes,
    recording,
    elapsedMs: recording ? now - recording.started : 0,
    error,
    start,
    stop,
    remove,
  };
}
