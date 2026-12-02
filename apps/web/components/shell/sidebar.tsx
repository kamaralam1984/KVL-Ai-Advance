"use client";

import { ChevronsLeft, ChevronsRight } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { NavItem } from "@/components/navigation/nav-item";
import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher";
import { useShell } from "@/components/shell/shell-context";
import { SYSTEM_LABEL, SYSTEM_TO_LED, SystemFooterCard } from "@/components/status/system-badge";
import { StatusIndicator } from "@/components/ui";
import { useSystemStatus } from "@/features/system-status/system-status-provider";
import { moduleHref, pick, SIDEBAR_SLUGS } from "@/lib/navigation";
import { cn } from "@/lib/utilities/cn";

export function SidebarNav({
  onNavigate,
  collapsed = false,
}: {
  onNavigate?: () => void;
  collapsed?: boolean;
}) {
  const pathname = usePathname();
  return (
    <nav aria-label="Modules" className={cn("flex flex-col gap-0.5", collapsed ? "p-2" : "p-3")}>
      {pick(SIDEBAR_SLUGS).map((m) => (
        <NavItem
          key={m.slug}
          module={m}
          active={pathname === moduleHref(m) || pathname.startsWith(`${moduleHref(m)}/`)}
          onNavigate={onNavigate}
          collapsed={collapsed}
        />
      ))}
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

export function Sidebar() {
  const { collapsed, toggleCollapsed } = useShell();
  const { state } = useSystemStatus();
  return (
    <aside
      aria-label="Primary"
      data-collapsed={collapsed || undefined}
      className={cn(
        "kvl-casing kvl-rail sticky top-14 hidden h-[calc(100dvh-3.5rem)] shrink-0 flex-col border-r border-shell-border bg-shell-surface lg:flex",
        "motion-safe:transition-[width] motion-safe:duration-[var(--duration-base)]",
        collapsed ? "w-[4.25rem]" : "w-[16.5rem]",
      )}
    >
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
