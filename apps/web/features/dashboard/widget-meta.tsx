"use client";

import { AlertTriangle } from "lucide-react";

import { formatClock } from "./format";

/** "Updated 10:42" / "Stale · updated 10:30" footer for every live widget. */
export function UpdatedAt({
  at,
  stale,
  surface = "panel",
}: {
  at: Date | null;
  stale?: boolean;
  surface?: "panel" | "shell";
}) {
  if (!at) return null;
  const muted = surface === "panel" ? "text-panel-muted" : "text-shell-muted";
  return (
    <p className={`flex items-center gap-1 text-[11px] ${stale ? "text-warning-ink" : muted}`}>
      {stale ? <AlertTriangle size={11} aria-hidden="true" /> : null}
      {stale ? "Stale · last updated " : "Updated "}
      <time dateTime={at.toISOString()}>{formatClock(at)}</time>
    </p>
  );
}
