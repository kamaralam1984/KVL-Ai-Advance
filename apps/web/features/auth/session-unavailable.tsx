import { ServerCrash } from "lucide-react";

/** Shown when the API cannot confirm the session (it is down) — never a fake signed-in UI. */
export function SessionUnavailable() {
  return (
    <main className="flex min-h-dvh items-center justify-center px-4">
      <div
        role="alert"
        className="w-full max-w-md rounded-[var(--radius-lg)] border border-shell-border bg-shell-surface p-6 text-center"
      >
        <ServerCrash aria-hidden="true" className="mx-auto mb-3 text-warning" size={28} />
        <h1 className="text-lg font-semibold text-shell-text">Can’t verify your session</h1>
        <p className="mt-2 text-sm text-shell-muted">
          The KVL AI CALL API is not responding, so we can’t confirm you are signed in. Nothing has
          been changed. Try again in a moment.
        </p>
        {/* A plain link forces a full reload, re-running the server-side session check. */}
        <a
          href="/control-center"
          className="mt-5 inline-flex h-9 items-center rounded-[var(--radius-sm)] bg-primary px-4 text-sm font-medium text-white hover:bg-primary-hover"
        >
          Try again
        </a>
      </div>
    </main>
  );
}
