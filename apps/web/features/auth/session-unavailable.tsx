"use client";

import { ServerCrash } from "lucide-react";
import { useEffect, useState } from "react";

const RETRY_MS = 5_000;

/**
 * Shown when the API cannot confirm the session (it is down) — never a fake signed-in UI.
 * It checks the API health every few seconds and reloads the same page once the API answers,
 * so the user lands back where they were without clicking.
 */
export function SessionUnavailable() {
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    let stopped = false;
    const timer = window.setInterval(async () => {
      if (document.hidden) return;
      setChecking(true);
      try {
        const res = await fetch("/api/v1/health", { cache: "no-store" });
        if (res.ok && !stopped) window.location.reload();
      } catch {
        /* still down */
      } finally {
        if (!stopped) setChecking(false);
      }
    }, RETRY_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <main className="flex min-h-dvh items-center justify-center px-4">
      <div
        role="alert"
        className="kvl-plate w-full max-w-md rounded-[var(--radius-lg)] p-6 text-center text-panel-text"
      >
        <ServerCrash aria-hidden="true" className="mx-auto mb-3 text-warning" size={28} />
        <h1 className="text-lg font-semibold">Can’t verify your session</h1>
        <p className="mt-2 text-sm text-panel-muted">
          The KVL AI CALL API is not responding, so we can’t confirm you are signed in. Nothing has
          been changed. This page reconnects by itself when the API is back.
        </p>
        <p className="mt-2 text-xs text-panel-muted" aria-live="polite">
          {checking ? "Checking…" : `Checking again every ${RETRY_MS / 1000} seconds.`}
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="kvl-key kvl-key-gold mt-5 inline-flex h-9 items-center rounded-[var(--radius-sm)] px-4 text-sm font-medium"
        >
          Try again now
        </button>
      </div>
    </main>
  );
}
