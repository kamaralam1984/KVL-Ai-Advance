"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { useToast } from "@/components/ui";
import { describeError } from "@/features/auth/schemas";
import { api, type ApiClient } from "@/lib/api/client";
import type { UiPreferences } from "@/lib/api/contracts";
import { DEFAULT_UI_PREFERENCES } from "@/lib/ui-preferences";

type Status = "loading" | "ready" | "error";
type SaveState = "idle" | "pending" | "saving" | "saved" | "error";

interface UiPreferencesValue {
  prefs: UiPreferences;
  status: Status;
  saveState: SaveState;
  /** Optimistic update; saved to the account after a short pause (debounced). */
  update: (fn: (p: UiPreferences) => UiPreferences) => void;
  reset: () => Promise<void>;
  customizeOpen: boolean;
  setCustomizeOpen: (open: boolean) => void;
}

const Ctx = createContext<UiPreferencesValue | null>(null);
const SAVE_DELAY_MS = 600;

/**
 * Per-user shell layout, stored on the account (not in the browser) so it follows the
 * user across devices. Until the stored layout arrives the default layout is shown, so
 * the shell never waits on this request. A failed save rolls back to the last layout the
 * server confirmed and says so — the UI never claims a save that did not happen.
 */
export type UiPreferencesClient = ApiClient["uiPreferences"];

export function UiPreferencesProvider({
  children,
  client = api.uiPreferences,
}: {
  children: ReactNode;
  /** Injectable for tests. */
  client?: UiPreferencesClient;
}) {
  const { notify } = useToast();
  const [prefs, setPrefs] = useState<UiPreferences>(DEFAULT_UI_PREFERENCES);
  const [status, setStatus] = useState<Status>("loading");
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [customizeOpen, setCustomizeOpen] = useState(false);
  const confirmed = useRef<UiPreferences>(DEFAULT_UI_PREFERENCES);
  const latest = useRef<UiPreferences>(DEFAULT_UI_PREFERENCES);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    const ctrl = new AbortController();
    client
      .get({ signal: ctrl.signal })
      .then((r) => {
        confirmed.current = r.preferences;
        // A local edit made while loading wins over the stored layout.
        if (seq.current === 0) {
          latest.current = r.preferences;
          setPrefs(r.preferences);
        }
        setStatus("ready");
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setStatus("error");
      });
    return () => ctrl.abort();
  }, [client]);

  const flush = useCallback(async () => {
    timer.current = null;
    const mine = ++seq.current;
    const body = latest.current;
    setSaveState("saving");
    try {
      const r = await client.save(body);
      confirmed.current = r.preferences;
      if (mine === seq.current) setSaveState("saved");
    } catch (err) {
      if (mine !== seq.current) return; // a newer save is in flight; it decides
      latest.current = confirmed.current;
      setPrefs(confirmed.current);
      setSaveState("error");
      notify({ tone: "error", title: "Layout not saved", description: describeError(err) });
    }
  }, [client, notify]);

  const update = useCallback(
    (fn: (p: UiPreferences) => UiPreferences) => {
      const next = fn(latest.current);
      latest.current = next;
      seq.current += 1;
      setPrefs(next);
      setSaveState("pending");
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => void flush(), SAVE_DELAY_MS);
    },
    [flush],
  );

  // Save a pending change when the tab is hidden or closed.
  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === "hidden" && timer.current) {
        clearTimeout(timer.current);
        void flush();
      }
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [flush]);

  const reset = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const mine = ++seq.current;
    setSaveState("saving");
    try {
      await client.reset();
      if (mine !== seq.current) return;
      confirmed.current = DEFAULT_UI_PREFERENCES;
      latest.current = DEFAULT_UI_PREFERENCES;
      setPrefs(DEFAULT_UI_PREFERENCES);
      setSaveState("saved");
      notify({ tone: "success", title: "Layout reset to default" });
    } catch (err) {
      setSaveState("error");
      notify({ tone: "error", title: "Layout not reset", description: describeError(err) });
    }
  }, [client, notify]);

  const value = useMemo(
    () => ({ prefs, status, saveState, update, reset, customizeOpen, setCustomizeOpen }),
    [prefs, status, saveState, update, reset, customizeOpen],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useUiPreferences(): UiPreferencesValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useUiPreferences must be used inside UiPreferencesProvider");
  return v;
}
