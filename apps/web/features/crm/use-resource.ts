"use client";

import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";

/** One-shot tenant-scoped loader with reload. `key` changes discard stale data. */
export function useResource<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<T>) {
  const { handleAuthError } = useAuth();
  const [state, setState] = useState<{
    key: string | null;
    data: T | null;
    error: string | null;
    loading: boolean;
  }>({ key, data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!key) return;
    const c = new AbortController();
    const id = setTimeout(() => {
      setState((s) =>
        s.key === key ? { ...s, loading: true } : { key, data: null, error: null, loading: true },
      );
      fetcher(c.signal)
        .then((data) => !c.signal.aborted && setState({ key, data, error: null, loading: false }))
        .catch((err: unknown) => {
          if (c.signal.aborted || handleAuthError(err)) return;
          setState((s) => ({ ...s, key, error: describeError(err), loading: false }));
        });
    }, 0);
    return () => {
      clearTimeout(id);
      c.abort();
    };
  }, [key, fetcher, handleAuthError, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const setData = useCallback((data: T) => setState((s) => ({ ...s, data })), []);
  const current = state.key === key ? state : { data: null, error: null, loading: true };
  return { data: current.data, error: current.error, loading: current.loading, reload, setData };
}
