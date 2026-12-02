"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { api } from "@/lib/api/client";
import type { CcWorkspace } from "@/lib/api/contracts";

/** The browser must renew its presence lease (45 s on the server) well before it lapses. */
export const HEARTBEAT_MS = 15_000;
/** Event feed polling interval (cursor-based; a changed cursor reloads the workspace). */
export const EVENTS_MS = 2_000;
/** A workspace snapshot older than this is shown as stale, never as live. */
export const STALE_MS = 10_000;

export function useCallCenterApi() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const cc = useMemo(() => (tid ? api.callCenter(tid) : null), [tid]);
  return {
    tid,
    cc,
    can: {
      workspace: canTenant("callcenter.workspace.view"),
      presence: canTenant("callcenter.presence.manage"),
      inbound: canTenant("callcenter.call.inbound.handle"),
      outbound: canTenant("callcenter.call.outbound.initiate"),
      transfer: canTenant("callcenter.call.transfer"),
      hold: canTenant("callcenter.call.hold"),
      monitor: canTenant("callcenter.call.monitor"),
      whisper: canTenant("callcenter.call.whisper"),
      barge: canTenant("callcenter.call.barge"),
      recordingView: canTenant("callcenter.call.recording.view"),
      recordingDownload: canTenant("callcenter.call.recording.download"),
      supervisor: canTenant("callcenter.team.view"),
      teamManage: canTenant("callcenter.team.manage"),
      queueManage: canTenant("callcenter.queue.manage"),
      routing: canTenant("callcenter.routing.manage"),
      dispositions: canTenant("callcenter.disposition.manage"),
      reports: canTenant("callcenter.reports.view"),
      settings: canTenant("callcenter.settings.manage"),
    },
  };
}

function newSessionId(): string {
  const c = globalThis.crypto;
  return c && "randomUUID" in c
    ? c.randomUUID().replace(/-/g, "")
    : `s${Date.now()}${Math.random().toString(36).slice(2)}`;
}

/**
 * Agent workspace state: heartbeat lease, event-feed polling and the workspace snapshot.
 * Everything shown comes from the server; `fetchedAt` drives the freshness indicator.
 */
export function useWorkspace() {
  const { cc } = useCallCenterApi();
  const { handleAuthError } = useAuth();
  const [sessionId] = useState(newSessionId);
  const [data, setData] = useState<CcWorkspace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [replaced, setReplaced] = useState(false);
  const cursor = useRef(0);
  const loading = useRef(false);

  const reload = useCallback(async () => {
    if (!cc || loading.current) return;
    loading.current = true;
    try {
      const w = await cc.workspace();
      cursor.current = Math.max(cursor.current, w.cursor);
      setData(w);
      setError(null);
      setFetchedAt(Date.now());
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    } finally {
      loading.current = false;
    }
  }, [cc, handleAuthError]);

  // Heartbeat: keeps this tab's lease (and so "available") alive.
  useEffect(() => {
    if (!cc) return;
    let stop = false;
    const beat = () => {
      cc.heartbeat(sessionId)
        .then(() => !stop && setReplaced(false))
        .catch((err: unknown) => {
          if (!stop && !handleAuthError(err)) setError(describeError(err));
        });
    };
    beat();
    const id = setInterval(beat, HEARTBEAT_MS);
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [cc, sessionId, handleAuthError]);

  // Event feed → reload on change.
  useEffect(() => {
    if (!cc) return;
    const first = setTimeout(() => void reload(), 0);
    let busy = false;
    const id = setInterval(() => {
      if (busy) return;
      busy = true;
      cc.events(cursor.current)
        .then((res) => {
          if (res.events.length) {
            cursor.current = res.cursor;
            if (res.events.some((e) => e.type === "agent.presence.session_replaced"))
              setReplaced(true);
            void reload();
          } else {
            setFetchedAt(Date.now());
          }
        })
        .catch(() => undefined)
        .finally(() => {
          busy = false;
        });
    }, EVENTS_MS);
    // Offers expire on a timer: refresh at least every 10 s even without events.
    const slow = setInterval(() => void reload(), 10_000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
      clearInterval(slow);
    };
  }, [cc, reload]);

  return { cc, data, error, fetchedAt, reload, sessionId, replaced, setData };
}

export function fmtSeconds(s: number | null | undefined): string {
  if (s == null) return "—";
  const v = Math.max(0, Math.round(s));
  if (v < 60) return `${v}s`;
  const m = Math.floor(v / 60);
  if (m < 60) return `${m}m ${String(v % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

export const STATUS_LABEL: Record<string, string> = {
  available: "Available",
  busy: "Busy",
  break: "On break",
  training: "Training",
  meeting: "Meeting",
  do_not_disturb: "Do not disturb",
  offline: "Offline",
  on_call: "On a call",
  wrap_up: "Wrap-up",
};

export const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | undefined> = {
  available: "ok",
  on_call: "warn",
  wrap_up: "warn",
  busy: "bad",
  do_not_disturb: "bad",
};

export const MANUAL_STATUSES = [
  "available",
  "busy",
  "break",
  "training",
  "meeting",
  "do_not_disturb",
  "offline",
] as const;

/**
 * `useResource` with an inline fetcher: the latest fetcher is kept in a ref so the
 * loader stays stable (it re-runs only when `key` changes or on reload()).
 */
export function useCcResource<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<T>) {
  const ref = useRef(fetcher);
  useEffect(() => {
    ref.current = fetcher;
  });
  const stable = useCallback((signal: AbortSignal) => ref.current(signal), []);
  return useResource(key, stable);
}
