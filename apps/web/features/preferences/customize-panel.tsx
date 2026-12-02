"use client";

import { Check, CircleAlert, LoaderCircle, RotateCcw } from "lucide-react";
import { useId, useState } from "react";

import { Button, Drawer, Tabs } from "@/components/ui";
import { getModule, SIDEBAR_SLUGS, TOPNAV_SLUGS } from "@/lib/navigation";
import {
  arrange,
  arrangeSidebar,
  clampSidebarWidth,
  DASHBOARD_WIDGETS,
  moveItem,
  SIDEBAR_WIDTH,
  toggleIn,
} from "@/lib/ui-preferences";

import { SortableList, type SortableItem } from "./sortable-list";
import { useUiPreferences } from "./ui-preferences-provider";

const LAST_VISIBLE = "At least one item stays visible.";

function moduleItem(slug: string, hidden: boolean, pinned?: boolean): SortableItem {
  const m = getModule(slug);
  const Icon = m?.icon;
  return {
    key: slug,
    label: m?.label ?? slug,
    icon: Icon ? <Icon size={16} strokeWidth={1.8} /> : undefined,
    hint: m?.status === "planned" ? "Planned module" : undefined,
    hidden,
    pinned,
  };
}

function lockLastVisible(items: SortableItem[]): SortableItem[] {
  const visible = items.filter((i) => !i.hidden);
  return visible.length === 1
    ? items.map((i) => (i.hidden ? i : { ...i, lockedReason: LAST_VISIBLE }))
    : items;
}

function SaveStatus() {
  const { saveState, status } = useUiPreferences();
  const text =
    status === "error" && saveState === "idle"
      ? "Saved layout could not be loaded; showing the default."
      : {
          idle: "Changes save to your account automatically.",
          pending: "Unsaved change…",
          saving: "Saving…",
          saved: "Saved to your account.",
          error: "Not saved — the last saved layout was restored.",
        }[saveState];
  const Icon =
    saveState === "saving" || saveState === "pending"
      ? LoaderCircle
      : saveState === "error" || status === "error"
        ? CircleAlert
        : Check;
  return (
    <p role="status" className="flex items-center gap-1.5 text-[12px] text-shell-muted">
      <Icon
        size={13}
        aria-hidden="true"
        className={saveState === "saving" ? "motion-safe:animate-spin" : undefined}
      />
      {text}
    </p>
  );
}

function SidebarTab() {
  const { prefs, update } = useUiPreferences();
  const sliderId = useId();
  const { all, hidden } = arrangeSidebar(SIDEBAR_SLUGS, prefs.sidebar);
  const hiddenSet = new Set(hidden);
  const pinSet = new Set(prefs.sidebar.pinned);
  const width = prefs.sidebar.width ?? SIDEBAR_WIDTH.default;
  const items = lockLastVisible(all.map((s) => moduleItem(s, hiddenSet.has(s), pinSet.has(s))));
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <label htmlFor={sliderId} className="text-[13px] font-medium text-shell-text">
            Sidebar width
          </label>
          <span className="text-[12px] text-shell-muted tabular">{width}px</span>
        </div>
        <input
          id={sliderId}
          type="range"
          min={SIDEBAR_WIDTH.min}
          max={SIDEBAR_WIDTH.max}
          step={SIDEBAR_WIDTH.step}
          value={width}
          aria-valuetext={`${width} pixels`}
          onChange={(e) =>
            update((p) => ({
              ...p,
              sidebar: { ...p.sidebar, width: clampSidebarWidth(Number(e.target.value)) },
            }))
          }
          className="kvl-range h-11 w-full"
        />
        <p className="text-[11.5px] text-shell-muted">
          You can also drag the sidebar&apos;s right edge. Applies on screens 1024px and wider.
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-[13px] font-medium text-shell-text">Modules</h3>
        <p className="text-[11.5px] text-shell-muted">
          Pinned modules stay at the top. Hiding a module only removes the link — it does not change
          who can open it.
        </p>
        <SortableList
          label="Sidebar modules"
          items={items}
          onMove={(from, to) =>
            update((p) => ({ ...p, sidebar: { ...p.sidebar, order: moveItem(all, from, to) } }))
          }
          onToggleHidden={(key, hide) =>
            update((p) => ({
              ...p,
              sidebar: {
                ...p.sidebar,
                order: all,
                hidden: toggleIn(p.sidebar.hidden, key, hide),
                pinned: hide ? p.sidebar.pinned.filter((k) => k !== key) : p.sidebar.pinned,
              },
            }))
          }
          onTogglePinned={(key, pin) =>
            update((p) => ({
              ...p,
              sidebar: { ...p.sidebar, order: all, pinned: toggleIn(p.sidebar.pinned, key, pin) },
            }))
          }
        />
      </div>
    </div>
  );
}

