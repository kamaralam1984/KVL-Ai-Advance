import type { ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export interface Column {
  key: string;
  header: string;
  /** Fixed width class, e.g. "w-10". Other columns share the remaining space. */
  width?: string;
  align?: "left" | "right";
  className?: string;
}

/**
 * Table frame with accessible headers. Renders `empty` below the headers when there are
 * no rows, so empty data is explicit rather than a blank grid.
 */
export function TableShell({
  caption,
  columns,
  children,
  empty,
  isEmpty,
}: {
  caption: string;
  columns: Column[];
  children?: ReactNode;
  empty?: ReactNode;
  isEmpty?: boolean;
}) {
  return (
    // Focusable so keyboard users can scroll a wide table (WCAG 2.1.1).
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={caption}>
      {/* A minimum width per column keeps names readable on phones; the region scrolls
          sideways instead of breaking every word onto its own line. */}
      <table
        className="w-full table-fixed border-collapse text-sm"
        style={isEmpty ? undefined : { minWidth: `${Math.max(28, columns.length * 8)}rem` }}
      >
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="kvl-engraved border-b border-panel-border text-left text-xs font-medium text-panel-muted">
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className={cn(
                  "truncate whitespace-nowrap px-2 py-2 text-[11.5px] font-medium",
                  c.align === "right" && "text-right",
                  c.width,
                  c.className,
                )}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        {isEmpty ? null : <tbody>{children}</tbody>}
      </table>
      {/* Outside the table so the message always fits the visible width. */}
      {isEmpty ? <div>{empty}</div> : null}
    </div>
  );
}
