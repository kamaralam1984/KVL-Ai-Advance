"use client";

import Link from "next/link";

import { moduleHref, phaseLabel, type ModuleDef } from "@/lib/navigation";
import { cn } from "@/lib/utilities/cn";

export function NavItem({
  module: m,
  active,
  onNavigate,
  collapsed = false,
}: {
  module: ModuleDef;
  active: boolean;
  onNavigate?: () => void;
  /** Icon-only mode: the label becomes the accessible name plus a hover/focus tooltip. */
  collapsed?: boolean;
}) {
  const Icon = m.icon;
  const planned = m.status === "planned";
  return (
    <Link
      href={moduleHref(m)}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      title={collapsed ? undefined : planned ? `${m.label} — planned (${phaseLabel(m)})` : m.label}
      aria-label={
        collapsed ? (planned ? `${m.label}, planned, ${phaseLabel(m)}` : m.label) : undefined
      }
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-[var(--radius-sm)] px-3 text-[13.5px] transition-colors duration-[var(--duration-fast)]",
        collapsed && "justify-center px-0",
        active
          ? "bg-gradient-to-r from-primary/25 to-primary/5 font-medium text-shell-text"
          : planned
            ? "text-shell-muted hover:bg-shell-elevated hover:text-shell-text"
            : "text-shell-text/90 hover:bg-shell-elevated",
      )}
    >
      {active ? (
        <span
          aria-hidden="true"
          className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-primary"
        />
      ) : null}
      <Icon
        aria-hidden="true"
        size={17}
        strokeWidth={1.8}
        className={cn("shrink-0", active ? "text-secondary" : "opacity-85")}
      />
      {collapsed ? (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute left-full z-[var(--z-tooltip)] ml-2 hidden rounded-[var(--radius-sm)] border border-shell-border bg-shell-elevated px-2 py-1 text-xs whitespace-nowrap text-shell-text shadow-[var(--shadow-overlay)] group-hover:block group-focus-visible:block"
        >
          {m.label}
          {planned ? ` · ${phaseLabel(m)}` : ""}
        </span>
      ) : (
        <span className="min-w-0 flex-1 truncate">{m.label}</span>
      )}
      {planned && !collapsed ? (
        <span className="shrink-0 rounded border border-dashed border-shell-muted/35 px-1 text-[10px] font-medium tracking-wide text-shell-muted/90 tabular">
          {m.phase === null ? "TBD" : `P${m.phase}`}
          <span className="sr-only"> — planned, {phaseLabel(m)}</span>
        </span>
      ) : null}
    </Link>
  );
}
