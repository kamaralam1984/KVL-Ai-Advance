"use client";

import { Crown, Users } from "lucide-react";
import { useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Panel,
  Select,
  Skeleton,
  TableShell,
  useToast,
} from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { Member } from "@/lib/api/contracts";

import { assignableRoles, canManageMember } from "../rank";
import { useTenantData } from "./use-tenant-data";

const loadMembers = (id: string) => api.members(id).then((r) => r.members);

type Pending = { kind: "remove" | "transfer"; member: Member } | null;

export function MembersTab() {
  const { tenant, canTenant, handleAuthError } = useAuth();
  const { notify } = useToast();
  const { data, error, reload, setData, tenantId } = useTenantData(loadMembers);
  const [busy, setBusy] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const manage = canTenant("tenant.members.manage");
  const myRole = tenant?.role ?? "viewer";

  async function act(id: string, fn: () => Promise<unknown>, success: string) {
    setBusy(id);
    try {
      const res = await fn();
      if (res && typeof res === "object" && "members" in res)
        setData((res as { members: Member[] }).members);
      else await reload();
      notify({ tone: "success", title: success });
      setPending(null);
      return true;
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Action failed", description: describeError(err) });
      return false;
    } finally {
      setBusy(null);
    }
  }

  if (error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load members" description={error} onRetry={reload} />
      </Panel>
    );
  if (!data || !tenantId)
    return (
      <Panel>
        <Skeleton className="h-40" />
      </Panel>
    );

  return (
    <Panel title={`Members (${data.length})`} icon={<Users size={16} />}>
      <TableShell
        caption="Workspace members"
        columns={[
          { key: "person", header: "Member" },
          { key: "role", header: "Role", width: "w-[9.5rem]" },
          {
            key: "status",
            header: "Status",
            width: "w-[6.5rem]",
            className: "hidden sm:table-cell",
          },
          {
            key: "actions",
            header: "Actions",
            width: "w-[13rem]",
            align: "right",
            className: "hidden md:table-cell",
          },
        ]}
        isEmpty={data.length === 0}
        empty={<EmptyState compact title="No members" />}
      >
        {data.map((m) => {
          const can = manage && canManageMember(myRole, m.role, m.is_you);
          return (
            <tr key={m.id} className="border-b border-panel-border/70 last:border-0">
              <td className="truncate px-2 py-2.5">
                <span className="font-medium">{m.full_name}</span>
                {m.is_you ? (
                  <Badge tone="info" className="ml-2">
                    You
                  </Badge>
                ) : null}
                <span className="block truncate text-xs text-panel-muted">{m.email}</span>
              </td>
              <td className="px-2 py-2.5">
                {can ? (
                  <Select
                    label={`Role for ${m.full_name}`}
                    hideLabel
                    value={m.role}
                    options={
                      assignableRoles(myRole, true).some((o) => o.value === m.role)
                        ? assignableRoles(myRole, true)
                        : [{ value: m.role, label: m.role_name }, ...assignableRoles(myRole, true)]
                    }
                    disabled={busy === m.id}
                    onChange={(e) =>
                      void act(
                        m.id,
                        () => api.updateMember(tenantId, m.id, { role: e.target.value }),
                        "Role updated",
                      )
                    }
                  />
                ) : (
                  <span className="inline-flex items-center gap-1.5">
                    {m.role === "owner" ? (
                      <Crown size={13} aria-hidden="true" className="text-warning-ink" />
                    ) : null}
                    {m.role_name}
                  </span>
                )}
              </td>
              <td className="hidden px-2 py-2.5 sm:table-cell">
                <Badge tone={m.status === "active" ? "success" : "warning"}>{m.status}</Badge>
              </td>
              <td className="hidden px-2 py-2.5 text-right md:table-cell">
                {can ? (
                  <div className="flex justify-end gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={busy === m.id}
                      onClick={() =>
                        void act(
                          m.id,
                          () =>
                            api.updateMember(tenantId, m.id, {
                              status: m.status === "active" ? "suspended" : "active",
                            }),
                          m.status === "active" ? "Member suspended" : "Member reactivated",
                        )
                      }
                    >
                      {m.status === "active" ? "Suspend" : "Reactivate"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setPending({ kind: "remove", member: m })}
                    >
                      Remove
                    </Button>
                    {myRole === "owner" && m.status === "active" && m.role !== "owner" ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setPending({ kind: "transfer", member: m })}
                      >
                        Make owner
                      </Button>
                    ) : null}
                  </div>
                ) : (
                  <span className="text-xs text-panel-muted">—</span>
                )}
              </td>
            </tr>
          );
        })}
      </TableShell>
      <p className="mt-3 text-xs text-panel-muted md:hidden">
        Member actions are available on wider screens.
      </p>
      <Dialog
        open={pending !== null}
        onClose={() => setPending(null)}
        title={
          pending?.kind === "transfer"
            ? `Transfer ownership to ${pending.member.full_name}?`
            : `Remove ${pending?.member.full_name ?? ""}?`
        }
        description={
          pending?.kind === "transfer"
            ? "They become the owner and you become an admin. Only an owner can undo this."
            : "They lose access to this workspace immediately. You can invite them again later."
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => setPending(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={pending !== null && busy === pending.member.id}
              onClick={() => {
                if (!pending) return;
                const m = pending.member;
                if (pending.kind === "remove")
                  void act(m.id, () => api.removeMember(tenantId, m.id), "Member removed");
                else
                  void act(
                    m.id,
                    () => api.transferOwnership(tenantId, m.id),
                    "Ownership transferred",
                  ).then((ok) => {
                    if (ok) window.location.reload(); // your own rights changed
                  });
              }}
            >
              {pending?.kind === "transfer" ? "Transfer ownership" : "Remove member"}
            </Button>
          </>
        }
      />
    </Panel>
  );
}