function TopBarTab() {
  const { prefs, update } = useUiPreferences();
  const { all, hidden } = arrange(TOPNAV_SLUGS, prefs.topnav);
  const hiddenSet = new Set(hidden);
  const items = lockLastVisible(all.map((s) => moduleItem(s, hiddenSet.has(s))));
  return (
    <div className="flex flex-col gap-2">
      <p className="text-[11.5px] text-shell-muted">
        Top bar shortcuts show on screens 1280px and wider. On smaller screens use the menu.
      </p>
      <SortableList
        label="Top bar links"
        items={items}
        onMove={(from, to) =>
          update((p) => ({ ...p, topnav: { ...p.topnav, order: moveItem(all, from, to) } }))
        }
        onToggleHidden={(key, hide) =>
          update((p) => ({
            ...p,
            topnav: { order: all, hidden: toggleIn(p.topnav.hidden, key, hide) },
          }))
        }
      />
    </div>
  );
}

function DashboardTab() {
  const { prefs, update } = useUiPreferences();
  const ids = DASHBOARD_WIDGETS.map((w) => w.id);
  const { all, hidden } = arrange(ids, prefs.dashboard);
  const hiddenSet = new Set<string>(hidden);
  const items = lockLastVisible(
    all.map((id) => {
      const w = DASHBOARD_WIDGETS.find((d) => d.id === id)!;
      return { key: id, label: w.label, hint: w.description, hidden: hiddenSet.has(id) };
    }),
  );
  return (
    <div className="flex flex-col gap-2">
      <p className="text-[11.5px] text-shell-muted">
        Arrange the Control Center. Hidden widgets stop loading their data.
      </p>
      <SortableList
        label="Control Center widgets"
        items={items}
        onMove={(from, to) =>
          update((p) => ({ ...p, dashboard: { ...p.dashboard, order: moveItem(all, from, to) } }))
        }
        onToggleHidden={(key, hide) =>
          update((p) => ({
            ...p,
            dashboard: { order: all, hidden: toggleIn(p.dashboard.hidden, key, hide) },
          }))
        }
      />
    </div>
  );
}

/** Slide-out panel (from the right) where users arrange their own shell. */
export function CustomizePanel() {
  const { customizeOpen, setCustomizeOpen, reset, saveState } = useUiPreferences();
  const [tab, setTab] = useState("sidebar");
  const [confirmReset, setConfirmReset] = useState(false);
  const close = () => {
    setConfirmReset(false);
    setCustomizeOpen(false);
  };
  return (
    <Drawer
      open={customizeOpen}
      onClose={close}
      title="Customize layout"
      side="right"
      className="kvl-sheet-right w-[min(28rem,100vw)] pb-[env(safe-area-inset-bottom)]"
    >
      <div className="flex min-h-full flex-col">
        <div className="flex flex-col gap-3 p-4">
          <SaveStatus />
          <Tabs
            label="Customize sections"
            value={tab}
            onValueChange={setTab}
            surface="shell"
            items={[
              { id: "sidebar", label: "Sidebar", content: <SidebarTab /> },
              { id: "topnav", label: "Top bar", content: <TopBarTab /> },
              { id: "dashboard", label: "Dashboard", content: <DashboardTab /> },
            ]}
          />
        </div>
        <div className="sticky bottom-0 mt-auto flex flex-wrap items-center gap-2 border-t border-shell-border bg-shell-surface p-4">
          {confirmReset ? (
            <>
              <p className="w-full text-[12px] text-shell-muted">
                Reset sidebar, top bar and dashboard to the default layout? Your custom order,
                hidden items, pins and width are removed.
              </p>
              <Button
                tone="shell"
                variant="danger"
                size="sm"
                loading={saveState === "saving"}
                onClick={() => void reset().then(() => setConfirmReset(false))}
              >
                Reset layout
              </Button>
              <Button tone="shell" variant="ghost" size="sm" onClick={() => setConfirmReset(false)}>
                Keep my layout
              </Button>
            </>
          ) : (
            <>
              <Button
                tone="shell"
                variant="ghost"
                size="sm"
                leadingIcon={<RotateCcw size={14} aria-hidden="true" />}
                onClick={() => setConfirmReset(true)}
              >
                Reset to default
              </Button>
              <Button tone="shell" size="sm" className="ml-auto" onClick={close}>
                Done
              </Button>
            </>
          )}
        </div>
      </div>
    </Drawer>
  );
}
