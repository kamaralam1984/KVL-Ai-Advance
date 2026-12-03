"use client";

import type { PanelSize } from "@/lib/api/contracts";
import {
  arrange,
  autoArrangeOrder,
  DASHBOARD_WIDGETS,
  PANEL_SIZES,
  SIZE_SPAN,
} from "@/lib/ui-preferences";
import { cn } from "@/lib/utilities/cn";

import { useUiPreferences } from "./ui-preferences-provider";

/** Width picker for one Control Center widget (S / M / L / Full). */
export function SizePicker({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: PanelSize;
  onChange: (size: PanelSize) => void;
  disabled?: boolean;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={`${label} width`}
      className="flex shrink-0 overflow-hidden rounded-[var(--radius-sm)] border border-shell-border"
    >
      {PANEL_SIZES.map((sz) => (
        <button
          key={sz.id}
          type="button"
          role="radio"
          aria-checked={value === sz.id}
          aria-label={sz.label}
          title={sz.label}
          disabled={disabled}
          onClick={() => onChange(sz.id)}
          className={cn(
            "inline-flex h-11 min-w-9 items-center justify-center px-1.5 text-[11.5px] font-medium",
            "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-gold",
            "disabled:cursor-not-allowed disabled:opacity-40",
            value === sz.id
              ? "bg-accent-gold text-shell-bg"
              : "text-shell-muted hover:bg-shell-elevated hover:text-shell-text",
          )}
        >
          {sz.short}
        </button>
      ))}
    </div>
  );
}

export function widgetSize(sizes: Record<string, PanelSize>, id: string): PanelSize {
  return sizes[id] ?? DASHBOARD_WIDGETS.find((w) => w.id === id)?.size ?? "full";
}

/** Auto-arrange the Control Center: first-fit rows so every row closes full. */
export function useAutoArrangeDashboard() {
  const { prefs, update } = useUiPreferences();
  return () => {
    const ids = DASHBOARD_WIDGETS.map((w) => w.id);
    const { all, visible } = arrange(ids, prefs.dashboard);
    const packed = autoArrangeOrder(
      visible.map((id) => ({ key: id, span: SIZE_SPAN[widgetSize(prefs.dashboard.sizes, id)] })),
      12,
    );
    const hidden = all.filter((id) => !visible.includes(id));
    update((p) => ({ ...p, dashboard: { ...p.dashboard, order: [...packed, ...hidden] } }));
  };
}
