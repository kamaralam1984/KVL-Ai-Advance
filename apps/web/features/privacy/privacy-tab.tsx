"use client";

import { useMemo, useState } from "react";

import { Device } from "@/components/device/device";
import { IndicatorLamp, KeySwitch } from "@/components/device/peripherals";
import {
  Badge,
  Button,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useAuth } from "@/features/auth/auth-provider";
import { useCcResource as useStableResource } from "@/features/call-center/use-call-center";
import { api } from "@/lib/api/client";
import type { DataRequest, PrivacyOverview } from "@/lib/api/contracts";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");
const STATUS_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  completed: "success",
  pending_approval: "warning",
  blocked: "warning",
  rejected: "neutral",
  failed: "danger",
};

/** Workspace privacy: retention, legal hold, data-subject requests (four-eyes), deletion evidence. */
export function PrivacyTab() {
  const { tenant, me } = useAuth();
  const tid = tenant?.id ?? null;
  const pv = useMemo(() => (tid ? api.privacy(tid) : null), [tid]);
  const ov = useStableResource<PrivacyOverview>(tid ? `privacy:${tid}` : null, (signal) =>
    pv!.overview({ signal }),
  );
  const reqs = useStableResource<DataRequest[]>(tid ? `privacy-req:${tid}` : null, (signal) =>
    pv!.requests({ signal }),
  );
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [ret, setRet] = useState<Record<string, string> | null>(null);
  const [holdReason, setHoldReason] = useState("");
  const [armed, setArmed] = useState(false);
  const [form, setForm] = useState({ kind: "access", lead_id: "", verification: "", reason: "" });

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ tone: "success", text: ok });
      ov.reload();
      reqs.reload();
    } catch (e) {
      setMsg({ tone: "error", text: describeError(e) });
    } finally {
      setBusy(false);
    }
  };

  if (ov.error) return <ErrorState title="Couldn't load privacy settings" description={ov.error} />;
  if (!ov.data || !pv) return <Skeleton className="h-64" />;
  const s = ov.data.settings;
  const r = ret ?? {
    transcript_retention_days: s.transcript_retention_days?.toString() ?? "",
    intelligence_retention_days: s.intelligence_retention_days?.toString() ?? "",
    call_metadata_retention_days: s.call_metadata_retention_days?.toString() ?? "",
  };
  const days = (v: string) => (v.trim() ? Number(v) : null);

  async function download(id: string) {
    const res = await pv!.downloadExport(id);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `data-request-${id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="flex flex-col gap-4">
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <Device
        title="Retention & legal hold"
        subtitle="Purges run in the background and leave evidence below. Empty = keep until deleted."
        status={
          <IndicatorLamp
            color={s.legal_hold ? "red" : "green"}
            on
            label={s.legal_hold ? "Legal hold ON" : "No legal hold"}
            blink={s.legal_hold}
          />
        }
      >
        <div className="kvl-plate grid gap-3 rounded-md bg-panel-surface p-3 text-panel-text sm:grid-cols-3">
          <Input
            label="Transcripts (days)"
            inputMode="numeric"
            value={r.transcript_retention_days}
            onChange={(e) => setRet({ ...r, transcript_retention_days: e.target.value })}
          />
          <Input
            label="AI results (days)"
            inputMode="numeric"
            value={r.intelligence_retention_days}
            onChange={(e) => setRet({ ...r, intelligence_retention_days: e.target.value })}
          />
          <Input
            label="Call numbers (days)"
            inputMode="numeric"
            hint="Older calls keep counts, lose numbers"
            value={r.call_metadata_retention_days}
            onChange={(e) => setRet({ ...r, call_metadata_retention_days: e.target.value })}
          />
          <p className="text-xs text-panel-muted sm:col-span-2">
            Recordings:{" "}
            {ov.data.recording_retention_days
              ? `${ov.data.recording_retention_days} days`
              : "kept until deleted"}{" "}
            (set in Call Center settings).
          </p>
          <div className="flex justify-end">
            <Button
              disabled={busy}
              onClick={() =>
                run(
                  () =>
                    pv.settings({
                      transcript_retention_days: days(r.transcript_retention_days!),
                      intelligence_retention_days: days(r.intelligence_retention_days!),
                      call_metadata_retention_days: days(r.call_metadata_retention_days!),
                    }),
                  "Retention saved.",
                )
              }
            >
              Save retention
            </Button>
          </div>
        </div>
        <div className="kvl-plate mt-3 flex flex-wrap items-end gap-4 rounded-md bg-panel-surface p-3 text-panel-text">
          <Input
            label="Reason (required)"
            value={holdReason}
            onChange={(e) => setHoldReason(e.target.value)}
          />
          <KeySwitch
            label={s.legal_hold ? "Arm release" : "Arm hold"}
            armed={armed}
            onArmedChange={setArmed}
          />
          <Button
            variant={s.legal_hold ? "secondary" : "danger"}
            disabled={!armed || busy || holdReason.trim().length < 5}
            onClick={() =>
              run(
                async () => {
                  await pv.settings({ legal_hold: !s.legal_hold, legal_hold_reason: holdReason });
                  setArmed(false);
                  setHoldReason("");
                },
                s.legal_hold
                  ? "Legal hold released."
                  : "Legal hold on: erasure and purges are paused.",
              )
            }
          >
            {s.legal_hold ? "Release legal hold" : "Place legal hold"}
          </Button>
          {s.legal_hold ? (
            <p className="text-xs text-panel-muted">
              Since {when(s.legal_hold_set_at)} — {s.legal_hold_reason}
            </p>
          ) : null}
        </div>
      </Device>

      <Panel title="Data-subject requests">
        <p className="mb-3 text-xs text-panel-muted">
          Access exports or erases one contact. A different admin must approve. Verify the
          person&apos;s identity first and record how.
        </p>
        <div className="grid gap-3 sm:grid-cols-4">
          <Select
            label="Type"
            value={form.kind}
            onChange={(e) => setForm({ ...form, kind: e.target.value })}
            options={[
              { value: "access", label: "Access (export)" },
              { value: "erasure", label: "Erasure" },
            ]}
          />
          <Input
            label="Contact (lead) ID"
            value={form.lead_id}
            onChange={(e) => setForm({ ...form, lead_id: e.target.value })}
          />
          <Input
            label="Identity verification"
            value={form.verification}
            onChange={(e) => setForm({ ...form, verification: e.target.value })}
          />
          <div className="flex items-end">
            <Button
              disabled={busy || form.lead_id.length < 30 || form.verification.length < 5}
              onClick={() =>
                run(
                  () => pv.createRequest({ ...form, reason: form.reason || null }),
                  "Request created; another admin must approve it.",
                )
              }
            >
              Create request
            </Button>
          </div>
        </div>
        <div className="mt-4">
          <TableShell
            caption="Requests"
            columns={[
              { key: "w", header: "Created", width: "w-40" },
              { key: "k", header: "Type", width: "w-24" },
              { key: "s", header: "Subject" },
              { key: "st", header: "Status", width: "w-36" },
              { key: "a", header: "", width: "w-56" },
            ]}
            isEmpty={(reqs.data ?? []).length === 0}
            empty="No requests yet."
          >
            {(reqs.data ?? []).map((q) => (
              <tr key={q.id} className="border-b border-panel-border align-top">
                <td className="py-1.5 text-xs">{when(q.created_at)}</td>
                <td className="py-1.5 text-xs">{q.kind}</td>
                <td className="py-1.5 text-xs">
                  {q.subject}
                  <span className="block text-panel-muted">{q.verification}</span>
                  {Object.keys(q.result).length ? (
                    <span className="block font-mono text-[11px] text-panel-muted">
                      {JSON.stringify(q.result)}
                    </span>
                  ) : null}
                </td>
                <td className="py-1.5">
                  <Badge tone={STATUS_TONE[q.status] ?? "neutral"}>
                    {q.status.replaceAll("_", " ")}
                  </Badge>
                </td>
                <td className="py-1.5 text-right">
                  {q.status === "pending_approval" && q.requested_by !== me.user.id ? (
                    <span className="flex justify-end gap-2">
                      <Button
                        size="sm"
                        variant={q.kind === "erasure" ? "danger" : "success"}
                        disabled={busy}
                        onClick={() => run(() => pv.decide(q.id, true), "Approved and executed.")}
                      >
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy}
                        onClick={() => run(() => pv.decide(q.id, false), "Rejected.")}
                      >
                        Reject
                      </Button>
                    </span>
                  ) : q.status === "pending_approval" ? (
                    <span className="text-xs text-panel-muted">Awaiting another admin</span>
                  ) : q.export_available ? (
                    <Button size="sm" variant="secondary" onClick={() => void download(q.id)}>
                      Download export
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </TableShell>
        </div>
      </Panel>

      <Panel title="Deletion evidence">
        <TableShell
          caption="Deletion jobs"
          columns={[
            { key: "w", header: "When", width: "w-44" },
            { key: "t", header: "Trigger", width: "w-28" },
            { key: "s", header: "Status", width: "w-40" },
            { key: "c", header: "Counts" },
          ]}
          isEmpty={ov.data.deletion_jobs.length === 0}
          empty="No purges yet."
        >
          {ov.data.deletion_jobs.map((j) => (
            <tr key={j.id} className="border-b border-panel-border">
              <td className="py-1.5 text-xs">{when(j.created_at)}</td>
              <td className="py-1.5 text-xs">{j.trigger}</td>
              <td className="py-1.5">
                <Badge
                  tone={
                    j.status === "completed"
                      ? "success"
                      : j.status === "failed"
                        ? "danger"
                        : "warning"
                  }
                >
                  {j.status.replaceAll("_", " ")}
                </Badge>
              </td>
              <td className="py-1.5 font-mono text-[11px]">
                {j.error ?? JSON.stringify(j.counts)}
              </td>
            </tr>
          ))}
        </TableShell>
      </Panel>

      <Panel title="Data classification">
        <ul className="flex flex-col gap-2 text-xs">
          {ov.data.classification.map((c) => (
            <li key={c.class}>
              <span className="font-semibold">{c.class}:</span> {c.examples}.{" "}
              <span className="text-panel-muted">{c.rules}.</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
