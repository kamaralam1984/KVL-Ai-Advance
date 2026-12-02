"use client";

import { Star, Trash2 } from "lucide-react";
import { useCallback, useState } from "react";

import { Button, EmptyState, ErrorState, IconButton, Skeleton } from "@/components/ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import type { Favorite } from "@/lib/api/contracts";

import { useDialer } from "./use-dialer";

/** The user's own speed-dial list. Choosing one only fills the dialer — never calls. */
export function Favorites({
  onPick,
  current,
}: {
  onPick: (fav: Favorite) => void;
  /** The number currently in the dialer (validated E.164), offered for saving. */
  current: { e164: string; leadId: string | null; name: string | null } | null;
}) {
  const { tid, dialer, can } = useDialer();
  const favs = useResource(
    tid && can.favorites ? `${tid}:dialer-favorites` : null,
    useCallback((s: AbortSignal) => dialer!.favorites({ signal: s }), [dialer]),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!can.favorites) {
    return <p className="text-sm text-panel-muted">Favorites need the favorites permission.</p>;
  }
  const already = current && favs.data?.some((f) => f.destination === current.e164);

  async function save() {
    if (!dialer || !current) return;
    setBusy(true);
    setError(null);
    try {
      await dialer.addFavorite(
        current.leadId
          ? { lead_id: current.leadId }
          : { destination: current.e164, display_name: current.name ?? current.e164 },
      );
      favs.reload();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!dialer) return;
    setError(null);
    try {
      await dialer.removeFavorite(id);
      favs.reload();
    } catch (e) {
      setError(describeError(e));
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <Button
        size="sm"
        variant="secondary"
        leadingIcon={<Star size={15} />}
        loading={busy}
        disabledReason={
          !current
            ? "Enter a valid number in the dialer first."
            : already
              ? "This number is already a favorite."
              : undefined
        }
        onClick={save}
      >
        Save current number
      </Button>
      {error ? <p className="text-xs text-danger-ink">{error}</p> : null}
      {favs.error ? (
        <ErrorState
          title="Couldn’t load favorites"
          description={favs.error}
          onRetry={favs.reload}
        />
      ) : !favs.data ? (
        <Skeleton className="h-24" />
      ) : favs.data.length === 0 ? (
        <EmptyState
          compact
          title="No favorites yet"
          description="Saved numbers are private to you."
        />
      ) : (
        <ul className="flex flex-col gap-1" aria-label="Favorites">
          {favs.data.map((f) => (
            <li key={f.id} className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => onPick(f)}
                className="min-w-0 flex-1 rounded-[var(--radius-sm)] px-2 py-1.5 text-left hover:bg-panel-sunken"
                aria-label={`Use ${f.display_name} (${f.destination})`}
              >
                <span className="block truncate text-sm font-medium text-panel-text">
                  {f.display_name}
                </span>
                <span className="block font-mono text-xs text-panel-muted tabular-nums">
                  {f.destination}
                </span>
              </button>
              <IconButton
                label={`Remove ${f.display_name}`}
                icon={<Trash2 size={15} />}
                onClick={() => remove(f.id)}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
