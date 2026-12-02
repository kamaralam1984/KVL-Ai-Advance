"use client";

import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

export interface TabItem {
  id: string;
  label: string;
  content: ReactNode;
  disabled?: boolean;
}

/** WAI-ARIA tabs with roving focus (Arrow keys, Home, End). Controlled. */
export function Tabs({
  items,
  value,
  onValueChange,
  label,
  surface = "panel",
}: {
  items: TabItem[];
  value: string;
  onValueChange: (id: string) => void;
  label: string;
  /** Background the tab list sits on; picks colours with sufficient contrast. */
  surface?: "panel" | "shell";
}) {
  const shell = surface === "shell";
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const enabled = items.filter((i) => !i.disabled);

  function onKeyDown(e: KeyboardEvent) {
    const idx = enabled.findIndex((i) => i.id === value);
    let next: TabItem | undefined;
    if (e.key === "ArrowRight") next = enabled[(idx + 1) % enabled.length];
    else if (e.key === "ArrowLeft") next = enabled[(idx - 1 + enabled.length) % enabled.length];
    else if (e.key === "Home") next = enabled[0];
    else if (e.key === "End") next = enabled[enabled.length - 1];
    if (next) {
      e.preventDefault();
      onValueChange(next.id);
      refs.current[next.id]?.focus();
    }
  }

  return (
    <div>
      <div
        role="tablist"
        aria-label={label}
        onKeyDown={onKeyDown}
        className={cn(
          "flex gap-1 overflow-x-auto border-b",
          shell ? "border-shell-border" : "border-panel-border",
        )}
      >
        {items.map((t) => {
          const selected = t.id === value;
          return (
            <button
              key={t.id}
              ref={(el) => {
                refs.current[t.id] = el;
              }}
              id={`${base}-tab-${t.id}`}
              role="tab"
              type="button"
              aria-selected={selected}
              aria-controls={`${base}-panel-${t.id}`}
              tabIndex={selected ? 0 : -1}
              disabled={t.disabled}
              onClick={() => onValueChange(t.id)}
              className={cn(
                "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap transition-colors disabled:opacity-50",
                selected
                  ? shell
                    ? "border-secondary text-shell-text"
                    : "border-primary text-primary-ink"
                  : shell
                    ? "border-transparent text-shell-muted hover:enabled:text-shell-text"
                    : "border-transparent text-panel-muted hover:enabled:text-panel-text",
              )}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      {items.map((t) => (
        <div
          key={t.id}
          id={`${base}-panel-${t.id}`}
          role="tabpanel"
          aria-labelledby={`${base}-tab-${t.id}`}
          hidden={t.id !== value}
          tabIndex={0}
          className="pt-4 focus-visible:outline-offset-4"
        >
          {t.id === value ? t.content : null}
        </div>
      ))}
    </div>
  );
}
