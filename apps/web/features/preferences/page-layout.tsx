"use client";

import { Eye, LayoutGrid } from "lucide-react";
import { usePathname } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";

import { PanelLayoutProviderContext, type PanelLayoutApi, type PanelState } from "@/components/ui";
import type { PagePrefs } from "@/lib/api/contracts";
import {
  autoArrangeSection,
  EMPTY_PAGE,
  pageKeyFromPath,
  toggleIn,
  withPage,
} from "@/lib/ui-preferences";

import { useUiPreferences } from "./ui-preferences-provider";

/**
 * Page panels: every titled <Panel> on a page registers here, so the user can hide,
 * collapse and reorder it, and auto-arrange the page. Layout is stored per page on the
 * account. Reordering uses CSS `order` inside the panel's own section (its parent grid or
 * flex container), so a page's structure and data loading never change. Sections laid out
 * as plain blocks keep their order and say so in Customize layout.
 */

interface Entry {
  instance: string;
  baseKey: string;
  key: string;
  label: string;
  seq: number;
  el: HTMLElement | null;
  /** Last known section (parent element); kept while the panel is hidden. */
  group: HTMLElement | null;
  domIndex: number;
  orderable: boolean;
}

export interface PagePanel {
  key: string;
  label: string;
  hidden: boolean;
  collapsed: boolean;
}

export interface PageSection {
  id: string;
  label: string;
  orderable: boolean;
  panels: PagePanel[];
}

interface PageLayoutValue {
  pageKey: string;
  page: PagePrefs;
  sections: PageSection[];
  hiddenOnPage: PagePanel[];
  setHidden: (key: string, hidden: boolean) => void;
  setCollapsed: (key: string, collapsed: boolean) => void;
  moveInSection: (sectionId: string, from: number, to: number) => void;
  autoArrange: () => void;
  showAll: () => void;
  resetPage: () => void;
}

const PageCtx = createContext<PageLayoutValue | null>(null);
const NATURAL = 1000; // CSS order for panels the user never moved: after ordered ones

function isOrderable(el: HTMLElement | null): boolean {
  if (!el) return false;
  const d = getComputedStyle(el).display;
  return d.includes("flex") || d.includes("grid");
}

