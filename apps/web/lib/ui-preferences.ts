import type { UiPreferences } from "@/lib/api/contracts";

/**
 * Customizable shell — pure layout rules shared by the sidebar, top bar, Control Center
 * and the Customize panel. Preferences only change presentation: unknown keys are
 * ignored, and items the code adds later appear at their default position, so a stored
 * layout can never hide a new module by accident or break the shell.
 */

export const SIDEBAR_WIDTH = { min: 208, max: 400, default: 264, step: 8 } as const;

export const DEFAULT_UI_PREFERENCES: UiPreferences = {
  version: 1,
  sidebar: { order: [], hidden: [], pinned: [], width: null },
  topnav: { order: [], hidden: [] },
  dashboard: { order: [], hidden: [] },
};

export type DashboardWidgetId =
  | "kpis"
  | "machine"
  | "health"
  | "activity-chart"
  | "activity-feed"
  | "live-calls"
  | "campaigns"
  | "quick-actions";

export interface DashboardWidgetDef {
  id: DashboardWidgetId;
  label: string;
  description: string;
  /** Layout size on wide screens: full row, main column, side column, or a third. */
  size: "full" | "wide" | "side" | "third";
}

/** Default order reproduces the approved Control Center layout. */
export const DASHBOARD_WIDGETS: readonly DashboardWidgetDef[] = [
  {
    id: "kpis",
    label: "Key metrics",
    description: "Members, leads, calls and activity counts.",
    size: "full",
  },
  {
    id: "machine",
    label: "AI Calling Machine",
    description: "Engine readiness and provider status.",
    size: "wide",
  },
  {
    id: "health",
    label: "System health",
    description: "API, database, isolation, TTS and workers.",
    size: "side",
  },
  {
    id: "activity-chart",
    label: "Activity chart",
    description: "Workspace activity and calls over time.",
    size: "wide",
  },
  {
    id: "activity-feed",
    label: "Activity feed",
    description: "Latest workspace events.",
    size: "side",
  },
  {
    id: "live-calls",
    label: "Live calls",
    description: "Calls in progress right now.",
    size: "third",
  },
  {
    id: "campaigns",
    label: "Campaign overview",
    description: "Campaign states at a glance.",
    size: "third",
  },
  {
    id: "quick-actions",
    label: "Quick actions",
    description: "Shortcuts to common tasks.",
    size: "third",
  },
];

/** Applies a stored order/hidden list to the code's default item list. */
export function arrange<K extends string>(
  defaults: readonly K[],
  prefs: { order: readonly string[]; hidden: readonly string[] },
): { visible: K[]; hidden: K[]; all: K[] } {
  const known = new Set<string>(defaults);
  const seen = new Set<string>();
  const ordered: K[] = [];
  for (const key of prefs.order) {
    if (known.has(key) && !seen.has(key)) {
      seen.add(key);
      ordered.push(key as K);
    }
  }
  // New or never-ordered items keep their default slot (inserted after their default predecessor).
  defaults.forEach((key, i) => {
    if (seen.has(key)) return;
    seen.add(key);
    const prev = defaults
      .slice(0, i)
      .reverse()
      .find((k) => ordered.includes(k));
    const at = prev === undefined ? 0 : ordered.indexOf(prev) + 1;
    ordered.splice(at, 0, key);
  });
  const hiddenSet = new Set(prefs.hidden);
  return {
    all: ordered,
    visible: ordered.filter((k) => !hiddenSet.has(k)),
    hidden: ordered.filter((k) => hiddenSet.has(k)),
  };
}

/** Sidebar order with pinned modules first (pinned keeps the user's pin order). */
export function arrangeSidebar<K extends string>(
  defaults: readonly K[],
  prefs: UiPreferences["sidebar"],
): { pinned: K[]; rest: K[]; hidden: K[]; all: K[] } {
  const { all, visible, hidden } = arrange(defaults, prefs);
  const pinSet = new Set(prefs.pinned);
  const pinned = prefs.pinned.filter((k): k is K => visible.includes(k as K));
  return { pinned, rest: visible.filter((k) => !pinSet.has(k)), hidden, all };
}

export function moveItem<T>(list: readonly T[], from: number, to: number): T[] {
  if (from === to || from < 0 || from >= list.length) return [...list];
  const next = [...list];
  const [item] = next.splice(from, 1) as [T];
  next.splice(Math.max(0, Math.min(to, next.length)), 0, item);
  return next;
}

export function toggleIn(list: readonly string[], key: string, on: boolean): string[] {
  const without = list.filter((k) => k !== key);
  return on ? [...without, key] : without;
}

export function clampSidebarWidth(px: number): number {
  const stepped = Math.round(px / SIDEBAR_WIDTH.step) * SIDEBAR_WIDTH.step;
  return Math.min(SIDEBAR_WIDTH.max, Math.max(SIDEBAR_WIDTH.min, stepped));
}
