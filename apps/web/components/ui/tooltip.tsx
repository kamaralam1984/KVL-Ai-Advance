"use client";

import { useId, useState, type ReactElement, cloneElement, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export interface TooltipProps {
  content: ReactNode;
  /** A single focusable element. It receives aria-describedby. */
  children: ReactElement<Record<string, unknown>>;
  side?: "top" | "bottom";
}

/** Hover/focus tooltip. Dismissable with Escape (WCAG 1.4.13). */
export function Tooltip({ content, children, side = "top" }: TooltipProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const trigger = cloneElement(children, { "aria-describedby": id });
  return (
    <span
      className="relative inline-flex"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
      onKeyDown={(e) => {
        if (e.key === "Escape") setOpen(false);
      }}
    >
      {trigger}
      <span
        id={id}
        role="tooltip"
        className={cn(
          "pointer-events-none absolute left-1/2 z-[var(--z-tooltip)] w-max max-w-[min(16rem,calc(100vw-2rem))] -translate-x-1/2 rounded-[var(--radius-sm)]",
          "border border-shell-border bg-shell-elevated px-2.5 py-1.5 text-xs leading-snug text-shell-text shadow-[var(--shadow-overlay)]",
          side === "top" ? "bottom-full mb-2" : "top-full mt-2",
          // Closed tooltips take no space, so they never widen the page on small screens.
          // aria-describedby still reads hidden content.
          open ? "block" : "hidden",
        )}
      >
        {content}
      </span>
    </span>
  );
}
