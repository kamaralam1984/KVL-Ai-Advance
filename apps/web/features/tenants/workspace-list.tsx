"use client";

import { Building2, Mail, Plus } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Badge, Button, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { TenantSummary } from "@/lib/api/contracts";

import { useSwitchWorkspace } from "./use-switch-workspace";

const linkButton =
  "inline-flex h-9 items-center gap-2 rounded-[var(--radius-sm)] bg-primary px-4 text-sm font-medium text-white hover:bg-primary-hover";

export function WorkspaceList() {
  const { handleAuthError } = useAuth();
  const { switchTo, switching } = useSwitchWorkspace();
  const [items, setItems] = useState<TenantSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems((await api.tenants()).tenants);
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }, [handleAuthError]);

  useEffect(() => {
    const id = setTimeout(() => void load(), 0);
    return () => clearTimeout(id);
  }, [load]);

  if (error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load workspaces" description={error} onRetry={load} />
      </Panel>
    );
  if (!items)
    return (
      <Panel>
        <Skeleton className="h-24" />
      </Panel>
    );

  if (items.length === 0) {
    return (
      <Panel>
        <EmptyState
          icon={<Building2 size={18} />}
          title="You’re not in a workspace yet"
          description={
            <>
              Create a workspace for your business, or open the invitation link a teammate emailed
              you to join theirs. If you expected to see a workspace here, ask its owner to check
              your membership.
            </>
          }
          action={
            <Link href="/workspaces/new" className={linkButton}>
              <Plus size={15} aria-hidden="true" /> Create workspace
            </Link>
          }
        />
      </Panel>
    );
  }

  return (
    <Panel
      title="Your workspaces"
      icon={<Building2 size={16} />}
      actions={
        <Link href="/workspaces/new" className={linkButton}>
          <Plus size={15} aria-hidden="true" /> Create workspace
        </Link>
      }
    >
      <ul className="flex flex-col divide-y divide-panel-border">
        {items.map((w) => (
          <li key={w.id} className="flex flex-wrap items-center gap-3 py-3">
            <span
              aria-hidden="true"
              className="inline-flex size-9 items-center justify-center rounded-[var(--radius-sm)] bg-primary/10 font-semibold text-primary"
            >
              {w.name.slice(0, 1).toUpperCase()}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{w.name}</p>
              <p className="truncate text-xs text-panel-muted">
                {w.slug} · {w.role_name}
              </p>
            </div>
            {w.status !== "active" ? <Badge tone="warning">Suspended</Badge> : null}
            {w.active ? (
              <Badge tone="info">Current</Badge>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                loading={switching === w.id}
                disabledReason={w.status !== "active" ? "This workspace is suspended" : undefined}
                onClick={() => void switchTo(w.id)}
              >
                Open
              </Button>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-3 flex items-center gap-1.5 text-xs text-panel-muted">
        <Mail size={13} aria-hidden="true" /> Joining another business? Open the invitation link
        from your email.
      </p>
    </Panel>
  );
}
