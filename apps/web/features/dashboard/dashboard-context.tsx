"use client";

import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";

import type { DashboardRange } from "@/lib/api/contracts";

interface DashboardContextValue {
  range: DashboardRange;
  setRange: (r: DashboardRange) => void;
  /** Increments on manual refresh; every widget refetches. */
  refreshTick: number;
  refreshAll: () => void;
}

const DashboardContext = createContext<DashboardContextValue | null>(null);
const RANGE_KEY = "kvl.dashboard.range";

function initialRange(): DashboardRange {
  try {
    const v = window.localStorage.getItem(RANGE_KEY);
    if (v === "today" || v === "7d" || v === "30d") return v;
  } catch {
    /* storage unavailable */
  }
  return "today";
}

export function DashboardProvider({ children }: { children: ReactNode }) {
  const [range, setRangeState] = useState<DashboardRange>(() =>
    typeof window === "undefined" ? "today" : initialRange(),
  );
  const [refreshTick, setTick] = useState(0);
  const setRange = useCallback((r: DashboardRange) => {
    setRangeState(r);
    try {
      window.localStorage.setItem(RANGE_KEY, r);
    } catch {
      /* per-viewer convenience only */
    }
  }, []);
  const refreshAll = useCallback(() => setTick((t) => t + 1), []);
  const value = useMemo(
    () => ({ range, setRange, refreshTick, refreshAll }),
    [range, setRange, refreshTick, refreshAll],
  );
  return <DashboardContext.Provider value={value}>{children}</DashboardContext.Provider>;
}

export function useDashboard(): DashboardContextValue {
  const ctx = useContext(DashboardContext);
  if (!ctx) throw new Error("useDashboard must be used inside <DashboardProvider>");
  return ctx;
}