export function PageLayoutProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname() ?? "/";
  const pageKey = pageKeyFromPath(pathname);
  const { prefs, update } = useUiPreferences();
  const page = prefs.pages[pageKey] ?? EMPTY_PAGE;
  const entries = useRef(new Map<string, Entry>());
  const seq = useRef(0);
  // The registry lives in a ref (written from effects); renders read this snapshot.
  const [snapshot, setSnapshot] = useState<Entry[]>([]);
  const [announce, setAnnounce] = useState("");
  const bump = useCallback(
    () => setSnapshot([...entries.current.values()].map((e) => ({ ...e }))),
    [],
  );

  const measure = useCallback((e: Entry) => {
    const el = e.el;
    if (!el?.parentElement) return;
    e.group = el.parentElement;
    e.domIndex = Array.prototype.indexOf.call(e.group.children, el);
    e.orderable = isOrderable(e.group);
  }, []);

  const rekey = useCallback((baseKey: string) => {
    const same = [...entries.current.values()]
      .filter((e) => e.baseKey === baseKey)
      .sort((a, b) => a.seq - b.seq);
    same.forEach((e, i) => {
      e.key = i === 0 ? baseKey : `${baseKey}-${i + 1}`.slice(0, 40);
    });
  }, []);

  // Stable functions: panels depend on them in effects, so they must not change identity.
  const register = useCallback<PanelLayoutApi["register"]>(
    (instance, baseKey) => {
      const e: Entry = {
        instance,
        baseKey,
        key: baseKey,
        label: "",
        seq: ++seq.current,
        el: null,
        group: null,
        domIndex: 0,
        orderable: false,
      };
      entries.current.set(instance, e);
      rekey(baseKey);
      bump();
      return () => {
        entries.current.delete(instance);
        rekey(baseKey);
        bump();
      };
    },
    [bump, rekey],
  );

  const attach = useCallback(
    (instance: string, el: HTMLElement | null) => {
      const e = entries.current.get(instance);
      if (!e) return;
      e.el = el;
      // A hidden panel keeps its last known section.
      if (!el) return;
      const { group, domIndex, orderable } = e;
      measure(e);
      if (group !== e.group || domIndex !== e.domIndex || orderable !== e.orderable) bump();
    },
    [bump, measure],
  );

  const rename = useCallback(
    (instance: string, label: string) => {
      const e = entries.current.get(instance);
      if (e && e.label !== label) {
        e.label = label;
        bump();
      }
    },
    [bump],
  );

  const keyFor = useCallback(
    (instance: string, baseKey: string) =>
      snapshot.find((e) => e.instance === instance)?.key ?? baseKey,
    [snapshot],
  );

  const write = useCallback(
    (fn: (p: PagePrefs) => PagePrefs) => update((prefs) => withPage(prefs, pageKey, fn)),
    [update, pageKey],
  );

  const derived = useMemo(() => {
    const list = snapshot;
    const rank = (e: Entry) => {
      const i = page.order.indexOf(e.key);
      return i >= 0 ? i : NATURAL + e.domIndex;
    };
    const groups = new Map<HTMLElement, Entry[]>();
    for (const e of list) {
      if (!e.group) continue;
      const g = groups.get(e.group) ?? [];
      g.push(e);
      groups.set(e.group, g);
    }
    const ordered = [...groups.entries()].sort(([a], [b]) =>
      a === b ? 0 : a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1,
    );
    const ids = new Map<HTMLElement, string>();
    const sections: PageSection[] = ordered.map(([el, members], i) => {
      const id = `section-${i + 1}`;
      ids.set(el, id);
      const sorted = [...members].sort((a, b) => rank(a) - rank(b));
      return {
        id,
        label: ordered.length === 1 ? "Panels" : `Section ${i + 1}`,
        orderable: sorted[0]!.orderable && sorted.length > 1,
        panels: sorted.map((e) => ({
          key: e.key,
          label: e.label,
          hidden: page.hidden.includes(e.key),
          collapsed: page.collapsed.includes(e.key),
        })),
      };
    });
    const orphans = list.filter((e) => !e.group);
    if (orphans.length) {
      sections.push({
        id: "section-unplaced",
        label: "Hidden before this visit",
        orderable: false,
        panels: orphans.map((e) => ({
          key: e.key,
          label: e.label,
          hidden: page.hidden.includes(e.key),
          collapsed: page.collapsed.includes(e.key),
        })),
      });
    }
    const byKey = new Map(list.map((e) => [e.key, e]));
    return { sections, ids, byKey, rank, groups };
  }, [snapshot, page]);

  const state = useCallback(
    (key: string): PanelState => {
      const e = derived.byKey.get(key);
      const hidden = page.hidden.includes(key);
      const collapsed = page.collapsed.includes(key);
      if (!e?.group || !e.orderable) {
        return { hidden, collapsed, order: undefined, canMoveEarlier: false, canMoveLater: false };
      }
      const sibs = (derived.groups.get(e.group) ?? [])
        .filter((s) => !page.hidden.includes(s.key))
        .sort((a, b) => derived.rank(a) - derived.rank(b));
      const anyOrdered = sibs.some((s) => page.order.includes(s.key));
      const at = sibs.findIndex((s) => s.key === key);
      return {
        hidden,
        collapsed,
        order: anyOrdered ? derived.rank(e) : undefined,
        canMoveEarlier: at > 0,
        canMoveLater: at >= 0 && at < sibs.length - 1,
      };
    },
    [derived, page],
  );

  const setGroupOrder = useCallback(
    (keys: string[]) =>
      write((p) => ({ ...p, order: [...p.order.filter((k) => !keys.includes(k)), ...keys] })),
    [write],
  );

  const setHidden = useCallback(
    (key: string, hidden: boolean) => {
      const label = derived.byKey.get(key)?.label ?? "Panel";
      write((p) => ({ ...p, hidden: toggleIn(p.hidden, key, hidden) }));
      setAnnounce(
        hidden
          ? `${label} hidden. Bring it back from the hidden panels bar or Customize layout.`
          : `${label} shown.`,
      );
      if (hidden) requestAnimationFrame(() => document.getElementById("main")?.focus());
    },
    [derived, write],
  );

  const setCollapsed = useCallback(
    (key: string, collapsed: boolean) =>
      write((p) => ({ ...p, collapsed: toggleIn(p.collapsed, key, collapsed) })),
    [write],
  );

  const move = useCallback(
    (key: string, direction: -1 | 1) => {
      const e = derived.byKey.get(key);
      if (!e?.group) return;
      const sibs = (derived.groups.get(e.group) ?? [])
        .filter((s) => !page.hidden.includes(s.key))
        .sort((a, b) => derived.rank(a) - derived.rank(b))
        .map((s) => s.key);
      const at = sibs.indexOf(key);
      const to = at + direction;
      if (at < 0 || to < 0 || to >= sibs.length) return;
      [sibs[at], sibs[to]] = [sibs[to]!, sibs[at]!];
      setGroupOrder(sibs);
      setAnnounce(`${e.label} moved to position ${to + 1} of ${sibs.length}.`);
    },
    [derived, page.hidden, setGroupOrder],
  );

  const moveInSection = useCallback(
    (sectionId: string, from: number, to: number) => {
      const s = derived.sections.find((x) => x.id === sectionId);
      if (!s?.orderable) return;
      const keys = s.panels.map((p) => p.key);
      const [k] = keys.splice(from, 1);
      if (k === undefined) return;
      keys.splice(Math.max(0, Math.min(to, keys.length)), 0, k);
      setGroupOrder(keys);
    },
    [derived, setGroupOrder],
  );

  const autoArrange = useCallback(() => {
    let changed = 0;
    const next: string[] = [];
    const live = (m: Entry) => entries.current.get(m.instance)?.el ?? null;
    for (const [group, members] of derived.groups) {
      const visible = members.filter((m) => !page.hidden.includes(m.key) && live(m));
      if (!members[0]?.orderable || visible.length < 2) continue;
      const els = visible.map((m) => live(m)!);
      // Natural heights: measure with stretching switched off for a moment.
      const prev = els.map((el) => el.style.alignSelf);
      els.forEach((el) => (el.style.alignSelf = "start"));
      const measured = visible.map((m, i) => ({
        key: m.key,
        height: els[i]!.getBoundingClientRect().height,
        collapsed: page.collapsed.includes(m.key),
        left: Math.round(els[i]!.getBoundingClientRect().left),
      }));
      els.forEach((el, i) => (el.style.alignSelf = prev[i]!));
      const columns = new Set(measured.map((m) => m.left)).size;
      const byDefault = [...measured].sort(
        (a, b) => derived.byKey.get(a.key)!.domIndex - derived.byKey.get(b.key)!.domIndex,
      );
      const keys = autoArrangeSection(byDefault, columns);
      const current = [...visible].sort((a, b) => derived.rank(a) - derived.rank(b));
      if (keys.join() !== current.map((c) => c.key).join()) changed += 1;
      next.push(...keys);
      void group; // sections are independent; CSS order only compares siblings
    }
    write((p) => ({ ...p, order: next }));
    setAnnounce(
      changed
        ? "Panels auto-arranged: similar heights share a row, collapsed panels move to the end."
        : "Panels are already arranged.",
    );
  }, [derived, page, write]);

  const showAll = useCallback(() => {
    write((p) => ({ ...p, hidden: [], collapsed: [] }));
    setAnnounce("All panels on this page are shown.");
  }, [write]);

  const resetPage = useCallback(() => {
    update((prefs) => withPage(prefs, pageKey, () => EMPTY_PAGE));
    setAnnounce("This page is back to its default layout.");
  }, [update, pageKey]);

  const panelApi = useMemo<PanelLayoutApi>(
    () => ({ register, attach, rename, keyFor, state, setHidden, setCollapsed, move }),
    [register, attach, rename, keyFor, state, setHidden, setCollapsed, move],
  );

  const hiddenOnPage = useMemo(
    () =>
      derived.sections
        .flatMap((s) => s.panels)
        .filter((p, i, all) => p.hidden && all.findIndex((x) => x.key === p.key) === i),
    [derived.sections],
  );

  const value = useMemo<PageLayoutValue>(
    () => ({
      pageKey,
      page,
      sections: derived.sections,
      hiddenOnPage,
      setHidden,
      setCollapsed,
      moveInSection,
      autoArrange,
      showAll,
      resetPage,
    }),
    [
      pageKey,
      page,
      derived.sections,
      hiddenOnPage,
      setHidden,
      setCollapsed,
      moveInSection,
      autoArrange,
      showAll,
      resetPage,
    ],
  );

  return (
    <PageCtx.Provider value={value}>
      <PanelLayoutProviderContext value={panelApi}>{children}</PanelLayoutProviderContext>
      <p aria-live="polite" className="sr-only">
        {announce}
      </p>
    </PageCtx.Provider>
  );
}

