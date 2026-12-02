"use client";

import { MailPlus } from "lucide-react";
import { type FormEvent, useState } from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
  useToast,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError, emailSchema } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import { formatDateTime } from "@/lib/utilities/format";

import { assignableRoles } from "../rank";
import { useTenantData } from "./use-tenant-data";

const loadInvitations = (id: string) => api.invitations(id).then((r) => r.invitations);

export function InvitationsTab() {
  const { tenant, handleAuthError } = useAuth();
  const { notify } = useToast();
  const { data, error, reload, setData, tenantId } = useTenantData(loadInvitations);
  const roles = assignableRoles(tenant?.role ?? "viewer");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<string>(roles.at(-1)?.value ?? "viewer");
  const [emailError, setEmailError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [revoking, setRevoking] = useState<string | null>(null);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!tenantId || sending) return;
    setFormError(null);
    const parsed = emailSchema.safeParse(email);
    if (!parsed.success) {
      setEmailError(parsed.error.issues[0]?.message);
      return;
    }
    setEmailError(undefined);
    setSending(true);
    try {
      setData((await api.invite(tenantId, { email: parsed.data, role })).invitations);
      setEmail("");
      notify({ tone: "success", title: "Invitation sent", description: parsed.data });
    } catch (err) {
      if (!handleAuthError(err)) setFormError(describeError(err));
    } finally {
      setSending(false);
    }
  }

  async function revoke(id: string) {
    if (!tenantId) return;
    setRevoking(id);
    try {
      await api.revokeInvitation(tenantId, id);
      await reload();
      notify({ tone: "success", title: "Invitation revoked" });
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t revoke", description: describeError(err) });
    } finally {
      setRevoking(null);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Panel title="Invite someone" icon={<MailPlus size={16} />}>
        <form
          onSubmit={onSubmit}
          noValidate
          className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_11rem_auto] sm:items-start"
          aria-busy={sending}
        >
          {formError ? (
            <FormAlert tone="error" className="sm:col-span-3">
              {formError}
            </FormAlert>
          ) : null}
          <Input
            label="Email address"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            error={emailError}
            autoComplete="off"
          />
          <Select
            label="Role"
            options={roles}
            value={role}
            onChange={(e) => setRole(e.target.value)}
          />
          <div className="sm:pt-[1.6rem]">
            <Button
              type="submit"
              loading={sending}
              disabledReason={roles.length === 0 ? "Your role cannot invite anyone" : undefined}
            >
              Send invitation
            </Button>
          </div>
        </form>
        <p className="mt-3 text-xs text-panel-muted">
          The link is valid for 7 days and works only for that email address. Re-inviting replaces
          the previous link. Ownership is transferred from the Members tab, not by invitation.
        </p>
      </Panel>
      <Panel title="Pending invitations">
        {error ? (
          <ErrorState title="Couldn’t load invitations" description={error} onRetry={reload} />
        ) : !data ? (
          <Skeleton className="h-20" />
        ) : (
          <TableShell
            caption="Pending invitations"
            columns={[
              { key: "email", header: "Email" },
              { key: "role", header: "Role", width: "w-[7rem]" },
              {
                key: "expires",
                header: "Expires",
                width: "w-[10.5rem]",
                className: "hidden sm:table-cell",
              },
              { key: "action", header: "Action", width: "w-[6rem]", align: "right" },
            ]}
            isEmpty={data.length === 0}
            empty={<EmptyState compact title="No pending invitations" />}
          >
            {data.map((i) => (
              <tr key={i.id} className="border-b border-panel-border/70 last:border-0">
                <td className="truncate px-2 py-2.5">
                  {i.email}
                  <span className="block text-xs text-panel-muted">
                    Invited by {i.invited_by ?? "a former member"}
                  </span>
                </td>
                <td className="px-2 py-2.5">{i.role_name}</td>
                <td className="hidden px-2 py-2.5 text-panel-muted sm:table-cell">
                  {i.expired ? <Badge tone="warning">Expired</Badge> : formatDateTime(i.expires_at)}
                </td>
                <td className="px-2 py-2.5 text-right">
                  <Button
                    size="sm"
                    variant="ghost"
                    loading={revoking === i.id}
                    onClick={() => void revoke(i.id)}
                  >
                    Revoke
                  </Button>
                </td>
              </tr>
            ))}
          </TableShell>
        )}
      </Panel>
    </div>
  );
}
