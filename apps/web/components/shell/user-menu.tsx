"use client";

import { Activity, ChevronDown, LogOut, ScrollText, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { cn } from "@/lib/utilities/cn";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return (
    ((parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts.at(-1)?.[0] ?? "") : "")).toUpperCase() ||
    "?"
  );
}

export function AccountLinks({ onNavigate }: { onNavigate?: () => void }) {
  const { can, signOut } = useAuth();
  const item =
    "flex w-full items-center gap-2.5 rounded-[var(--radius-sm)] px-3 py-2 text-left text-[13.5px] text-shell-text hover:bg-shell-elevated";
  return (
    <>
      <Link href="/account/security" className={item} onClick={onNavigate}>
        <ShieldCheck size={16} aria-hidden="true" className="text-shell-muted" />
        Account security
      </Link>
      {can("operations.read") ? (
        <Link href="/operations" className={item} onClick={onNavigate}>
          <Activity size={16} aria-hidden="true" className="text-shell-muted" />
          Security &amp; operations
        </Link>
      ) : null}
      {can("security.events.read") ? (
        <Link href="/security/events" className={item} onClick={onNavigate}>
          <ScrollText size={16} aria-hidden="true" className="text-shell-muted" />
          Security events
        </Link>
      ) : null}
      <button type="button" className={item} onClick={() => void signOut()}>
        <LogOut size={16} aria-hidden="true" className="text-shell-muted" />
        Sign out
      </button>
    </>
  );
}

/** Account disclosure menu (button + popover list), closes on Escape and outside click. */
export function UserMenu() {
  const { me, tenant } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const role = tenant ? `${tenant.role_name} · ${tenant.name}` : "No workspace";
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`Account menu for ${me.user.full_name}`}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 rounded-[var(--radius-sm)] py-1 pr-1.5 pl-1 text-left hover:bg-shell-elevated"
      >
        <span
          aria-hidden="true"
          className="inline-flex size-8 items-center justify-center rounded-full border border-[#f3c64d]/60 bg-[#f3c64d]/15 text-[12px] font-semibold text-shell-text"
        >
          {initials(me.user.full_name)}
        </span>
        <span className="hidden max-w-[11rem] leading-tight sm:block">
          <span className="block truncate text-[13px] text-shell-text">{me.user.full_name}</span>
          <span className="block truncate text-[11px] text-shell-muted">{role}</span>
        </span>
        <ChevronDown
          size={14}
          aria-hidden="true"
          className={cn(
            "hidden text-shell-muted transition-transform sm:block",
            open && "rotate-180",
          )}
        />
      </button>
      <div
        id={panelId}
        hidden={!open}
        className="absolute right-0 z-[var(--z-drawer)] mt-1.5 w-64 rounded-[var(--radius-md)] border border-shell-border bg-shell-surface p-1.5 shadow-[var(--shadow-overlay)]"
      >
        <div className="border-b border-shell-border px-3 pt-1.5 pb-2.5">
          <p className="truncate text-[13px] font-medium text-shell-text">{me.user.full_name}</p>
          <p className="truncate text-xs text-shell-muted">{me.user.email}</p>
        </div>
        <nav aria-label="Account" className="pt-1.5">
          <AccountLinks onNavigate={() => setOpen(false)} />
        </nav>
      </div>
    </div>
  );
}
