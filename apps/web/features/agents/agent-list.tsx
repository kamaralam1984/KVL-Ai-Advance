"use client";

import { Bot, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";

import { STATUS_TONE } from "./types";
import { useAgents } from "./use-agents";

export function AgentList() {
  const router = useRouter();
  const { tid, agents, can } = useAgents();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(false);
  const list = useResource(
    tid && can.view ? `${tid}:agents:${status}` : null,
    useCallback((s: AbortSignal) => agents!.list(status || null, { signal: s }), [agents, status]),
  );
  if (!can.view) {
    return (
      <EmptyState
        title="AI agents aren't available for your role"
        description="Ask a workspace admin for access."
      />
    );
  }
  return (
    <Panel
      title="AI agents"
      icon={<Bot size={16} />}
      actions={
        <div className="flex items-end gap-2">
          <Select
            label="Status"
            hideLabel
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={[
              { value: "", label: "All (not archived)" },
              { value: "draft", label: "Draft" },
              { value: "published", label: "Published" },
              { value: "disabled", label: "Disabled" },
              { value: "archived", label: "Archived" },
            ]}
          />
          <Button
            size="sm"
            leadingIcon={<Plus size={14} />}
            disabledReason={
              can.manage ? undefined : "Creating agents needs the agents manage permission."
            }
            onClick={() => setOpen(true)}
          >
            New agent
          </Button>
        </div>
      }
    >
      {list.error ? (
        <ErrorState title="Couldn’t load agents" description={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Skeleton className="h-48" />
      ) : (
        <TableShell
          caption="AI agents"
          columns={[
            { key: "name", header: "Agent" },
            { key: "status", header: "Status", width: "w-[8rem]" },
            {
              key: "version",
              header: "Live version",
              width: "w-[8rem]",
              className: "hidden sm:table-cell",
            },
            { key: "draft", header: "Draft", className: "hidden md:table-cell" },
            { key: "updated", header: "Updated", align: "right", width: "w-[7rem]" },
          ]}
          isEmpty={list.data.length === 0}
          empty={
            <EmptyState
              compact
              title="No agents yet"
              description="Create an agent to configure who your AI caller is and how it behaves."
            />
          }
        >
          {list.data.map((a) => (
            <tr key={a.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2">
                <Link href={`/agents/${a.id}`} className="font-medium hover:text-primary-ink">
                  {a.name}
                </Link>
                {a.description ? <p className="text-xs text-panel-muted">{a.description}</p> : null}
              </td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[a.status] ?? "neutral"}>{a.status}</Badge>
              </td>
              <td className="hidden px-2 py-2 tabular sm:table-cell">
                {a.published_version_number ? `v${a.published_version_number}` : "—"}
              </td>
              <td className="hidden px-2 py-2 text-xs text-panel-muted md:table-cell">
                {a.published_version_number && a.draft_differs_from_published
                  ? "Unpublished changes"
                  : a.published_version_number
                    ? "Same as live"
                    : "Not published"}
                {a.validation_status ? ` · validation ${a.validation_status}` : ""}
              </td>
              <td className="px-2 py-2 text-right text-xs text-panel-muted">
                {relativeTime(a.updated_at)}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
      <CreateDialog
        open={open}
        onClose={() => setOpen(false)}
        onCreated={(id) => router.push(`/agents/${id}`)}
      />
    </Panel>
  );
}

function CreateDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const { agents } = useAgents();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!agents) return;
    setBusy(true);
    setError(null);
    try {
      const a = await agents.create({
        name: name.trim(),
        description: description.trim() || undefined,
      });
      onCreated(a.id);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="New agent"
      description="Starts as a draft with safe defaults. Nothing is live until you publish."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <Input
          label="Name (internal)"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={80}
          required
        />
        <Input
          label="Description"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={500}
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabledReason={name.trim().length < 2 ? "Enter a name (2+ characters)." : undefined}
          >
            Create
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
