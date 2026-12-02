"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { api as defaultApi, ApiError, type SystemApi } from "@/lib/api/client";
import type { HealthResponse, ReadinessResponse, VersionResponse } from "@/lib/api/contracts";

export type SystemState = "checking" | "online" | "degraded" | "offline";

export interface SystemEvent {
  id: number;
  at: Date;
  level: "success" | "warning" | "error" | "info";
  message: string;
}

export interface SystemStatus {
  state: SystemState;
  health: HealthResponse | null;
  ready: ReadinessResponse | null;
  version: VersionResponse | null;
  error: ApiError | null;
  lastChecked: Date | null;
  refreshing: boolean;
  /** Real, client-observed diagnostics events for this browser session only. */
  events: SystemEvent[];
  refresh: () => void;
}

const SystemStatusContext = createContext<SystemStatus | null>(null);

const STATE_MESSAGES: Record<
  Exclude<SystemState, "checking">,
  { level: SystemEvent["level"]; message: string }
> = {
  online: { level: "success", message: "API and database reachable" },
  degraded: { level: "warning", message: "API reachable, database unavailable" },
  offline: { level: "error", message: "API unreachable" },
};

export function SystemStatusProvider({
  children,
  client = defaultApi,
  intervalMs = 30_000,
}: {
  children: ReactNode;
  client?: SystemApi;
  intervalMs?: number;
}) {
  const [state, setState] = useState<SystemState>("checking");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [ready, setReady] = useState<ReadinessResponse | null>(null);
  const [version, setVersion] = useState<VersionResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [events, setEvents] = useState<SystemEvent[]>([]);
  const prevState = useRef<SystemState>("checking");
  const eventId = useRef(1);
  const inflight = useRef<AbortController | null>(null);

  const pushEvent = useCallback((level: SystemEvent["level"], message: string) => {
    setEvents((all) =>
      [{ id: eventId.current++, at: new Date(), level, message }, ...all].slice(0, 8),
    );
  }, []);

  const check = useCallback(
    async (manual: boolean) => {
      inflight.current?.abort();
      const ctrl = new AbortController();
      inflight.current = ctrl;
      setRefreshing(true);
      let next: SystemState;
      try {
        const [h, r, v] = await Promise.all([
          client.health({ signal: ctrl.signal }),
          client.ready({ signal: ctrl.signal }),
          client.version({ signal: ctrl.signal }),
        ]);
        setHealth(h);
        setReady(r);
        setVersion(v);
        setError(null);
        next = r.status === "ready" ? "online" : "degraded";
      } catch (e) {
        if (ctrl.signal.aborted) return;
        setError(e instanceof ApiError ? e : new ApiError("network", "The API is unreachable."));
        setHealth(null);
        setReady(null);
        next = "offline";
      }
      setState(next);
      setLastChecked(new Date());
      setRefreshing(false);
      if (next !== prevState.current || manual) {
        const m = STATE_MESSAGES[next as Exclude<SystemState, "checking">];
        pushEvent(m.level, manual ? `Manual check: ${m.message.toLowerCase()}` : m.message);
      }
      prevState.current = next;
    },
    [client, pushEvent],
  );

  useEffect(() => {
    // Deferred so the first check runs after mount, not synchronously in the effect.
    const first = setTimeout(() => void check(false), 0);
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void check(false);
    }, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") void check(false);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      inflight.current?.abort();
    };
  }, [check, intervalMs]);

  const refresh = useCallback(() => void check(true), [check]);

  const value = useMemo<SystemStatus>(
    () => ({ state, health, ready, version, error, lastChecked, refreshing, events, refresh }),
    [state, health, ready, version, error, lastChecked, refreshing, events, refresh],
  );
  return <SystemStatusContext.Provider value={value}>{children}</SystemStatusContext.Provider>;
}

export function useSystemStatus(): SystemStatus {
  const ctx = useContext(SystemStatusContext);
  if (!ctx) throw new Error("useSystemStatus must be used within <SystemStatusProvider>");
  return ctx;
}

export function formatTime(d: Date): string {
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
