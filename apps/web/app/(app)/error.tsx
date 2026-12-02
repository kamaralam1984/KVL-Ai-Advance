"use client";

import { useEffect } from "react";

import { ErrorState, Panel } from "@/components/ui";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Surfaced in the browser console for developers; no sensitive data is shown to users.
    console.error("ui_error_boundary", { digest: error.digest });
  }, [error]);
  return (
    <div className="mx-auto max-w-xl pt-10">
      <Panel>
        <ErrorState
          title="This page failed to load"
          description="An unexpected error occurred while rendering. You can retry; if it keeps happening, report the reference below."
          requestId={error.digest}
          onRetry={reset}
        />
      </Panel>
    </div>
  );
}
