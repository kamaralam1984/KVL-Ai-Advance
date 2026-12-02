"use client";

import { useMemo, useState } from "react";

import { Device } from "@/components/device/device";
import {
  Fader,
  IndicatorLamp,
  KeySwitch,
  LcdMeter,
  SevenSegment,
  TowerLight,
} from "@/components/device/peripherals";
import { PushButton } from "@/components/device/switches";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Select,
  Skeleton,
  TableShell,
  Tabs,
  type TabItem,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useAuth } from "@/features/auth/auth-provider";
import { useCcResource as useStableResource } from "@/features/call-center/use-call-center";
import { api } from "@/lib/api/client";
import type {
  BillAdminOverview,
  BillAdminTenant,
  BillInvoice,
  BillInvoiceDetail,
  BillOverview,
  BillPlans,
  BillPreview,
  BillUsage,
  BillUsageDetail,
} from "@/lib/api/contracts";

export function money(minor: number, currency = "INR"): string {
  const sym =
    ({ INR: "₹", USD: "$", EUR: "€" } as Record<string, string>)[currency] ?? `${currency} `;
  return `${sym}${(minor / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

const day = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString() : "—");
const daysLeft = (iso: string | null | undefined) =>
  iso ? Math.max(0, Math.ceil((new Date(iso).getTime() - Date.now()) / 86_400_000)) : null;

const STATUS_TONE: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  active: "success",
  trialing: "info",
  cancel_at_period_end: "warning",
  past_due: "warning",
  grace_period: "warning",
  pending: "neutral",
  suspended: "danger",
  cancelled: "danger",
  expired: "danger",
  paused: "neutral",
  incomplete: "warning",
};
export const statusLabel = (s: string) => s.replaceAll("_", " ");

function useBilling() {
  const { tenant, canTenant, can } = useAuth();
  const tid = tenant?.id ?? null;
  const bl = useMemo(() => (tid ? api.billing(tid) : null), [tid]);
  return {
    tid,
    bl,
    can: {
      view: canTenant("billing.view"),
      manage: canTenant("billing.manage"),
      admin: can("billing.admin"),
      financial: can("billing.financial"),
    },
  };
}

export function BillingHome() {
  const { can } = useBilling();
  const [tab, setTab] = useState(can.view ? "overview" : "platform");
  if (!can.view && !can.admin)
    return (
      <EmptyState
        title="No access to billing"
        description="Billing is visible to workspace owners and admins."
      />
    );
  const items: TabItem[] = [
    ...(can.view
      ? [
          { id: "overview", label: "Subscription", content: <Overview /> },
          { id: "usage", label: "Usage", content: <Usage /> },
          { id: "plans", label: "Plans & add-ons", content: <Plans /> },
          { id: "invoices", label: "Invoices", content: <Invoices /> },
          { id: "profile", label: "Billing profile", content: <Profile /> },
        ]
      : []),
    ...(can.admin
      ? [{ id: "platform", label: "Platform billing", content: <PlatformBilling /> }]
      : []),
  ];
  const boxed = items.map((it) => ({
    ...it,
    content: (
      <div className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
        {it.content}
      </div>
    ),
  }));
  return <Tabs label="Billing" surface="shell" items={boxed} value={tab} onValueChange={setTab} />;
}

function useOverview() {
  const { tid, bl } = useBilling();
  return useStableResource<BillOverview>(tid ? `bill-ov:${tid}` : null, (signal) =>
    bl!.overview({ signal }),
  );
}

function Overview() {
  const { bl, can } = useBilling();
  const res = useOverview();
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (res.error) return <ErrorState title="Couldn't load billing" description={res.error} />;
  const d = res.data;
  if (!d) return <Skeleton className="h-64" />;
  const s = d.subscription;
  if (!s || !d.plan)
    return (
      <EmptyState
        title="No subscription"
        description="This workspace has no subscription. Paid features stay off until the KVL team sets one up."
      />
    );
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      setArmed(false);
      res.reload();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  const red = ["suspended", "cancelled", "expired"].includes(s.status);
  const amber = ["past_due", "grace_period", "cancel_at_period_end", "incomplete"].includes(
    s.status,
  );
  const left = daysLeft(s.trial_end ?? s.period_end);
  return (
    <div className="flex flex-col gap-4">
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      {s.restricted && s.reason ? <FormAlert tone="error">{s.reason}</FormAlert> : null}
      {d.recovery ? <FormAlert tone="info">{d.recovery}</FormAlert> : null}
      <Device
        title="Subscription panel"
        subtitle={`${d.plan.name} · v${d.plan.version} · ${d.plan.interval}ly`}
        status={<TowerLight label="Billing state" red={red} amber={amber} green={!red && !amber} />}
      >
        <div className="flex flex-wrap items-start gap-5">
          <LcdMeter
            label="Plan"
            value={d.plan.name}
            sub={`${d.plan.price_label} / ${d.plan.interval}`}
          />
          <LcdMeter
            label="State"
            value={statusLabel(s.status)}
            sub={s.restricted ? "paid features paused" : "paid features on"}
          />
          <SevenSegment
            label={s.trial_end ? "Trial days left" : "Days to renewal"}
            value={left}
            digits={3}
          />
          <SevenSegment
            label="Next invoice est. (₹)"
            value={Math.round((d.next_invoice_estimate_minor ?? 0) / 100)}
            digits={6}
          />
          <SevenSegment
            label="Overage so far (₹)"
            value={Math.round((d.projected_overage_minor ?? 0) / 100)}
            digits={6}
            color="#fbbf24"
          />
        </div>
        <div className="mt-4 flex flex-wrap gap-4">
          <IndicatorLamp color="blue" on={s.status === "trialing"} label="Trial" />
          <IndicatorLamp color="green" on={s.status === "active"} label="Active" />
          <IndicatorLamp
            color="amber"
            on={amber}
            label="Attention"
            blink={s.status === "grace_period"}
          />
          <IndicatorLamp color="red" on={red} label="Restricted" />
          <IndicatorLamp
            color="white"
            on={(d.open_invoices ?? []).length > 0}
            label="Invoice open"
          />
        </div>
        <ul className="mt-4 grid gap-x-6 gap-y-1 text-xs text-[var(--dev-muted)] sm:grid-cols-2">
          <li>
            Period: {day(s.period_start)} → {day(s.period_end)}
          </li>
          {s.trial_end ? (
            <li>Trial ends: {day(s.trial_end)} (included usage is a hard cap during the trial)</li>
          ) : null}
          {s.grace_until ? <li>Grace until: {day(s.grace_until)}</li> : null}
          <li>
            Usage as of {d.usage_as_of ? new Date(d.usage_as_of).toLocaleTimeString() : "—"} (live
            from call, AI and workflow records)
          </li>
        </ul>
      </Device>

      {d.pending_change ? (
        <div className="flex flex-wrap items-center gap-3 rounded-md border border-panel-border p-3 text-sm">
          <Badge tone="info">Pending</Badge>
          <span>
            Change to <b>{d.pending_change.name}</b>{" "}
            {d.pending_change.effective === "period_end"
              ? `on ${day(d.pending_change.effective_at)}`
              : "once the prorated invoice is paid"}
          </span>
          {can.manage ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => act(() => bl!.cancelChange())}
            >
              Keep current plan
            </Button>
          ) : null}
        </div>
      ) : null}

      <Device title="Entitlements" subtitle="What this plan allows (server-enforced)">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {(d.entitlements ?? []).map((e) => (
            <div
              key={e.key}
              className="flex items-center justify-between gap-2 rounded border border-[var(--dev-border)] px-2 py-1.5 text-xs"
            >
              <IndicatorLamp
                color={
                  e.type === "feature"
                    ? e.enabled
                      ? "green"
                      : "red"
                    : e.limit != null && (e.used ?? 0) >= e.limit
                      ? "amber"
                      : "green"
                }
                on
                label={e.label}
                size={10}
              />
              <span className="font-mono text-[var(--dev-text)]">
                {e.type === "feature"
                  ? e.enabled
                    ? "included"
                    : "not in plan"
                  : `${e.used ?? 0} / ${e.limit ?? "∞"}`}
                {e.source !== "plan" ? ` · ${e.source}` : ""}
              </span>
            </div>
          ))}
        </div>
      </Device>

      {can.manage ? (
        <Device title="Subscription controls" subtitle={d.policy?.cancellation}>
          <div className="flex flex-wrap items-end gap-6">
            {s.cancel_at_period_end ? (
              <PushButton
                label="Resume subscription"
                caption
                color="green"
                disabled={busy}
                onPress={() => act(() => bl!.resume())}
              />
            ) : (
              <>
                <KeySwitch
                  label="Arm cancellation"
                  armed={armed}
                  onArmedChange={setArmed}
                  disabled={s.restricted}
                  disabledReason={s.restricted ? "The subscription has already ended." : undefined}
                />
                <PushButton
                  label="Cancel at period end"
                  caption
                  color="red"
                  disabled={!armed || busy || s.restricted}
                  disabledReason={
                    s.restricted
                      ? "The subscription has already ended."
                      : !armed
                        ? "Turn the key to arm cancellation first."
                        : undefined
                  }
                  onPress={() => act(() => bl!.cancel(null))}
                />
              </>
            )}
          </div>
        </Device>
      ) : null}
    </div>
  );
}

function UsageGauge({ u }: { u: BillUsage }) {
  const pct = u.percent ?? 0;
  const color = pct >= 100 ? "#ef4444" : pct >= 80 ? "#f59e0b" : "#22c55e";
  return (
    <div className="flex flex-col gap-1">
      <div
        className="h-2.5 w-full overflow-hidden rounded-full border border-black/40 bg-[var(--dev-well)]"
        role="meter"
        aria-label={`${u.label} used`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.min(100, pct)}
      >
        <div style={{ width: `${Math.min(100, pct)}%`, background: color }} className="h-full" />
      </div>
      <span className="text-[10px] text-[var(--dev-muted)]">
        {u.included == null
          ? "not included in this plan"
          : `${pct}% of ${u.included.toLocaleString()} included`}
      </span>
    </div>
  );
}

function Usage() {
  const { tid, bl } = useBilling();
  const res = useOverview();
  const [meter, setMeter] = useState<string | null>(null);
  const det = useStableResource<BillUsageDetail>(
    tid && meter ? `bill-u:${tid}:${meter}` : null,
    (signal) => bl!.usage(meter!, { signal }),
  );
  if (res.error) return <ErrorState title="Couldn't load usage" description={res.error} />;
  const usage = res.data?.usage;
  if (!usage) return <Skeleton className="h-64" />;
  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Meters"
        subtitle="This billing period · counted from real records, never estimated"
      >
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {usage.map((u) => (
            <div
              key={u.meter}
              className="flex flex-col gap-2 rounded-md border border-[var(--dev-border)] p-3"
            >
              <div className="flex items-start justify-between gap-2">
                <LcdMeter
                  label={u.label}
                  value={u.used.toLocaleString()}
                  unit={u.unit}
                  sub={u.remaining != null ? `${u.remaining.toLocaleString()} left` : undefined}
                />
                <IndicatorLamp
                  color={
                    (u.percent ?? 0) >= 100 ? "red" : (u.percent ?? 0) >= 80 ? "amber" : "green"
                  }
                  on={u.included != null}
                  label={
                    u.policy === "hard"
                      ? "Hard limit"
                      : u.policy === "overage"
                        ? "Overage billed"
                        : u.policy === "soft"
                          ? "Soft limit"
                          : "Not billed"
                  }
                  size={10}
                  blink={(u.percent ?? 0) >= 100}
                />
              </div>
              <UsageGauge u={u} />
              <p className="text-[11px] text-[var(--dev-muted)]">{u.definition}</p>
              {u.policy === "overage" ? (
                <p className="text-[11px] text-[var(--dev-text)]">
                  Over included: {money(u.unit_price_minor)} per {u.unit} · so far{" "}
                  {money(u.overage_minor)}
                </p>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => setMeter(u.meter)}>
                Breakdown
              </Button>
            </div>
          ))}
        </div>
      </Device>
      {meter ? (
        det.error ? (
          <ErrorState title="Couldn't load breakdown" description={det.error} />
        ) : !det.data ? (
          <Skeleton className="h-32" />
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold">{det.data.label} — daily</h3>
            <div
              className="flex h-24 items-end gap-1"
              aria-label={`${det.data.label} per day`}
              role="img"
            >
              {det.data.trend.length === 0 ? (
                <p className="text-xs text-panel-muted">No usage recorded this period.</p>
              ) : (
                det.data.trend.map((p) => {
                  const max = Math.max(...det.data!.trend.map((x) => x.quantity), 1);
                  return (
                    <div
                      key={p.day}
                      title={`${p.day}: ${p.quantity}`}
                      className="w-4 rounded-t bg-amber-500"
                      style={{ height: `${(p.quantity / max) * 100}%` }}
                    />
                  );
                })
              )}
            </div>
            <TableShell
              caption="Usage events"
              columns={[
                { key: "at", header: "When" },
                { key: "src", header: "Source" },
                { key: "q", header: "Quantity", align: "right" },
              ]}
              isEmpty={det.data.events.length === 0}
              empty="No events yet."
            >
              {det.data.events.map((e, i) => (
                <tr key={i} className="border-b border-panel-border">
                  <td className="py-1.5">{new Date(e.occurred_at).toLocaleString()}</td>
                  <td className="py-1.5 font-mono text-xs">
                    {e.source_module} · {e.source_record_id?.slice(0, 8)}
                  </td>
                  <td className="py-1.5 text-right">
                    {e.quantity} {e.unit}
                  </td>
                </tr>
              ))}
            </TableShell>
          </div>
        )
      ) : null}
    </div>
  );
}

function Plans() {
  const { tid, bl, can } = useBilling();
  const ov = useOverview();
  const res = useStableResource<BillPlans>(tid ? `bill-plans:${tid}` : null, (signal) =>
    bl!.plans({ signal }),
  );
  const [pv, setPv] = useState<BillPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [qty, setQty] = useState<Record<string, number>>({});
  if (res.error) return <ErrorState title="Couldn't load plans" description={res.error} />;
  if (!res.data || !ov.data) return <Skeleton className="h-64" />;
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ tone: "error", text: describeError(e) });
    } finally {
      setBusy(false);
    }
  };
  const labels = res.data.entitlement_labels;
  const current = new Map((ov.data.addons ?? []).map((a) => [a.code, a.quantity]));
  return (
    <div className="flex flex-col gap-4">
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <div className="grid gap-4 lg:grid-cols-2">
        {res.data.plans.map((p) => (
          <Device
            key={p.code}
            title={p.name}
            subtitle={p.description ?? undefined}
            status={
              <IndicatorLamp
                color="green"
                on={!!p.current}
                label={p.current ? "Current plan" : "Available"}
              />
            }
          >
            <div className="flex flex-wrap items-end gap-4">
              <LcdMeter
                label="Price"
                value={p.price_label}
                unit={`/ ${p.interval}`}
                sub={p.trial_days ? `${p.trial_days}-day trial for new workspaces` : undefined}
              />
            </div>
            <ul className="mt-3 grid gap-1 text-xs sm:grid-cols-2">
              {Object.entries(p.entitlements).map(([k, v]) => (
                <li
                  key={k}
                  className="flex justify-between gap-2 border-b border-[var(--dev-border)] py-0.5"
                >
                  <span>{labels[k] ?? k}</span>
                  <span className="font-mono">
                    {v.type === "feature"
                      ? v.enabled
                        ? "✓"
                        : "—"
                      : v.limit == null
                        ? "unlimited"
                        : String(v.limit)}
                  </span>
                </li>
              ))}
              {Object.entries(p.meters).map(([k, m]) => (
                <li
                  key={k}
                  className="flex justify-between gap-2 border-b border-[var(--dev-border)] py-0.5"
                >
                  <span>{res.data!.meter_labels[k] ?? k}</span>
                  <span className="font-mono">
                    {String(m.included)} incl.
                    {m.policy === "overage"
                      ? ` · then ${money(Number(m.unit_price_minor))}`
                      : m.policy === "hard"
                        ? " · hard cap"
                        : ""}
                  </span>
                </li>
              ))}
            </ul>
            {can.manage && !p.current ? (
              <div className="mt-3">
                <PushButton
                  label={`Preview change to ${p.name}`}
                  caption
                  color="gold"
                  disabled={busy}
                  onPress={() => run(async () => setPv(await bl!.preview(p.code)))}
                />
              </div>
            ) : null}
          </Device>
        ))}
      </div>

      {pv ? (
        <Device title={`Change: ${pv.current.name} → ${pv.proposed.name}`} subtitle={pv.note}>
          <div className="flex flex-wrap gap-4">
            <LcdMeter label="Charge now" value={pv.charge_now_label} />
            <LcdMeter
              label="Effective"
              value={new Date(pv.effective_at).toLocaleDateString()}
              sub={pv.kind.replace("_", " ")}
            />
            <LcdMeter
              label="New price"
              value={pv.proposed.price_label}
              unit={`/ ${pv.proposed.interval}`}
            />
          </div>
          {pv.conflicts.length ? (
            <ul className="mt-3 flex flex-col gap-1 text-xs">
              {pv.conflicts.map((c) => (
                <li key={c.entitlement} className="text-amber-300">
                  {c.label}
                  {c.used != null ? ` (${c.used} in use, new limit ${c.limit})` : ""}: {c.effect}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="mt-4 flex flex-wrap gap-4">
            <PushButton
              label="Confirm change"
              caption
              color="green"
              disabled={busy}
              onPress={() =>
                run(async () => {
                  const out = await bl!.change(pv.proposed.code, pv.subscription_version);
                  setPv(null);
                  setMsg({
                    tone: "success",
                    text: out.invoice
                      ? `Invoice ${out.invoice.number} (${out.invoice.total_label}) issued. The change applies once it is paid.`
                      : "Plan change saved.",
                  });
                  ov.reload();
                  res.reload();
                })
              }
            />
            <PushButton
              label="Discard preview"
              caption
              color="red"
              disabled={busy}
              onPress={() => setPv(null)}
            />
          </div>
        </Device>
      ) : null}

      <Device title="Add-ons" subtitle="Added capacity applies now; billed from the next period">
        <div className="flex flex-wrap gap-6">
          {res.data.addons.map((a) => {
            const q = qty[a.code] ?? current.get(a.code) ?? 0;
            return (
              <div key={a.code} className="flex flex-col gap-2">
                <Fader
                  label={`${a.name} (${money(a.price_minor, a.currency)} each)`}
                  value={q}
                  min={0}
                  max={10}
                  onChange={(v) => setQty({ ...qty, [a.code]: v })}
                  format={(v) => `×${v}`}
                  disabled={!can.manage}
                />
                {can.manage ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy || q === (current.get(a.code) ?? 0)}
                    onClick={() =>
                      run(async () => {
                        await bl!.addon(a.code, q);
                        setMsg({ tone: "success", text: `${a.name}: quantity set to ${q}.` });
                        ov.reload();
                      })
                    }
                  >
                    Apply
                  </Button>
                ) : null}
              </div>
            );
          })}
        </div>
      </Device>
    </div>
  );
}

function Invoices() {
  const { tid, bl, can } = useBilling();
  const res = useStableResource<BillInvoice[]>(tid ? `bill-inv:${tid}` : null, (signal) =>
    bl!.invoices({ signal }),
  );
  const ov = useOverview();
  const cardOn = ov.data?.providers.stripe?.available ?? false;
  const [open, setOpen] = useState<string | null>(null);
  const det = useStableResource<BillInvoiceDetail>(
    tid && open ? `bill-invd:${tid}:${open}` : null,
    (signal) => bl!.invoice(open!, { signal }),
  );
  const [err, setErr] = useState<string | null>(null);
  if (res.error) return <ErrorState title="Couldn't load invoices" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      <TableShell
        caption="Invoices"
        columns={[
          { key: "n", header: "Number" },
          { key: "p", header: "Period" },
          { key: "s", header: "Status", width: "w-28" },
          { key: "t", header: "Total", align: "right" },
          { key: "a", header: "", width: "w-24" },
        ]}
        isEmpty={res.data.length === 0}
        empty="No invoices yet. Trials and the internal plan are never invoiced."
      >
        {res.data.map((i) => (
          <tr key={i.id} className="border-b border-panel-border">
            <td className="py-1.5 font-mono text-xs">{i.number}</td>
            <td className="py-1.5 text-xs">
              {day(i.period_start)} → {day(i.period_end)}
            </td>
            <td className="py-1.5">
              <Badge
                tone={
                  i.status === "paid"
                    ? "success"
                    : i.status === "overdue"
                      ? "danger"
                      : i.status === "open"
                        ? "warning"
                        : "neutral"
                }
              >
                {i.status}
              </Badge>
            </td>
            <td className="py-1.5 text-right">{i.total_label}</td>
            <td className="py-1.5 text-right">
              <Button size="sm" variant="ghost" onClick={() => setOpen(i.id)}>
                View
              </Button>
            </td>
          </tr>
        ))}
      </TableShell>
      {open && det.data ? (
        <Device
          title={`Invoice ${det.data.number}`}
          subtitle={`${det.data.kind} · due ${day(det.data.due_at)}`}
        >
          <table className="w-full text-xs">
            <caption className="sr-only">Invoice lines</caption>
            <tbody>
              {det.data.lines.map((l, i) => (
                <tr key={i} className="border-b border-[var(--dev-border)]">
                  <td className="py-1">{l.description}</td>
                  <td className="py-1 text-right font-mono">
                    {l.quantity} {l.unit} × {money(l.unit_price_minor, det.data!.currency)}
                  </td>
                  <td className="py-1 text-right font-mono">
                    {money(l.amount_minor, det.data!.currency)}
                  </td>
                </tr>
              ))}
              <tr>
                <td className="pt-2">Subtotal</td>
                <td />
                <td className="pt-2 text-right font-mono">
                  {money(det.data.subtotal_minor, det.data.currency)}
                </td>
              </tr>
              {det.data.credits_minor ? (
                <tr>
                  <td>Credits</td>
                  <td />
                  <td className="text-right font-mono">
                    −{money(det.data.credits_minor, det.data.currency)}
                  </td>
                </tr>
              ) : null}
              <tr>
                <td>{det.data.tax_label ?? "Tax (not configured)"}</td>
                <td />
                <td className="text-right font-mono">
                  {money(det.data.tax_minor, det.data.currency)}
                </td>
              </tr>
              <tr className="font-semibold">
                <td>Total</td>
                <td />
                <td className="text-right font-mono">{det.data.total_label}</td>
              </tr>
            </tbody>
          </table>
          {det.data.pay_instructions ? (
            <p className="mt-3 text-xs text-[var(--dev-text)]">{det.data.pay_instructions}</p>
          ) : null}
          {can.manage && ["open", "overdue"].includes(det.data.status) ? (
            <div className="mt-3">
              <PushButton
                label="Pay by card"
                caption
                color="green"
                disabledReason={
                  cardOn
                    ? undefined
                    : "Card payments are not configured yet; use the bank/UPI instructions above."
                }
                disabled={!cardOn}
                onPress={async () => {
                  setErr(null);
                  try {
                    const out = await bl!.checkout(det.data!.id);
                    window.location.assign(out.url);
                  } catch (e) {
                    setErr(describeError(e));
                  }
                }}
              />
            </div>
          ) : null}
        </Device>
      ) : null}
    </div>
  );
}

function Profile() {
  const { bl, can } = useBilling();
  const ov = useOverview();
  const [form, setForm] = useState<Record<string, string> | null>(null);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  if (ov.error) return <ErrorState title="Couldn't load profile" description={ov.error} />;
  const p = ov.data?.profile;
  if (!p) return <Skeleton className="h-48" />;
  const f = form ?? {
    legal_name: p.legal_name ?? "",
    billing_email: p.billing_email ?? "",
    tax_id: p.tax_id ?? "",
    line1: p.address.line1 ?? "",
    city: p.address.city ?? "",
    state: p.address.state ?? "",
    postal_code: p.address.postal_code ?? "",
    country: p.address.country ?? "IN",
  };
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...f, [k]: e.target.value });
  return (
    <form
      className="grid max-w-2xl gap-3 sm:grid-cols-2"
      onSubmit={async (e) => {
        e.preventDefault();
        setMsg(null);
        try {
          await bl!.profile({
            legal_name: f.legal_name || null,
            billing_email: f.billing_email || null,
            tax_id: f.tax_id || null,
            address: {
              line1: f.line1 || null,
              city: f.city || null,
              state: f.state || null,
              postal_code: f.postal_code || null,
              country: f.country || null,
            },
          });
          setMsg({
            tone: "success",
            text: "Billing profile saved. New invoices use it; finalized invoices keep their snapshot.",
          });
          ov.reload();
        } catch (err) {
          setMsg({ tone: "error", text: describeError(err) });
        }
      }}
    >
      {msg ? (
        <FormAlert tone={msg.tone} className="sm:col-span-2">
          {msg.text}
        </FormAlert>
      ) : null}
      <Input
        label="Legal name"
        value={f.legal_name}
        onChange={set("legal_name")}
        disabled={!can.manage}
      />
      <Input
        label="Billing email"
        type="email"
        value={f.billing_email}
        onChange={set("billing_email")}
        disabled={!can.manage}
      />
      <Input
        label="Tax ID (e.g. GSTIN)"
        value={f.tax_id}
        onChange={set("tax_id")}
        disabled={!can.manage}
      />
      <Input label="Address" value={f.line1} onChange={set("line1")} disabled={!can.manage} />
      <Input label="City" value={f.city} onChange={set("city")} disabled={!can.manage} />
      <Input label="State" value={f.state} onChange={set("state")} disabled={!can.manage} />
      <Input
        label="Postal code"
        value={f.postal_code}
        onChange={set("postal_code")}
        disabled={!can.manage}
      />
      <Input
        label="Country (2 letters)"
        value={f.country}
        maxLength={2}
        onChange={set("country")}
        disabled={!can.manage}
      />
      {can.manage ? (
        <div className="sm:col-span-2">
          <Button type="submit">Save profile</Button>
        </div>
      ) : null}
    </form>
  );
}

// ---------------------------------------------------------------- platform staff

function PlatformBilling() {
  const { can } = useBilling();
  const pb = useMemo(() => api.platformBilling(), []);
  const res = useStableResource<BillAdminOverview>("bill-admin", (signal) =>
    pb.overview({ signal }),
  );
  const [sel, setSel] = useState<string | null>(null);
  const t = useStableResource<BillAdminTenant>(sel ? `bill-admin:${sel}` : null, (signal) =>
    pb.tenant(sel!, { signal }),
  );
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [reason, setReason] = useState("");
  const [ref, setRef] = useState("");
  const [amount, setAmount] = useState("");
  const [plan, setPlan] = useState("internal");
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ tone: "success", text: ok });
      t.reload();
      res.reload();
    } catch (e) {
      setMsg({ tone: "error", text: describeError(e) });
    }
  };
  if (res.error)
    return <ErrorState title="Couldn't load platform billing" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  const d = t.data;
  const openInv = d?.invoices.filter((i) => ["open", "overdue"].includes(i.status)) ?? [];
  return (
    <div className="flex flex-col gap-4">
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <div className="flex flex-wrap gap-4">
        {Object.entries(res.data.providers).map(([k, v]) => (
          <IndicatorLamp
            key={k}
            color={v.available ? "green" : "red"}
            on
            label={`${k}: ${v.detail}`}
          />
        ))}
      </div>
      <TableShell
        caption="Workspace subscriptions"
        columns={[
          { key: "w", header: "Workspace" },
          { key: "p", header: "Plan", width: "w-28" },
          { key: "s", header: "State", width: "w-36" },
          { key: "o", header: "Open", align: "right", width: "w-32" },
          { key: "a", header: "", width: "w-20" },
        ]}
        isEmpty={res.data.subscriptions.length === 0}
        empty="No workspaces."
      >
        {res.data.subscriptions.map((s) => (
          <tr key={s.tenant_id} className="border-b border-panel-border">
            <td className="py-1.5">{s.tenant_name}</td>
            <td className="py-1.5 text-xs">
              {s.plan_code ? `${s.plan_code} v${s.plan_version}` : "—"}
            </td>
            <td className="py-1.5">
              {s.status ? (
                <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>{statusLabel(s.status)}</Badge>
              ) : (
                "none"
              )}
            </td>
            <td className="py-1.5 text-right text-xs">
              {s.open_invoices
                ? `${s.open_invoices} · ${money(s.open_minor, s.currency ?? "INR")}`
                : "—"}
            </td>
            <td className="py-1.5 text-right">
              <Button size="sm" variant="ghost" onClick={() => setSel(s.tenant_id)}>
                Open
              </Button>
            </td>
          </tr>
        ))}
      </TableShell>

      {sel && d ? (
        <Device
          title={`Workspace billing · ${d.plan.name}`}
          subtitle={`${statusLabel(d.status)} · period ends ${day(d.period_end)}`}
        >
          <div className="grid gap-3 md:grid-cols-2">
            <Input
              label="Reason (required, audited)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <Input
              label="Payment reference (UTR / txn id)"
              value={ref}
              onChange={(e) => setRef(e.target.value)}
            />
            <Input
              label="Credit amount (₹)"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
            <Select
              label="Move to plan"
              value={plan}
              onChange={(e) => setPlan(e.target.value)}
              options={res.data.catalog.map((c) => ({
                value: String(c.code),
                label: String(c.name),
              }))}
            />
          </div>
          <div className="mt-4 flex flex-wrap gap-5">
            {openInv.map((i) => (
              <PushButton
                key={i.id}
                label={`Record payment ${i.number} (${i.total_label})`}
                caption
                color="green"
                disabled={!can.financial || ref.length < 3 || reason.length < 5}
                disabledReason={
                  !can.financial
                    ? "Needs the billing.financial permission."
                    : ref.length < 3 || reason.length < 5
                      ? "Enter a reference and a reason."
                      : undefined
                }
                onPress={() =>
                  run(
                    () => pb.recordPayment(sel, i.id, ref, reason),
                    `Payment recorded for ${i.number}.`,
                  )
                }
              />
            ))}
            <PushButton
              label="Issue credit"
              caption
              color="amber"
              disabled={!can.financial || !(Number(amount) > 0) || reason.length < 5}
              disabledReason={
                !can.financial
                  ? "Needs the billing.financial permission."
                  : !(Number(amount) > 0) || reason.length < 5
                    ? "Enter an amount and a reason."
                    : undefined
              }
              onPress={() =>
                run(
                  () =>
                    pb.adjustment(sel, {
                      kind: "credit",
                      amount_minor: Math.round(Number(amount) * 100),
                      reason,
                    }),
                  "Credit recorded.",
                )
              }
            />
            <PushButton
              label="Extend trial 7 days"
              caption
              color="gold"
              disabled={d.status !== "trialing" || reason.length < 5}
              disabledReason={
                d.status !== "trialing"
                  ? "Only a running trial can be extended."
                  : reason.length < 5
                    ? "Enter a reason."
                    : undefined
              }
              onPress={() => run(() => pb.extendTrial(sel, 7, reason), "Trial extended by 7 days.")}
            />
            <PushButton
              label={`Set plan: ${plan}`}
              caption
              color="gold"
              disabled={reason.length < 5}
              disabledReason={reason.length < 5 ? "Enter a reason." : undefined}
              onPress={() => run(() => pb.setPlan(sel, plan, reason), `Plan set to ${plan}.`)}
            />
          </div>
          <h4 className="mt-5 text-xs font-semibold uppercase tracking-wide text-[var(--dev-muted)]">
            Adjustments
          </h4>
          <ul className="mt-1 flex flex-col gap-1 text-xs">
            {d.adjustments.length === 0 ? <li className="text-[var(--dev-muted)]">None.</li> : null}
            {d.adjustments.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-2">
                <Badge
                  tone={
                    a.status === "pending_approval"
                      ? "warning"
                      : a.status === "rejected"
                        ? "danger"
                        : "success"
                  }
                >
                  {statusLabel(a.status)}
                </Badge>
                {a.kind} {money(a.amount_minor)} — {a.reason}
                {a.status === "pending_approval" && can.financial ? (
                  <>
                    <Button
                      size="sm"
                      variant="success"
                      onClick={() => run(() => pb.decide(sel, a.id, true), "Approved.")}
                    >
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => run(() => pb.decide(sel, a.id, false), "Rejected.")}
                    >
                      Reject
                    </Button>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
          <h4 className="mt-4 text-xs font-semibold uppercase tracking-wide text-[var(--dev-muted)]">
            Overrides
          </h4>
          <ul className="mt-1 flex flex-col gap-1 text-xs">
            {d.overrides.length === 0 ? (
              <li className="text-[var(--dev-muted)]">None — entitlements come from the plan.</li>
            ) : null}
            {d.overrides.map((o) => (
              <li key={o.id} className="flex items-center gap-2">
                <span className="font-mono">
                  {o.key} = {JSON.stringify(o.value)}
                </span>
                — {o.reason} {o.expires_at ? `(until ${day(o.expires_at)})` : ""}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => run(() => pb.removeOverride(sel, o.id), "Override removed.")}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
          <h4 className="mt-4 text-xs font-semibold uppercase tracking-wide text-[var(--dev-muted)]">
            State history
          </h4>
          <ul className="mt-1 flex flex-col gap-0.5 text-xs text-[var(--dev-text)]">
            {d.history.map((h, i) => (
              <li key={i}>
                {new Date(h.at).toLocaleString()} · {h.from ? statusLabel(h.from) : "—"} →{" "}
                {statusLabel(h.to)} ({h.source})
              </li>
            ))}
          </ul>
        </Device>
      ) : null}

      <TableShell
        caption="Provider events"
        columns={[
          { key: "e", header: "Event" },
          { key: "s", header: "Status", width: "w-28" },
          { key: "r", header: "Received" },
          { key: "a", header: "", width: "w-20" },
        ]}
        isEmpty={res.data.provider_events.length === 0}
        empty="No provider webhooks received."
      >
        {res.data.provider_events.map((e) => (
          <tr key={e.id} className="border-b border-panel-border">
            <td className="py-1.5 text-xs">
              {e.provider} · {e.event_type}
              {e.error ? <span className="block text-danger-ink">{e.error}</span> : null}
            </td>
            <td className="py-1.5">
              <Badge
                tone={
                  e.status === "processed"
                    ? "success"
                    : e.status === "ignored"
                      ? "neutral"
                      : "danger"
                }
              >
                {e.status}
              </Badge>
            </td>
            <td className="py-1.5 text-xs">{new Date(e.received_at).toLocaleString()}</td>
            <td className="py-1.5 text-right">
              {["failed", "dead_letter"].includes(e.status) ? (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => run(() => pb.retryEvent(e.id), "Retried.")}
                >
                  Retry
                </Button>
              ) : null}
            </td>
          </tr>
        ))}
      </TableShell>
    </div>
  );
}
