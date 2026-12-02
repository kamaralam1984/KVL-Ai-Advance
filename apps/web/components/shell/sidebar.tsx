"use client";

import { ChevronsLeft, ChevronsRight } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react";

import { NavItem } from "@/components/navigation/nav-item";
import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher";
import { useShell } from "@/components/shell/shell-context";
import { SYSTEM_LABEL, SYSTEM_TO_LED, SystemFooterCard } from "@/components/status/system-badge";
import { StatusIndicator } from "@/components/ui";
import { useUiPreferences } from "@/features/preferences/ui-preferences-provider";
import { useSystemStatus } from "@/features/system-status/system-status-provider";
import { moduleHref, pick, SIDEBAR_SLUGS } from "@/lib/navigation";
import { arrangeSidebar, clampSidebarWidth, SIDEBAR_WIDTH } from "@/lib/ui-preferences";
import { cn } from "@/lib/utilities/cn";

export function SidebarNav({
  onNavigate,
  collapsed = false,
}: {
  onNavigate?: () => void;
  collapsed?: boolean;
}) {
  const pathname = usePathname();
  const { prefs } = useUiPreferences();
  const { pinned, rest } = arrangeSidebar(SIDEBAR_SLUGS, prefs.sidebar);
  const item = (m: ReturnType<typeof pick>[number]) => (
    <NavItem
      key={m.slug}
      module={m}
      active={pathname === moduleHref(m) || pathname.startsWith(`${moduleHref(m)}/`)}
      onNavigate={onNavigate}
      collapsed={collapsed}
    />
  );
  return (
    <nav aria-label="Modules" className={cn("flex flex-col gap-1", collapsed ? "p-2" : "p-3")}>
      {pinned.length ? (
        <>
          {collapsed ? null : (
            <p className="px-3 pt-0.5 pb-1 text-[10.5px] font-semibold tracking-[0.12em] text-shell-muted uppercase">
              Pinned
            </p>
          )}
          {pick(pinned).map(item)}
          <div
            role="presentation"
            className={cn("kvl-gold-divider my-1.5", collapsed ? "mx-1" : "mx-3")}
          />
        </>
      ) : null}
      {pick(rest).map(item)}
      {collapsed ? null : (
        <Link
          href="/design-system"
          onClick={onNavigate}
          aria-current={pathname === "/design-system" ? "page" : undefined}
          className="mt-3 rounded px-3 py-1 text-[11.5px] text-shell-muted hover:text-shell-text aria-[current=page]:text-shell-text"
        >
          Design system reference
        </Link>
      )}
    </nav>
  );
}

/**
 * Drag handle on the sidebar's right edge (WAI-ARIA window splitter). Pointer drag,
 * Arrow Left/Right (8px steps), Home/End for min/max, double-click for the default.
 * The width is a draft while dragging and is saved to the account when released.
 */
function ResizeHandle({ width, onCommit }: { width: number; onCommit: (px: number) => void }) {
  const [draft, setDraft] = useState<number | null>(null);
  const start = useRef<{ x: number; w: number } | null>(null);
  const shown = draft ?? width;
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = SIDEBAR_WIDTH.step * (e.shiftKey ? 4 : 1);
    const next =
      e.key === "ArrowLeft"
        ? width - step
        : e.key === "ArrowRight"
          ? width + step
          : e.key === "Home"
            ? SIDEBAR_WIDTH.min
            : e.key === "End"
              ? SIDEBAR_WIDTH.max
              : null;
    if (next === null) return;
    e.preventDefault();
    onCommit(clampSidebarWidth(next));
  };
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    start.current = { x: e.clientX, w: width };
    setDraft(width);
  };
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return;
    setDraft(clampSidebarWidth(start.current.w + e.clientX - start.current.x));
  };
  const onUp = (e: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    start.current = null;
    if (draft !== null && draft !== width) onCommit(draft);
    setDraft(null);
  };
  return (
    <>
      {draft !== null ? (
        // Live preview line while dragging; the layout itself changes once, on release.
        <div
          aria-hidden="true"
          className="pointer-events-none fixed top-14 bottom-0 z-[var(--z-header)] w-0.5 bg-accent-gold/80"
          style={{ left: `${draft}px` }}
        />
      ) : null}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize sidebar"
        aria-valuemin={SIDEBAR_WIDTH.min}
        aria-valuemax={SIDEBAR_WIDTH.max}
        aria-valuenow={shown}
        aria-valuetext={`${shown} pixels`}
        tabIndex={0}
        title="Drag to resize · double-click to reset"
        onKeyDown={onKey}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onDoubleClick={() => onCommit(SIDEBAR_WIDTH.default)}
        className="kvl-resize-handle absolute inset-y-0 -right-1.5 z-10 w-3 cursor-col-resize touch-none"
      />
    </>
  );
}

export function Sidebar() {
  const { collapsed, toggleCollapsed } = useShell();
  const { state } = useSystemStatus();
  const { prefs, update } = useUiPreferences();
  const width = prefs.sidebar.width ?? SIDEBAR_WIDTH.default;
  return (
    <aside
      aria-label="Primary"
      data-collapsed={collapsed || undefined}
      style={collapsed ? undefined : { width: `${width}px` }}
      className={cn(
        "kvl-side-maroon sticky top-14 hidden h-[calc(100dvh-3.5rem)] shrink-0 flex-col lg:flex",
        "motion-safe:transition-[width] motion-safe:duration-[var(--duration-base)]",
        collapsed && "w-[4.25rem]",
      )}
    >
      {collapsed ? null : (
        <ResizeHandle
          width={width}
          onCommit={(px) => update((p) => ({ ...p, sidebar: { ...p.sidebar, width: px } }))}
        />
      )}
      <div className={cn("border-b border-shell-border", collapsed ? "p-2" : "p-3")}>
        <WorkspaceSwitcher compact={collapsed} />
      </div>
      <div className={cn("flex-1", collapsed ? "overflow-visible" : "overflow-y-auto")}>
        <SidebarNav collapsed={collapsed} />
      </div>
      <div
        className={cn(
          "flex flex-col gap-2 border-t border-shell-border",
          collapsed ? "items-center p-2" : "p-3",
        )}
      >
        {collapsed ? (
          <StatusIndicator
            state={SYSTEM_TO_LED[state]}
            label={SYSTEM_LABEL[state]}
            hideLabel
            pulse={state === "online"}
            className="py-1"
          />
        ) : (
          <SystemFooterCard />
        )}
        <button
          type="button"
          onClick={toggleCollapsed}
          aria-pressed={collapsed}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "flex h-8 items-center gap-2 rounded-[var(--radius-sm)] text-xs text-shell-muted hover:bg-shell-elevated hover:text-shell-text",
            collapsed ? "w-9 justify-center" : "px-2",
          )}
        >
          {collapsed ? (
            <ChevronsRight size={16} aria-hidden="true" />
          ) : (
            <ChevronsLeft size={16} aria-hidden="true" />
          )}
          {collapsed ? null : "Collapse sidebar"}
        </button>
      </div>
    </aside>
  );
}
