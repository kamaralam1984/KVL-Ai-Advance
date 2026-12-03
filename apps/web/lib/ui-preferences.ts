import type { PagePrefs, PanelSize, UiPreferences } from "@/lib/api/contracts";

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
  dashboard: { order: [], hidden: [], sizes: {} },
  pages: {},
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
  /** Default width on wide screens (12-column grid); users can change it. */
  size: PanelSize;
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
    size: "third",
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
    size: "third",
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

// ---------------------------------------------------------------------------
// Panel grid: widths, gap-free row packing and auto-arrange (Control Center).
// ---------------------------------------------------------------------------

export const PANEL_SIZES: readonly { id: PanelSize; label: string; short: string }[] = [
  { id: "third", label: "Small (one third)", short: "S" },
  { id: "half", label: "Medium (half)", short: "M" },
  { id: "wide", label: "Large (two thirds)", short: "L" },
  { id: "full", label: "Full width", short: "Full" },
];

/** Columns a size takes on the 12-column (≥1280px) grid. */
export const SIZE_SPAN: Record<PanelSize, number> = { third: 4, half: 6, wide: 8, full: 12 };

export interface PackedItem<K extends string> {
  key: K;
  /** Final column span; the row's spare columns are given to its last item. */
  span: number;
  row: number;
}

/**
 * Packs items into rows of `cols` columns in the given order. When the next item does
 * not fit, the row closes and its last item grows to fill the spare columns, so every
 * row is exactly full: no empty cells, whatever the user hides or resizes.
 */
export function packRows<K extends string>(
  items: readonly { key: K; span: number }[],
  cols: number,
): PackedItem<K>[] {
  const out: PackedItem<K>[] = [];
  let row = 0;
  let used = 0;
  const close = () => {
    const last = out[out.length - 1];
    if (last && used > 0 && used < cols) last.span += cols - used;
  };
  for (const it of items) {
    const span = Math.max(1, Math.min(cols, it.span));
    if (used > 0 && used + span > cols) {
      close();
      row += 1;
      used = 0;
    }
    out.push({ key: it.key, span, row });
    used += span;
  }
  close();
  return out;
}

/**
 * Auto-arrange: keeps the user's order as far as possible, but fills each row from the
 * earliest items that still fit (first fit), so rows close full and nothing needs to be
 * stretched. Returns the new order.
 */
export function autoArrangeOrder<K extends string>(
  items: readonly { key: K; span: number }[],
  cols: number,
): K[] {
  const left = [...items];
  const order: K[] = [];
  while (left.length) {
    let free = cols;
    for (let i = 0; i < left.length && free > 0;) {
      const span = Math.min(cols, left[i]!.span);
      if (span <= free) {
        order.push(left[i]!.key);
        free -= span;
        left.splice(i, 1);
      } else i += 1;
    }
  }
  return order;
}

// ---------------------------------------------------------------------------
// Page panels: every titled <Panel> on every page can be hidden, collapsed and
// reordered within its section. Keys are derived from the panel title.
// ---------------------------------------------------------------------------

export const EMPTY_PAGE: PagePrefs = { order: [], hidden: [], collapsed: [] };
const KEY_MAX = 40;

function slug(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, KEY_MAX)
    .replace(/-+$/g, "");
}

const ID_SEGMENT = /^(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d+)$/i;

/** "/crm/leads" → "crm-leads"; record IDs collapse so every record shares one layout. */
export function pageKeyFromPath(pathname: string): string {
  const parts = pathname
    .split(/[?#]/)[0]!
    .split("/")
    .filter(Boolean)
    .map((p) => (ID_SEGMENT.test(p) ? "id" : p));
  return slug(parts.join("-")) || "home";
}

/**
 * "Members (3)" → "members". Counts, numbers and bracketed details are dropped so the
 * key stays stable while the title's live numbers change. Returns null when nothing
 * usable is left; such a panel is simply not customizable.
 */
export function panelKeyFromTitle(title: string): string | null {
  const base = title.replace(/\([^)]*\)/g, " ").replace(/\d+/g, " ");
  const key = slug(base);
  return key ? key : null;
}

/** Drops a page entry once it holds nothing, so stored layouts stay small. */
export function withPage(
  prefs: UiPreferences,
  pageKey: string,
  fn: (page: PagePrefs) => PagePrefs,
): UiPreferences {
  const next = fn(prefs.pages[pageKey] ?? EMPTY_PAGE);
  const pages = { ...prefs.pages };
  if (!next.order.length && !next.hidden.length && !next.collapsed.length) delete pages[pageKey];
  else pages[pageKey] = next;
  return { ...prefs, pages };
}

/**
 * Auto-arrange for one section of a page. In a multi-column grid, panels of similar
 * height share a row (tallest first), so stretched rows carry the least empty space.
 * In a single column there is nothing to pack: the default order returns, with
 * collapsed panels (now just a title bar) moved to the end.
 */
export function autoArrangeSection(
  panels: readonly { key: string; height: number; collapsed: boolean }[],
  columns: number,
): string[] {
  const idx = new Map(panels.map((p, i) => [p.key, i]));
  const sorted = [...panels].sort((a, b) => {
    if (columns > 1) {
      const dh = Math.round(b.height / 24) - Math.round(a.height / 24);
      if (dh !== 0) return dh;
    } else if (a.collapsed !== b.collapsed) return a.collapsed ? 1 : -1;
    return idx.get(a.key)! - idx.get(b.key)!;
  });
  return sorted.map((p) => p.key);
}
