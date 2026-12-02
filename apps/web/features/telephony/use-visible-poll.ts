"use client";

import { useEffect, useRef } from "react";

/**
 * Re-runs `refresh` every `intervalMs` while the tab is visible, and once immediately
 * when the tab becomes visible again (ADR-603: polling is Phase 6's realtime
 * delivery). Every refresh is a normal authenticated, tenant-scoped API call.
 * `intervalMs: null` pauses polling.
 */
export function useVisiblePoll(refresh: () => void, intervalMs: number | null) {
  const fn = useRef(refresh);
  useEffect(() => {
    fn.current = refresh;
  }, [refresh]);

  useEffect(() => {
    if (intervalMs == null) return;
    let id: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (id == null) id = setInterval(() => fn.current(), intervalMs);
    };
    const stop = () => {
      if (id != null) clearInterval(id);
      id = null;
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        fn.current();
        start();
      } else stop();
    };
    if (document.visibilityState !== "hidden") start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [intervalMs]);
}
