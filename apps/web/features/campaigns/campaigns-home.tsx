"use client";

import { LayoutTemplate, Megaphone, Plus, Settings2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
  Tabs,
} from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { DialingLimits } from "@/features/execution/dialing-limits";
import { relativeTime } from "@/features/dashboard/format";
import { api } from "@/lib/api/client";
import type { CampaignPolicy } from "@/lib/api/contracts";

export function useCampaigns() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const cs = useMemo(() => (tid ? api.campaigns(tid) : null), [tid]);
  return {
    tid,
    cs,
    can: {
      view: canTenant("campaigns.view"),
      manage: canTenant("campaigns.manage"),
      approve: canTenant("campaigns.approve"),
      operate: canTenant("campaigns.operate"),
      export: canTenant("campaigns.export"),
      settings: canTenant("campaigns.settings"),
    },
  };
}

export const TYPE_LABEL: Record<string, string> = {
  ai_outbound: "AI outbound",
  human_assisted: "Human-assisted",
  hybrid: "Hybrid",
  follow_up: "Follow-up",
  survey: "Survey / feedback",
  reminder: "Reminder",
};

export const CSTATUS_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  draft: "neutral",
  validating: "info",
  needs_changes: "warning",
  ready: "info",
  pending_approval: "warning",
  approved: "success",
  scheduled: "success",
  active: "info",
  paused: "warning",
  completed: "neutral",
  cancelled: "danger",
  archived: "neutral",
};

const TABS = ["overview", "list", "templates", "settings", "dialing"] as const;

export function CampaignsHome() {
  const { can } = useCampaigns();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab = (TABS as readonly string[]).includes(raw ?? "") ? (raw as string) : "overview";
  const setTab = (id: string) => router.replace(`${pathname}?tab=${id}`, { scroll: false });
  if (!can.view)
    return (
      <EmptyState
        title="Campaigns aren't available for your role"
        description="Ask a workspace admin for access."
      />
    );
  return (
    <Tabs
      label="Campaign sections"
      surface="shell"
      value={tab}
      onValueChange={setTab}
      items={[
        { id: "overview", label: "Overview", content: <Overview /> },
        { id: "list", label: "Campaigns", content: <CampaignList /> },
        { id: "templates", label: "Templates", content: <Templates /> },
        { id: "settings", label: "Policy", content: <PolicyForm /> },
        { id: "dialing", label: "Dialing limits", content: <DialingLimits /> },
      ]}
    />
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-[var(--radius-md)] border border-panel-border p-3">
      <p className="text-xs text-panel-muted">{label}</p>
      <p className="text-xl font-semibold tabular">{value}</p>
    </div>
  );
}

