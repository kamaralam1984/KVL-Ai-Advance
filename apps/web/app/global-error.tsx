"use client";

import "./globals.css";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body className="flex min-h-dvh items-center justify-center p-6">
        <div role="alert" className="max-w-md text-center">
          <h1 className="text-xl font-semibold text-shell-text">KVL AI CALL could not start</h1>
          <p className="mt-2 text-sm text-shell-muted">An unexpected application error occurred.</p>
          {error.digest ? (
            <p className="mt-2 font-mono text-xs text-shell-muted">Reference: {error.digest}</p>
          ) : null}
          <button
            type="button"
            onClick={reset}
            className="mt-5 h-9 rounded-md bg-primary px-4 text-sm font-medium text-white"
          >
            Try again
          </button>
        </div>
      </body>
    </html>
  );
}
