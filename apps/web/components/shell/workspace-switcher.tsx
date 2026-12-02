"use client";

import { Building2, Check, ChevronsUpDown, Plus, Settings2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { Spinner } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { useSwitchWorkspace } from "@/features/tenants/use-switch-workspace";
import { api } from "@/lib/api/client";
import type { TenantSummary } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

/** Lists only the workspaces the API says this user may access, fetched on open. */
export function WorkspaceSwitcher({
  className,
  onNavigate,
  compact = false,
}: {
  className?: string;
  onNavigate?: () => void;
  /** Icon-only trigger for the collapsed sidebar. */
  compact?: boolean;
}) {
  const { tenant, handleAuthError } = useAuth();
  const { switchTo, switching } = useSwitchWorkspace();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<TenantSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    api
      .tenants()
      .then((r) => !cancelled && setItems(r.tenants))
      .catch((err: unknown) => {
        if (!cancelled && !handleAuthError(err)) setError(describeError(err));
      });
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      cancelled = true;
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, handleAuthError]);

  const link =
    "flex w-full items-center gap-2.5 rounded-[var(--radius-sm)] px-3 py-2 text-left text-[13px] text-shell-text hover:bg-shell-elevated";
  return (
    <div ref={ref} className={cn("relative", className)}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={tenant ? `Workspace: ${tenant.name}. Switch workspace` : "Choose a workspace"}
        onClick={() => {
          setItems(null);
          setError(null);
          setOpen((o) => !o);
        }}
        className={cn(
          "flex h-9 items-center gap-2 rounded-[var(--radius-sm)] border border-shell-border bg-shell-surface text-left hover:border-shell-muted/50",
          compact ? "w-9 justify-center" : "w-full px-2.5",
        )}
      >
        {compact ? (
          <span aria-hidden="true" className="text-[13px] font-semibold text-shell-text">
            {tenant?.name.slice(0, 1).toUpperCase() ?? <Building2 size={15} />}
          </span>
        ) : (
          <Building2 size={15} aria-hidden="true" className="shrink-0 text-shell-muted" />
        )}
        <span className={cn("min-w-0 flex-1 leading-tight", compact && "sr-only")}>
          <span className="block truncate text-[13px] font-medium text-shell-text">
            {tenant?.name ?? "No workspace"}
          </span>
          {tenant ? (
            <span className="block truncate text-[10.5px] text-shell-muted">
              {tenant.role_name}
            </span>
          ) : null}
        </span>
        {compact ? null : (
          <ChevronsUpDown size={14} aria-hidden="true" className="shrink-0 text-shell-muted" />
        )}
      </button>
      <div
        id={panelId}
        hidden={!open}
        className="absolute left-0 z-[var(--z-drawer)] mt-1.5 w-72 rounded-[var(--radius-md)] border border-shell-border bg-shell-surface p-1.5 shadow-[var(--shadow-overlay)]"
      >
        <p className="px-3 pt-1 pb-1.5 text-[11px] font-medium tracking-wide text-shell-muted uppercase">
          Your workspaces
        </p>
        {error ? (
          <p role="alert" className="px-3 py-2 text-[13px] text-danger">
            {error}
          </p>
        ) : !items ? (
          <div className="flex items-center gap-2 px-3 py-2 text-[13px] text-shell-muted">
            <Spinner size="sm" label="Loading workspaces" /> Loading…
          </div>
        ) : items.length === 0 ? (
          <p className="px-3 py-2 text-[13px] text-shell-muted">You’re not in any workspace yet.</p>
        ) : (
          <ul aria-label="Workspaces" className="max-h-64 overflow-y-auto">
            {items.map((w) => (
              <li key={w.id}>
                <button
                  type="button"
                  className={link}
                  aria-current={w.active ? "true" : undefined}
                  disabled={w.active || switching !== null || w.status !== "active"}
                  onClick={() => void switchTo(w.id)}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{w.name}</span>
                    <span className="block truncate text-[11px] text-shell-muted">
                      {w.role_name}
                      {w.status !== "active" ? ` · ${w.status}` : ""}
                    </span>
                  </span>
                  {switching === w.id ? (
                    <Spinner size="sm" label="Switching" />
                  ) : w.active ? (
                    <Check size={15} aria-label="Current workspace" className="text-primary" />
                  ) : null}
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="mt-1 border-t border-shell-border pt-1">
          {tenant ? (
            <Link
              href="/workspace/settings"
              className={link}
              onClick={() => {
                setOpen(false);
                onNavigate?.();
              }}
            >
              <Settings2 size={15} aria-hidden="true" className="text-shell-muted" /> Workspace
              settings
            </Link>
          ) : null}
          <Link
            href="/workspaces/new"
            className={link}
            onClick={() => {
              setOpen(false);
              onNavigate?.();
            }}
          >
            <Plus size={15} aria-hidden="true" className="text-shell-muted" /> Create workspace
          </Link>
        </div>
      </div>
    </div>
  );
}
