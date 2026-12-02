"use client";

import { Save, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import { Device, Lamp, Readout } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import { EmergencyStop } from "@/components/device/switches";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Skeleton,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import type { ExecLimits } from "@/lib/api/contracts";

import { useExecution } from "./execution-console";

/** Workspace dialing limits (real, enforced by the dispatch worker) + emergency stop. */
export function DialingLimits() {
  const { tid, ex, can } = useExecution();
  // Lives here so a confirmation survives the form remounting on the new version.
  const [notice, setNotice] = useState<string | null>(null);
  const res = useResource(
    tid ? `${tid}:exec-limits` : null,
    useCallback((s: AbortSignal) => ex!.limits({ signal: s }), [ex]),
  );
  if (!can.view)
    return (
      <EmptyState
        title="Dialing limits aren't available for your role"
        description="Ask a workspace admin for the campaign execution view permission."
      />
    );
  if (res.error && !res.data) return <ErrorState description={res.error} onRetry={res.reload} />;
  if (!res.data) return <Skeleton className="h-64" />;
  return (
    <LimitsForm
      key={res.data.version}
      limits={res.data}
      onSaved={(msg) => {
        setNotice(msg);
        res.reload();
      }}
      notice={notice}
    />
  );
}

function LimitsForm({
  limits,
  onSaved,
  notice,
}: {
  limits: ExecLimits;
  onSaved: (message: string) => void;
  notice: string | null;
}) {
  const { ex, can } = useExecution();
  const [conc, setConc] = useState(limits.max_concurrent_calls);
  const [prov, setProv] = useState(limits.provider_max_concurrency);
  const [rate, setRate] = useState(limits.dispatch_per_minute);
  const [dest, setDest] = useState(limits.sandbox_destinations.filter(Boolean).join(", "));
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const done = notice;
  const [stopOpen, setStopOpen] = useState(false);
  const [reason, setReason] = useState("");
  const readOnly = !can.limits;
  const masked = limits.sandbox_destinations.some((d) => d?.includes("•"));
  const dirty =
    conc !== limits.max_concurrent_calls ||
    prov !== limits.provider_max_concurrency ||
    rate !== limits.dispatch_per_minute ||
    (!masked && dest !== limits.sandbox_destinations.filter(Boolean).join(", "));

  async function save() {
    setBusy("save");
    setErr(null);
    try {
      await ex!.saveLimits({
        version: limits.version,
        max_concurrent_calls: conc,
        provider_max_concurrency: prov,
        dispatch_per_minute: rate,
        ...(masked
          ? {}
          : {
              sandbox_destinations: dest
                .split(/[\s,]+/)
                .map((x) => x.trim())
                .filter(Boolean),
            }),
      });
      onSaved("Limits saved. They apply from the worker's next dispatch decision.");
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  async function emergency(active: boolean) {
    setBusy(active ? "stop" : "clear");
    setErr(null);
    try {
      const r = await ex!.emergency(active, active ? reason.trim() : null);
      setStopOpen(false);
      onSaved(
        active
          ? `Emergency stop active. ${r.runs_paused} run(s) paused; calls in progress were hung up where the provider allows.`
          : "Emergency stop cleared. Paused runs stay paused until someone resumes each one.",
      );
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
      <Device
        title="Dialing limits"
        subtitle="Never raised automatically; the platform ceiling applies on top"
        status={<Lamp on={limits.emergency_stop} label="Emergency stop" tone="bad" />}
      >
        <div className="flex flex-wrap justify-center gap-6">
          <Knob
            label="Workspace calls"
            value={conc}
            min={1}
            max={50}
            defaultValue={2}
            onChange={setConc}
            disabled={readOnly}
            minLabel="1"
            maxLabel="50"
            hint="Concurrent campaign calls across the whole workspace."
          />
          <Knob
            label="Per provider"
            value={prov}
            min={1}
            max={50}
            defaultValue={2}
            onChange={setProv}
            disabled={readOnly}
            minLabel="1"
            maxLabel="50"
            hint="Concurrent calls on one telephony provider account. Keep within your provider's limits."
          />
          <Knob
            label="Dispatch / min"
            value={rate}
            min={1}
            max={60}
            defaultValue={6}
            onChange={setRate}
            disabled={readOnly}
            minLabel="1"
            maxLabel="60"
            hint="New calls started per minute in this workspace."
          />
        </div>
        <div className="mt-3 grid grid-cols-3 gap-2">
          <Readout label="Platform cap" value={String(limits.platform.max_concurrency)} />
          <Readout label="Live runs" value={String(limits.live_runs?.length ?? 0)} />
          <Readout label="Version" value={String(limits.version)} />
        </div>
      </Device>
      <Panel title="Sandbox & emergency" icon={<ShieldCheck size={16} />}>
        <Input
          label="Sandbox test destinations (E.164, comma separated)"
          value={masked ? limits.sandbox_destinations.join(", ") : dest}
          onChange={(e) => setDest(e.target.value)}
          disabled={readOnly || masked}
          hint={
            masked
              ? "Numbers are masked for your role."
              : "Sandbox runs call ONLY these numbers (your own test phones). Max 20."
          }
        />
        <div className="mt-3 flex flex-wrap gap-2">
          <Button
            leadingIcon={<Save size={14} />}
            loading={busy === "save"}
            onClick={save}
            disabledReason={
              readOnly ? "Needs the dialing limits permission." : dirty ? undefined : "No changes."
            }
          >
            Save limits
          </Button>
          {limits.emergency_stop ? (
            <Button
              variant="secondary"
              loading={busy === "clear"}
              onClick={() => emergency(false)}
              disabledReason={
                can.limits
                  ? undefined
                  : "Only admins with the dialing limits permission can clear it."
              }
            >
              Clear emergency stop
            </Button>
          ) : (
            <EmergencyStop
              label="Stop all dialing"
              engaged={false}
              onPress={() => {
                setReason("");
                setStopOpen(true);
              }}
              disabledReason={can.stop ? undefined : "Needs the emergency stop permission."}
            />
          )}
        </div>
        {limits.emergency_stop ? (
          <p className="mt-3 text-sm">
            <Badge tone="danger">Stopped</Badge> {limits.emergency_reason ?? ""}
          </p>
        ) : null}
        {limits.live_runs?.length ? (
          <ul className="mt-3 text-sm" aria-label="Live runs">
            {limits.live_runs.map((r) => (
              <li key={r.id}>
                <Link className="underline" href={`/campaigns/${r.campaign_id}/execution`}>
                  Campaign run
                </Link>{" "}
                · {r.status.replace(/_/g, " ")}
              </li>
            ))}
          </ul>
        ) : null}
        {err ? (
          <div className="mt-3">
            <FormAlert tone="error">{err}</FormAlert>
          </div>
        ) : null}
        {done ? (
          <p className="mt-3 text-sm text-success-ink" role="status">
            {done}
          </p>
        ) : null}
      </Panel>
      <Dialog
        open={stopOpen}
        onClose={() => setStopOpen(false)}
        title="Stop all dialing in this workspace?"
        description="Every live campaign run is paused at once and calls in progress are hung up (where the provider supports it). Dialing stays stopped until an admin clears it, and each run must then be resumed deliberately."
      >
        <div className="flex flex-col gap-3">
          <Input
            label="Reason (required, audited)"
            value={reason}
            maxLength={300}
            onChange={(e) => setReason(e.target.value)}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setStopOpen(false)}>
              Back
            </Button>
            <Button
              variant="danger"
              loading={busy === "stop"}
              onClick={() => emergency(true)}
              disabledReason={reason.trim() ? undefined : "Give a reason."}
            >
              Stop all dialing
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
