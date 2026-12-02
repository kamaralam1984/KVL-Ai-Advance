import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export interface PanelProps extends Omit<HTMLAttributes<HTMLElement>, "title"> {
  title?: ReactNode;
  icon?: ReactNode;
  /** Right side of the header: badges, filters, actions. */
  actions?: ReactNode;
  /** Kept for existing callers; every panel now uses the metal plate. */
  surface?: "panel" | "shell";
  bodyClassName?: string;
  headingLevel?: "h2" | "h3";
  /** Polished metal plate finish (owner reference panels). */
  finish?: "gold" | "chrome" | "blue" | "maroon" | "silver";
}

/** Primary content container: a polished metal plate (gold unless another finish is given). */
export function Panel({
  title,
  icon,
  actions,
  className,
  bodyClassName,
  headingLevel: H = "h2",
  finish = "gold",
  children,
  surface: _surface,
  ...rest
}: PanelProps) {
  return (
    <section
      className={cn(
        "kvl-metal flex min-w-0 flex-col",
        finish !== "gold" && `kvl-metal-${finish}`,
        className,
      )}
      data-finish={finish}
      {...rest}
    >
      {title ? (
        <header className="kvl-metal-head flex items-center justify-between gap-3">
          <H className="kvl-metal-tab flex min-w-0 items-center gap-2">
            {icon ? <span aria-hidden="true">{icon}</span> : null}
            <span className="truncate">{title}</span>
          </H>
          {actions ? (
            <div className="kvl-metal-actions flex shrink-0 items-center gap-2 text-panel-text">
              {actions}
            </div>
          ) : null}
        </header>
      ) : null}
      <div className={cn("kvl-metal-screen flex-1 p-4 text-panel-text", bodyClassName)}>
        {children}
      </div>
    </section>
  );
}

/** Lightweight bordered box for nested groupings. */
export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-4 shadow-[inset_0_1px_0_rgba(255,255,255,.07),0_1px_3px_rgba(0,0,0,.5)]",
        className,
      )}
      {...rest}
    />
  );
}
