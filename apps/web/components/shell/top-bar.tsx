"use client";

import { Bell, Menu, PhoneCall, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { SidebarNav } from "@/components/shell/sidebar";
import { HelpMenu } from "@/components/shell/help-menu";
import { AccountLinks, UserMenu } from "@/components/shell/user-menu";
import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher";
import { SystemFooterCard } from "@/components/status/system-badge";
import { Drawer, IconButton } from "@/components/ui";
import { useUiPreferences } from "@/features/preferences/ui-preferences-provider";
import { moduleHref, phaseLabel, pick, TOPNAV_SLUGS } from "@/lib/navigation";
import { arrange, SIDEBAR_WIDTH } from "@/lib/ui-preferences";
import { cn } from "@/lib/utilities/cn";

export function Brand() {
  return (
    <Link
      href="/control-center"
      className="flex items-center gap-2.5 rounded-[var(--radius-sm)]"
      aria-label="KVL AI CALL — Control Center"
    >
      <span
        aria-hidden="true"
        className="inline-flex size-8 items-center justify-center rounded-full border-2 border-shell-text/85 text-shell-text"
      >
        <PhoneCall size={15} strokeWidth={2.2} />
      </span>
      <span className="leading-none">
        <span className="block text-[15px] font-bold tracking-[0.02em] text-shell-text">
          KVL AI CALL
        </span>
        <span className="mt-0.5 hidden text-[10.5px] text-shell-muted sm:block">
          AI Calling · CRM · Automation
        </span>
      </span>
    </Link>
  );
}

export function TopBar() {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const { prefs, setCustomizeOpen } = useUiPreferences();
  const links = arrange(TOPNAV_SLUGS, prefs.topnav).visible;
  // Keep the brand column aligned with the (resizable) sidebar on desktop.
  const brandW = `${(prefs.sidebar.width ?? SIDEBAR_WIDTH.default) - 28}px`;
  return (
    <header className="kvl-top-chrome sticky top-0 z-[var(--z-header)] h-14">
      <div className="flex h-full items-center gap-3 px-3 sm:px-4">
        <IconButton
          className="lg:hidden"
          label="Open navigation menu"
          icon={<Menu size={20} />}
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(true)}
        />
        <div
          className="w-auto shrink-0 lg:w-[var(--kvl-brand-w)]"
          style={{ ["--kvl-brand-w" as string]: brandW }}
        >
          <Brand />
        </div>
        <WorkspaceSwitcher className="hidden w-52 md:block lg:hidden" />

        <nav
          aria-label="Sections"
          className="-mx-1 -my-2 hidden min-w-0 flex-1 items-center gap-1 overflow-hidden px-1 py-2 xl:flex"
        >
          {pick(links).map((m) => {
            const active = pathname === moduleHref(m);
            const Icon = m.icon;
            return (
              <Link
                key={m.slug}
                href={moduleHref(m)}
                aria-current={active ? "page" : undefined}
                title={
                  m.status === "planned" ? `${m.label} — planned (${phaseLabel(m)})` : undefined
                }
                className={cn(
                  "inline-flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[var(--radius-sm)] px-2.5 text-[13px] transition-colors 2xl:gap-2 2xl:px-3 2xl:text-[13.5px]",
                  active
                    ? "kvl-nav-active border border-[#f3c64d]/40 text-shell-text"
                    : "text-shell-muted hover:bg-shell-elevated hover:text-shell-text",
                )}
              >
                <Icon size={16} aria-hidden="true" strokeWidth={1.8} className="hidden 2xl:block" />
                {m.shortLabel ?? m.label}
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={() => setCustomizeOpen(true)}
            aria-label="Customize layout"
            title="Customize layout"
            className="inline-flex size-9 items-center justify-center rounded-[var(--radius-sm)] text-shell-muted hover:bg-shell-elevated hover:text-shell-text"
          >
            <SlidersHorizontal size={18} aria-hidden="true" />
          </button>
          <Link
            href="/workflows?tab=inbox"
            aria-label="Notifications"
            title="Notifications"
            className="inline-flex size-9 items-center justify-center rounded-[var(--radius-sm)] text-shell-muted hover:bg-shell-elevated hover:text-shell-text"
          >
            <Bell size={18} aria-hidden="true" />
          </Link>
          <HelpMenu />
          <UserMenu />
        </div>
      </div>

      <Drawer open={menuOpen} onClose={() => setMenuOpen(false)} title="Navigation">
        <div className="border-b border-shell-border p-3 md:hidden">
          <WorkspaceSwitcher onNavigate={() => setMenuOpen(false)} />
        </div>
        <SidebarNav onNavigate={() => setMenuOpen(false)} />
        <div className="border-t border-shell-border p-2">
          <button
            type="button"
            onClick={() => {
              setMenuOpen(false);
              setCustomizeOpen(true);
            }}
            className="flex h-11 w-full items-center gap-3 rounded-[var(--radius-sm)] px-3 text-[13.5px] text-shell-text/90 hover:bg-shell-elevated"
          >
            <SlidersHorizontal size={17} aria-hidden="true" strokeWidth={1.8} />
            Customize layout
          </button>
        </div>
        <nav aria-label="Account" className="border-t border-shell-border p-2">
          <AccountLinks onNavigate={() => setMenuOpen(false)} />
        </nav>
        <div className="border-t border-shell-border p-3">
          <SystemFooterCard />
        </div>
      </Drawer>
    </header>
  );
}
