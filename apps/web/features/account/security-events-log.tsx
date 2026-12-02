"use client";

import { ScrollText } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Button, ErrorState, Panel, Select, Skeleton } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { SecurityEvent } from "@/lib/api/contracts";
import { EVENT_TYPES, eventLabel } from "@/lib/utilities/format";

import { SecurityEventTable } from "./account-security";

const FILTERS = [
  { value: "", label: "All events" },
  ...EVENT_TYPES.map((t) => ({ value: t, label: eventLabel(t) })),
];

export function SecurityEventsLog() {
  const { handleAuthError } = useAuth();
  const [eventType, setEventType] = useState("");
  const [events, setEvents] = useState<SecurityEvent[] | null>(null);
  const [nextBefore, setNextBefore] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  const load = useCallback(
    async (before?: string) => {
      setError(null);
      try {
        const page = await api.securityEvents({ before, eventType: eventType || undefined });
        setEvents((prev) => (before && prev ? [...prev, ...page.events] : page.events));
        setNextBefore(page.next_before);
      } catch (err) {
        if (!handleAuthError(err)) setError(describeError(err));
      }
    },
    [eventType, handleAuthError],
  );

  useEffect(() => {
    const id = setTimeout(() => {
      setEvents(null);
      void load();
    }, 0);
    return () => clearTimeout(id);
  }, [load]);

  async function more() {
    if (!nextBefore) return;
    setLoadingMore(true);
    await load(nextBefore);
    setLoadingMore(false);
  }

  return (
    <Panel
      title="Event log"
      icon={<ScrollText size={16} />}
      actions={
        <div className="w-48">
          <Select
            label="Filter by event type"
            hideLabel
            options={FILTERS}
            value={eventType}
            onChange={(e) => setEventType(e.target.value)}
          />
        </div>
      }
    >
      {error ? (
        <ErrorState
          title="Couldn’t load security events"
          description={error}
          onRetry={() => void load()}
        />
      ) : !events ? (
        <Skeleton className="h-40" />
      ) : (
        <>
          <SecurityEventTable events={events} caption="Security events" showUser />
          <div className="mt-3 flex justify-center">
            {nextBefore ? (
              <Button
                variant="secondary"
                size="sm"
                loading={loadingMore}
                onClick={() => void more()}
              >
                Load older events
              </Button>
            ) : events.length > 0 ? (
              <p className="text-xs text-panel-muted">End of log</p>
            ) : null}
          </div>
        </>
      )}
    </Panel>
  );
}
