"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";

import { useDashboard } from "./dashboard-context";

export interface Polled<T> {
  data: T | null;
  error: string | null;
  /** Time of the last successful load. */
  updatedAt: Date | null;
  loading: boolean;
  /** Last attempt failed, or data is older than 2.5 polling intervals. */
  stale: boolean;
  reload: () => void;
}

/**
 * Loads a tenant-scoped resource and re-polls it while the tab is visible.
 * - `key` identifies the request (tenant + range…); a new key discards old data,
 *   so values from a previous workspace or range are never shown.
 * - Polling pauses when the tab is hidden and resumes with an immediate refresh.
 * - Manual "refresh all" (dashboard header) triggers every widget.
 * - `fetcher` must be memoised (useCallback) by the caller.
 */
export function usePolled<T>(
  key: string | null,
  fetcher: (signal: AbortSignal) => Promise<T>,
  intervalMs: number | null,
): Polled<T> {
  const { handleAuthError } = useAuth();
  const { refreshTick } = useDashboard();
  const [state, setState] = useState<{
    key: string | null;
    data: T | null;
    error: string | null;
    updatedAt: Date | null;
    loading: boolean;
  }>({
    key,
    data: null,
    error: null,
    updatedAt: null,
    loading: true,
  });
  const [now, setNow] = useState(() => Date.now());
  const controller = useRef<AbortController | null>(null);

  const load = useCallback(() => {
    if (!key) return;
    controller.current?.abort();
    const c = new AbortController();
    controller.current = c;
    setState((s) =>
      s.key === key
        ? { ...s, loading: true }
        : { key, data: null, error: null, updatedAt: null, loading: true },
    );
    fetcher(c.signal)
      .then((data) => {
        if (!c.signal.aborted)
          setState({ key, data, error: null, updatedAt: new Date(), loading: false });
      })
      .catch((err: unknown) => {
        if (c.signal.aborted || handleAuthError(err)) return;
        setState((s) => ({ ...s, key, error: describeError(err), loading: false }));
      });
  }, [key, fetcher, handleAuthError]);

  useEffect(() => {
    const id = setTimeout(load, 0);
    return () => {
      clearTimeout(id);
      controller.current?.abort();
    };
  }, [load, refreshTick]);

  useEffect(() => {
    if (!intervalMs) return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer === null)
        timer = setInterval(() => {
          load();
          setNow(Date.now());
        }, intervalMs);
    };
    const stop = () => {
      if (timer !== null) clearInterval(timer);
      timer = null;
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        load();
        start();
      } else stop();
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [intervalMs, load]);

  const current =
    state.key === key ? state : { data: null, error: null, updatedAt: null, loading: true };
  const age = current.updatedAt ? now - current.updatedAt.getTime() : 0;
  return {
    data: current.data,
    error: current.error,
    updatedAt: current.updatedAt,
    loading: current.loading,
    stale: Boolean(current.data && (current.error || (intervalMs && age > intervalMs * 2.5))),
    reload: load,
  };
}

/** Polling intervals (documented in docs/dashboard/dashboard-refresh-strategy.md). */
export const POLL = {
  overview: 60_000,
  chart: 120_000,
  health: 30_000,
  activity: 60_000,
  liveCalls: 10_000,
  static: null,
} as const;