function Overview() {
  const { tid, cs } = useCampaigns();
  const ov = useResource(
    tid ? `${tid}:campaigns:overview` : null,
    useCallback((s: AbortSignal) => cs!.overview({ signal: s }), [cs]),
  );
  if (ov.error)
    return (
      <ErrorState title="Couldn’t load campaigns" description={ov.error} onRetry={ov.reload} />
    );
  if (!ov.data) return <Skeleton className="h-48" />;
  const d = ov.data;
  const n = (k: string) => d.by_status[k] ?? 0;
  return (
    <div className="flex flex-col gap-4">
      <Panel title="Campaigns" icon={<Megaphone size={16} />}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Stat label="Total" value={d.total} />
          <Stat label="Draft" value={n("draft")} />
          <Stat label="Needs changes" value={n("needs_changes")} />
          <Stat label="Awaiting approval" value={n("pending_approval")} />
          <Stat label="Approved / scheduled" value={n("approved") + n("scheduled")} />
          <Stat label="Paused" value={n("paused")} />
        </div>
        <p className="mt-3 text-sm">
          Audience snapshots: <strong>{d.audience.eligible}</strong> eligible ·{" "}
          {d.audience.excluded} excluded (consent, DNC, duplicates and suppression).
        </p>
        <FormAlert tone="info">{d.execution.reason}</FormAlert>
      </Panel>
      <Panel title="Recent activity">
        {d.recent.length ? (
          <ul className="flex flex-col gap-1.5 text-sm">
            {d.recent.map((r, i) => (
              <li key={i} className="flex flex-wrap justify-between gap-2">
                <span>
                  <Link
                    className="font-medium hover:text-primary-ink"
                    href={`/campaigns/${r.campaign_id}`}
                  >
                    {r.campaign}
                  </Link>{" "}
                  · {r.action.replace(/_/g, " ")}
                  {r.to ? ` → ${r.to.replace(/_/g, " ")}` : ""}
                </span>
                <span className="text-xs text-panel-muted">{relativeTime(r.at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-panel-muted">No campaign activity yet.</p>
        )}
      </Panel>
    </div>
  );
}

function CampaignList() {
  const { tid, cs, can } = useCampaigns();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const qs = new URLSearchParams();
  if (status) qs.set("status", status);
  if (type) qs.set("type", type);
  if (q.trim()) qs.set("q", q.trim());
  const key = qs.toString();
  const list = useResource(
    tid ? `${tid}:campaigns:list:${key}` : null,
    useCallback((s: AbortSignal) => cs!.list(new URLSearchParams(key), { signal: s }), [cs, key]),
  );
  return (
    <Panel
      title="Campaigns"
      icon={<Megaphone size={16} />}
      actions={
        <Button
          size="sm"
          leadingIcon={<Plus size={14} />}
          disabledReason={can.manage ? undefined : "Needs the campaigns manage permission."}
          onClick={() => setOpen(true)}
        >
          New campaign
        </Button>
      }
    >
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
        <Input label="Search" value={q} onChange={(e) => setQ(e.target.value)} maxLength={80} />
        <Select
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "", label: "All (not archived)" },
            ...Object.keys(CSTATUS_TONE).map((s) => ({ value: s, label: s.replace(/_/g, " ") })),
          ]}
        />
        <Select
          label="Type"
          value={type}
          onChange={(e) => setType(e.target.value)}
          options={[
            { value: "", label: "All types" },
            ...Object.entries(TYPE_LABEL).map(([v, l]) => ({ value: v, label: l })),
          ]}
        />
      </div>
      {list.error ? (
        <ErrorState
          title="Couldn’t load campaigns"
          description={list.error}
          onRetry={list.reload}
        />
      ) : !list.data ? (
        <Skeleton className="h-40" />
      ) : (
        <TableShell
          caption="Campaigns"
          columns={[
            { key: "name", header: "Campaign" },
            { key: "status", header: "Status", width: "w-[9rem]" },
            { key: "agent", header: "Agent", className: "hidden md:table-cell" },
            {
              key: "aud",
              header: "Eligible / total",
              className: "hidden sm:table-cell",
              width: "w-[8rem]",
            },
            { key: "upd", header: "Updated", align: "right", width: "w-[7rem]" },
          ]}
          isEmpty={list.data.length === 0}
          empty={
            <EmptyState
              compact
              title="No campaigns yet"
              description="Create one, choose its audience and agent, then validate and request approval."
            />
          }
        >
          {list.data.map((c) => (
            <tr key={c.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2">
                <Link href={`/campaigns/${c.id}`} className="font-medium hover:text-primary-ink">
                  {c.name}
                </Link>
                <p className="text-xs text-panel-muted">
                  {TYPE_LABEL[c.campaign_type] ?? c.campaign_type}
                  {c.timezone ? ` · ${c.timezone}` : ""}
                </p>
              </td>
              <td className="px-2 py-2">
                <Badge tone={CSTATUS_TONE[c.status] ?? "neutral"}>
                  {c.status.replace(/_/g, " ")}
                </Badge>
                {c.validation_status ? (
                  <p className="text-[11px] text-panel-muted">validation {c.validation_status}</p>
                ) : null}
              </td>
              <td className="hidden px-2 py-2 text-xs md:table-cell">
                {c.agent_name ? `${c.agent_name} v${c.agent_version}` : "—"}
              </td>
              <td className="hidden px-2 py-2 tabular sm:table-cell">
                {c.audience_total === null ? "—" : `${c.audience_eligible} / ${c.audience_total}`}
              </td>
              <td className="px-2 py-2 text-right text-xs text-panel-muted">
                {relativeTime(c.updated_at)}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
      <CreateCampaign
        open={open}
        onClose={() => setOpen(false)}
        onCreated={(id) => router.push(`/campaigns/${id}`)}
      />
    </Panel>
  );
}

function CreateCampaign({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const { cs } = useCampaigns();
  const [name, setName] = useState("");
  const [type, setType] = useState("ai_outbound");
  const [objective, setObjective] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const c = await cs!.create({
        name: name.trim(),
        campaign_type: type,
        objective: objective.trim(),
      });
      onCreated(c.id);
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
      title="New campaign"
      description="Starts as a draft. Nothing is contacted until it is approved and run by the auto dialer."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <Input
          label="Campaign name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          required
        />
        <Select
          label="Type"
          value={type}
          onChange={(e) => setType(e.target.value)}
          options={Object.entries(TYPE_LABEL).map(([v, l]) => ({ value: v, label: l }))}
        />
        <Input
          label="Objective"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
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
            disabledReason={name.trim().length < 3 ? "Enter a name (3+ characters)." : undefined}
          >
            Create
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Templates() {
  const { tid, cs, can } = useCampaigns();
  const router = useRouter();
  const [tick, setTick] = useState(0);
  const list = useResource(
    tid ? `${tid}:campaign-templates:${tick}` : null,
    useCallback((s: AbortSignal) => cs!.templates({ signal: s }), [cs]),
  );
  const [error, setError] = useState<string | null>(null);
  return (
    <Panel title="Templates" icon={<LayoutTemplate size={16} />}>
      <p className="mb-3 text-sm text-panel-muted">
        Save a template from any campaign (Campaign → Monitor). Templates keep goals, filters,
        schedule and policies, never contact data.
      </p>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {!list.data ? (
        <Skeleton className="h-32" />
      ) : list.data.length === 0 ? (
        <EmptyState compact title="No templates yet" />
      ) : (
        <ul className="flex flex-col gap-2">
          {list.data.map((t) => (
            <li
              key={t.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-md)] border border-panel-border p-3"
            >
              <div>
                <p className="font-medium">{t.name}</p>
                <p className="text-xs text-panel-muted">
                  {TYPE_LABEL[t.campaign_type] ?? t.campaign_type} · v{t.version}
                </p>
              </div>
              <span className="flex gap-2">
                <Button
                  size="sm"
                  disabledReason={can.manage ? undefined : "Needs the campaigns manage permission."}
                  onClick={async () => {
                    setError(null);
                    try {
                      const c = await cs!.applyTemplate(
                        t.id,
                        `${t.name} ${new Date().toISOString().slice(0, 10)}`,
                      );
                      router.push(`/campaigns/${c.id}`);
                    } catch (err) {
                      setError(describeError(err));
                    }
                  }}
                >
                  Use template
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabledReason={can.manage ? undefined : "Needs the campaigns manage permission."}
                  onClick={async () => {
                    await cs!.archiveTemplate(t.id);
                    setTick((x) => x + 1);
                  }}
                >
                  Archive
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function PolicyForm() {
  const { tid, cs, can } = useCampaigns();
  const [tick, setTick] = useState(0);
  const pol = useResource(
    tid ? `${tid}:campaign-policy:${tick}` : null,
    useCallback((s: AbortSignal) => cs!.policy({ signal: s }), [cs]),
  );
  if (!pol.data) return <Skeleton className="h-40" />;
  return (
    <PolicyEditor
      key={pol.data.policy_version}
      p={pol.data}
      readOnly={!can.settings}
      onSaved={() => setTick((x) => x + 1)}
    />
  );
}

function PolicyEditor({
  p,
  readOnly,
  onSaved,
}: {
  p: CampaignPolicy;
  readOnly: boolean;
  onSaved: () => void;
}) {
  const { cs } = useCampaigns();
  const [v, setV] = useState(p.policy);
  const [msg, setMsg] = useState<string | null>(null);
  const set = <K extends keyof typeof v>(k: K, val: (typeof v)[K]) =>
    setV((x) => ({ ...x, [k]: val }));
  return (
    <Panel
      title={`Workspace campaign policy · v${p.policy_version}`}
      icon={<Settings2 size={16} />}
    >
      <div className="grid max-w-3xl grid-cols-1 gap-3 md:grid-cols-2">
        <Checkbox
          label="Campaigns need approval"
          checked={v.require_approval}
          disabled={readOnly}
          onChange={(e) => set("require_approval", e.target.checked)}
        />
        <Checkbox
          label="Allow approving your own campaign"
          checked={v.allow_self_approval}
          disabled={readOnly}
          onChange={(e) => set("allow_self_approval", e.target.checked)}
        />
        <Input
          label="Approval only from this audience size (0 = always)"
          type="number"
          min={0}
          value={String(v.approval_min_audience)}
          disabled={readOnly}
          onChange={(e) => set("approval_min_audience", Number(e.target.value) || 0)}
        />
        <Select
          label="Testing Lab evidence"
          value={v.test_evidence}
          disabled={readOnly}
          onChange={(e) => set("test_evidence", e.target.value)}
          options={[
            { value: "off", label: "Not checked" },
            { value: "warn", label: "Warn when missing / failed" },
            { value: "block", label: "Block when missing / failed" },
          ]}
        />
        <Input
          label="Evidence max age (days)"
          type="number"
          min={1}
          max={365}
          value={String(v.test_evidence_max_age_days)}
          disabled={readOnly}
          onChange={(e) => set("test_evidence_max_age_days", Number(e.target.value) || 30)}
        />
        <Select
          label="Unknown contact time zone"
          value={v.unknown_timezone}
          disabled={readOnly}
          onChange={(e) => set("unknown_timezone", e.target.value)}
          options={[
            { value: "review", label: "Hold for review (not eligible)" },
            { value: "exclude", label: "Exclude" },
          ]}
        />
        <Checkbox
          label="Exclude people already in another live campaign"
          checked={v.exclude_overlap}
          disabled={readOnly}
          onChange={(e) => set("exclude_overlap", e.target.checked)}
        />
        <div className="grid grid-cols-2 gap-2">
          <Input
            label="Earliest contact (local)"
            value={v.earliest}
            disabled={readOnly}
            onChange={(e) => set("earliest", e.target.value)}
          />
          <Input
            label="Latest contact (local)"
            value={v.latest}
            disabled={readOnly}
            onChange={(e) => set("latest", e.target.value)}
          />
        </div>
      </div>
      <p className="mt-2 text-xs text-panel-muted">
        Platform limit: 08:00–21:00 contact local time. Consent, DNC and opt-out rules are fixed and
        cannot be relaxed.
      </p>
      {msg ? <FormAlert tone="error">{msg}</FormAlert> : null}
      <div className="mt-3">
        <Button
          disabledReason={readOnly ? "Needs the campaigns settings permission." : undefined}
          onClick={async () => {
            setMsg(null);
            try {
              await cs!.savePolicy(v);
              onSaved();
            } catch (err) {
              setMsg(describeError(err));
            }
          }}
        >
          Save policy
        </Button>
      </div>
    </Panel>
  );
}