export function usePageLayout(): PageLayoutValue | null {
  return useContext(PageCtx);
}

/** Shown at the top of a page while any of its panels is hidden: never a dead end. */
export function HiddenPanelsBar() {
  const layout = usePageLayout();
  const { setCustomizeOpen } = useUiPreferences();
  if (!layout || !layout.hiddenOnPage.length) return null;
  const n = layout.hiddenOnPage.length;
  return (
    <div
      role="region"
      aria-label="Hidden panels"
      className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[var(--radius-md)] border border-accent-gold/40 bg-shell-surface px-3 py-2 text-[13px] text-shell-text"
    >
      <span className="flex min-w-0 items-center gap-2">
        <Eye size={15} aria-hidden="true" className="shrink-0 text-accent-gold" />
        <span className="truncate">
          {n} {n === 1 ? "panel" : "panels"} hidden on this page:{" "}
          <span className="text-shell-muted">
            {layout.hiddenOnPage.map((p) => p.label).join(", ")}
          </span>
        </span>
      </span>
      <span className="ml-auto flex items-center gap-2">
        <button
          type="button"
          onClick={layout.showAll}
          className="inline-flex min-h-11 items-center rounded-[var(--radius-sm)] border border-accent-gold/50 px-3 hover:bg-shell-elevated focus-visible:outline-2 focus-visible:outline-accent-gold"
        >
          Show all
        </button>
        <button
          type="button"
          onClick={() => setCustomizeOpen(true)}
          className="inline-flex min-h-11 items-center gap-1.5 rounded-[var(--radius-sm)] px-3 text-shell-muted hover:bg-shell-elevated hover:text-shell-text focus-visible:outline-2 focus-visible:outline-accent-gold"
        >
          <LayoutGrid size={14} aria-hidden="true" />
          Manage panels
        </button>
      </span>
    </div>
  );
}
