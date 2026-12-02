"use client";

import { History } from "lucide-react";
import { useState } from "react";

import { Button, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { ActivityFeed, FeedItem } from "@/lib/api/contracts";

import { relativeTime } from "./format";
import { UpdatedAt } from "./widget-meta";

export function ActivityFeedPanel({
  feed,
  error,
  updatedAt,
  stale,
  onRetry,
}: {
  feed: ActivityFeed | null;
  error: string | null;
  updatedAt: Date | null;
  stale: boolean;
  onRetry: () => void;
}) {
  const { tenant, handleAuthError } = useAuth();
  // Older pages are kept per first-page snapshot; a refreshed first page resets them.
  const [older, setOlder] = useState<{
    base: string;
    items: FeedItem[];
    next: string | null;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const base = feed?.generated_at ?? "";
  const extra = older?.base === base ? older : null;
  const items = [...(feed?.items ?? []), ...(extra?.items ?? [])];
  const next = extra ? extra.next : (feed?.next_before ?? null);

  async function more() {
    if (!tenant || !next) return;
    setLoading(true);
    setMoreError(null);
    try {
      const page = await api.dashboard.activity(tenant.id, next);
      setOlder({ base, items: [...(extra?.items ?? []), ...page.items], next: page.next_before });
    } catch (err) {
      if (!handleAuthError(err)) setMoreError(describeError(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <Panel
      title="Recent activity"
      icon={<History size={16} />}
      actions={<UpdatedAt at={updatedAt} stale={stale} />}
    >
      {error && !feed ? (
        <ErrorState
          title="Couldn’t load activity"
          description={error}
          onRetry={onRetry}
          className="py-6"
        />
      ) : !feed ? (
        <div className="flex flex-col gap-2" aria-busy="true">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-9" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          compact
          title="No activity yet"
          description="Workspace changes and team updates appear here."
        />
      ) : (
        <>
          <ol
            aria-label="Recent workspace activity"
            className="relative flex flex-col gap-3 border-l border-panel-border pl-4"
          >
            {items.map((i) => (
              <li key={i.id} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute top-1.5 -left-[21px] size-2.5 rounded-full border-2 border-panel-surface bg-secondary"
                />
                <p className="text-[13.5px] leading-snug font-medium">{i.title}</p>
                <p className="text-xs text-panel-muted">
                  {i.detail ? <>{i.detail} · </> : null}
                  <time dateTime={i.created_at} title={new Date(i.created_at).toLocaleString()}>
                    {relativeTime(i.created_at)}
                  </time>
                </p>
              </li>
            ))}
          </ol>
          <div className="mt-3 flex justify-center">
            {moreError ? (
              <p role="alert" className="text-xs text-danger-ink">
                {moreError}
              </p>
            ) : null}
            {next ? (
              <Button size="sm" variant="secondary" loading={loading} onClick={() => void more()}>
                Load older
              </Button>
            ) : (
              <p className="text-xs text-panel-muted">Beginning of workspace history</p>
            )}
          </div>
        </>
      )}
    </Panel>
  );
}
