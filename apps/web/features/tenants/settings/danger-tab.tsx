"use client";

import { hardNavigate } from "@/lib/utilities/hard-navigate";
import { Archive, LogOut } from "lucide-react";
import { useState } from "react";

import { Button, Dialog, Input, Panel, useToast } from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";

export function DangerTab() {
  const { tenant, canTenant, handleAuthError } = useAuth();
  const { notify } = useToast();
  const [dialog, setDialog] = useState<"leave" | "archive" | null>(null);
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  if (!tenant) return null;
  const isOwner = tenant.role === "owner";

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      hardNavigate("/workspaces"); // full reload: drop this workspace's state
    } catch (err) {
      setBusy(false);
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Action failed", description: describeError(err) });
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Leave workspace" icon={<LogOut size={16} />}>
        <p className="text-sm text-panel-muted">
          You lose access to {tenant.name} immediately.
          {isOwner
            ? " If you are the only owner, transfer ownership from the Members tab first."
            : ""}
        </p>
        <div className="mt-3">
          <Button variant="secondary" onClick={() => setDialog("leave")}>
            Leave {tenant.name}
          </Button>
        </div>
      </Panel>
      {canTenant("tenant.delete") ? (
        <Panel title="Archive workspace" icon={<Archive size={16} />} className="border-danger/40">
          <p className="text-sm text-panel-muted">
            Archiving removes access for every member. Data is kept, not deleted, and KVL AI CALL
            support can restore an archived workspace. Permanent deletion is not available yet.
          </p>
          <div className="mt-3">
            <Button
              variant="danger"
              onClick={() => {
                setConfirm("");
                setDialog("archive");
              }}
            >
              Archive workspace
            </Button>
          </div>
        </Panel>
      ) : null}
      <Dialog
        open={dialog !== null}
        onClose={() => setDialog(null)}
        title={dialog === "archive" ? `Archive ${tenant.name}?` : `Leave ${tenant.name}?`}
        description={
          dialog === "archive"
            ? `Type ${tenant.slug} to confirm.`
            : "You will need a new invitation to come back."
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={busy}
              disabledReason={
                dialog === "archive" && confirm !== tenant.slug
                  ? "Type the workspace address to confirm"
                  : undefined
              }
              onClick={() =>
                void run(() =>
                  dialog === "archive"
                    ? api.archiveTenant(tenant.id, confirm)
                    : api.leaveTenant(tenant.id),
                )
              }
            >
              {dialog === "archive" ? "Archive workspace" : "Leave workspace"}
            </Button>
          </>
        }
      >
        {dialog === "archive" ? (
          <Input
            label="Workspace address"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            autoComplete="off"
          />
        ) : null}
      </Dialog>
    </div>
  );
}
