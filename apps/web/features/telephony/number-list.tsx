"use client";

import { Hash } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Skeleton,
  TableShell,
  Toggle,
  useToast,
} from "@/components/ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import type { PhoneNumber } from "@/lib/api/contracts";

import { NUMBER_STATUS_TONE } from "./labels";
import { useTelephony } from "./use-telephony";

export function NumberList() {
  const { tid, tel, can } = useTelephony();
  const { notify } = useToast();
  const nums = useResource(
    tid && `${tid}:tel-numbers`,
    useCallback((s: AbortSignal) => tel!.numbers({ signal: s }), [tel]),
  );
  const [editing, setEditing] = useState<string | null>(null);
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  async function patch(
    n: PhoneNumber,
    body: Parameters<NonNullable<typeof tel>["updateNumber"]>[1],
  ) {
    if (!tel || !nums.data) return;
    setBusy(n.id);
    try {
      const updated = await tel.updateNumber(n.id, body);
      nums.setData(nums.data.map((x) => (x.id === n.id ? updated : x)));
      setEditing(null);
    } catch (err) {
      notify({ title: "Couldn’t update number", description: describeError(err), tone: "error" });
    } finally {
      setBusy(null);
    }
  }

  if (nums.error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load numbers" description={nums.error} onRetry={nums.reload} />
      </Panel>
    );
  if (!nums.data) return <Skeleton className="h-64 rounded-[var(--radius-lg)]" />;
  if (nums.data.length === 0)
    return (
      <Panel>
        <EmptyState
          icon={<Hash size={22} />}
          title="No phone numbers yet"
          description={
            <>
              Numbers come from your carrier account. Connect and test a provider, then use{" "}
              <strong>Sync numbers</strong> on its page.{" "}
              <Link href="/telephony" className="text-primary-ink hover:underline">
                Go to providers
              </Link>
            </>
          }
        />
      </Panel>
    );

  const manageReason = can.manageNumbers ? undefined : "Requires permission to manage numbers.";
  return (
    <Panel title="Phone numbers" icon={<Hash size={16} />}>
      <TableShell
        caption="Phone numbers"
        columns={[
          { key: "number", header: "Number", width: "w-[11rem]" },
          { key: "label", header: "Label" },
          {
            key: "voice",
            header: "Outbound voice",
            width: "w-[8rem]",
            className: "hidden md:table-cell",
          },
          { key: "status", header: "Status", width: "w-[6.5rem]" },
          { key: "enabled", header: "Use for calls", width: "w-[7.5rem]", align: "right" },
        ]}
      >
        {nums.data.map((n) => {
          const toggleReason =
            manageReason ??
            (n.status !== "active"
              ? "This number is no longer on the provider account."
              : undefined);
          return (
            <tr key={n.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2 font-mono text-[13px] tabular">
                {n.number ?? "—"}
                {n.country ? <span className="ml-1 text-panel-muted">{n.country}</span> : null}
              </td>
              <td className="truncate px-2 py-2">
                {editing === n.id ? (
                  <form
                    className="flex items-end gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void patch(n, { display_label: label.trim() || null });
                    }}
                  >
                    <Input
                      label="Number label"
                      hideLabel
                      value={label}
                      maxLength={80}
                      autoFocus
                      onChange={(e) => setLabel(e.target.value)}
                    />
                    <Button size="sm" type="submit" loading={busy === n.id}>
                      Save
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      type="button"
                      onClick={() => setEditing(null)}
                    >
                      Cancel
                    </Button>
                  </form>
                ) : (
                  <span className="flex items-center gap-2">
                    <span className="truncate">
                      {n.display_label ?? <span className="text-panel-muted">No label</span>}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!!manageReason}
                      disabledReason={manageReason}
                      onClick={() => {
                        setEditing(n.id);
                        setLabel(n.display_label ?? "");
                      }}
                    >
                      Edit
                    </Button>
                  </span>
                )}
              </td>
              <td className="hidden px-2 py-2 md:table-cell">
                {n.capabilities.outbound ? "Yes" : <span className="text-panel-muted">No</span>}
              </td>
              <td className="px-2 py-2">
                <Badge tone={NUMBER_STATUS_TONE[n.status] ?? "neutral"}>{n.status}</Badge>
              </td>
              <td className="px-2 py-2 text-right">
                <Toggle
                  label={`Use ${n.number ?? "number"} for calls`}
                  hideLabel
                  checked={n.enabled}
                  disabled={!!toggleReason || busy === n.id}
                  disabledReason={toggleReason}
                  onCheckedChange={(v) => void patch(n, { enabled: v })}
                />
              </td>
            </tr>
          );
        })}
      </TableShell>
      {nums.data.some((n) => n.masked) ? (
        <p className="mt-3 text-xs text-panel-muted">Numbers are partially hidden for your role.</p>
      ) : null}
    </Panel>
  );
}
