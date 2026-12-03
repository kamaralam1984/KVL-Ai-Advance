"use client";

import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { PanelMenu, usePanelLayout } from "./panel-layout";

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
  /**
   * Stable layout key when the title is not plain text (or changes, e.g. a record name).
   * Titled panels are customizable by default: hide, collapse and reorder per user.
   */
  panelId?: string;
  /** False keeps this panel fixed (no options menu), e.g. a step in a wizard. */
  customizable?: boolean;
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
  panelId,
  customizable = true,
  style,
  ...rest
}: PanelProps) {
  const [layout, setElement] = usePanelLayout(
    customizable && title ? title : null,
    customizable ? panelId : undefined,
  );
  const { hidden, collapsed, order } = layout.state;
  // Hidden panels render nothing; the page's "hidden panels" bar and Customize layout
  // bring them back.
  if (hidden) return null;
  return (
    <section
      ref={setElement}
      className={cn(
        "kvl-metal flex min-w-0 flex-col",
        // Fill the grid/flex cell so neighbouring panels in a row line up (no ragged gaps);
        // a collapsed panel is only its title bar.
        collapsed ? "self-start" : "self-stretch",
        finish !== "gold" && `kvl-metal-${finish}`,
        className,
      )}
      style={order === undefined ? style : { ...style, order }}
      data-finish={finish}
      data-panel-key={layout.key ?? undefined}
      data-collapsed={collapsed || undefined}
      {...rest}
    >
      {title ? (
        <header className="kvl-metal-head flex items-center justify-between gap-3">
          <H className="kvl-metal-tab flex min-w-0 items-center gap-2">
            {icon ? <span aria-hidden="true">{icon}</span> : null}
            <span className="truncate">{title}</span>
          </H>
          {actions || layout.managed ? (
            <div className="kvl-metal-actions flex shrink-0 items-center gap-2 text-panel-text">
              {collapsed ? null : actions}
              <PanelMenu binding={layout} />
            </div>
          ) : null}
        </header>
      ) : null}
      <div
        hidden={collapsed}
        className={cn("kvl-metal-screen flex-1 p-4 text-panel-text", bodyClassName)}
      >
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
