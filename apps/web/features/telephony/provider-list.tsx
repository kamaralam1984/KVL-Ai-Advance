"use client";

import { PhoneCall, Plus, Radio } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback } from "react";

import { Button, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";

import { ProviderStatusChip } from "./chips";
import { useTelephony } from "./use-telephony";
import { useVisiblePoll } from "./use-visible-poll";

export function ProviderList() {
  const { tid, tel, can } = useTelephony();
  const router = useRouter();
  const list = useResource(
    tid && `${tid}:tel-providers`,
    useCallback((s: AbortSignal) => tel!.providers({ signal: s }), [tel]),
  );
  useVisiblePoll(list.reload, 30_000);
  const addReason = can.manageProviders
    ? undefined
    : "Only workspace owners and admins can connect providers.";
  const addButton = (
    <Button
      size="sm"
      onClick={() => router.push("/telephony/providers/new")}
      disabledReason={addReason}
      disabled={!!addReason}
    >
      <Plus size={16} aria-hidden="true" /> Add provider
    </Button>
  );

  if (list.error)
    return (
      <Panel>
        <ErrorState
          title="Couldn’t load providers"
          description={list.error}
          onRetry={list.reload}
        />
      </Panel>
    );
  if (!list.data) return <Skeleton className="h-48 rounded-[var(--radius-lg)]" />;
  if (list.data.length === 0)
    return (
      <Panel>
        <EmptyState
          icon={<Radio size={22} />}
          title="No telephony provider connected"
          description="Connect your carrier account (Twilio) to sync numbers and place calls. Calls are never simulated — until a provider passes a live connection test, calling stays off."
          action={addButton}
        />
      </Panel>
    );
  return (
    <Panel title="Providers" icon={<PhoneCall size={16} />} actions={addButton}>
      <ul className="flex flex-col divide-y divide-panel-border" aria-label="Telephony providers">
        {list.data.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div className="min-w-0">
              <Link
                href={`/telephony/providers/${p.id}`}
                className="font-medium text-panel-text hover:text-primary-ink"
              >
                {p.display_name}
              </Link>
              <p className="text-[13px] text-panel-muted">
                {p.provider_name} · {p.environment === "production" ? "Production" : "Sandbox"} ·
                credentials {p.credential_hint ?? "missing"}
              </p>
            </div>
            <div className="flex flex-col items-end gap-1">
              <ProviderStatusChip status={p.status} enabled={p.enabled} />
              <span className="text-xs text-panel-muted">
                {p.last_test_at ? `Tested ${relativeTime(p.last_test_at)}` : "Never tested"}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
