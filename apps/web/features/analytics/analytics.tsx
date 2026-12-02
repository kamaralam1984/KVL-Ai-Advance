"use client";

import { Download, Play, RefreshCw, Save } from "lucide-react";
import { useMemo, useState } from "react";

import { Device } from "@/components/device/device";
import { IndicatorLamp, LcdMeter, SevenSegment, TowerLight } from "@/components/device/peripherals";
import { SelectorSwitch } from "@/components/device/switches";
import {
  Badge,
  Button,
  Checkbox,
  EmptyState,
  ErrorState,
  Input,
  Panel,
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
import type { AnCatalog, AnDashboard, AnDq, AnReport, AnResult } from "@/lib/api/contracts";

function useAnalytics() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const an = useMemo(() => (tid ? api.analytics(tid) : null), [tid]);
  return {
    tid,
    an,
    can: {
      view: canTenant("analytics.view"),
      agent: canTenant("analytics.view_agent"),
      reports: canTenant("analytics.reports.manage"),
      export: canTenant("analytics.export"),
      schedule: canTenant("analytics.schedule"),
      dq: canTenant("analytics.data_quality"),
    },
  };
}

const num = (v: unknown): number | null =>
  typeof v === "number" ? v : v == null ? null : Number(v);

function delta(cur: number | null, prev: number | null): string {
  if (cur == null || prev == null) return "no comparison";
  if (prev === 0) return cur === 0 ? "same as before" : "new (none before)";
  const d = ((cur - prev) / prev) * 100;
  return `${d >= 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(1)}% vs previous period`;
}

export function AnalyticsHome() {
  const { can } = useAnalytics();
  const [tab, setTab] = useState("dashboard");
  if (!can.view)
    return (
      <EmptyState
        title="No access to analytics"
        description="Ask a workspace admin for analytics access."
      />
    );
  const items: TabItem[] = [
    { id: "dashboard", label: "Dashboard", content: <Dashboard /> },
    { id: "builder", label: "Report builder", content: <Builder /> },
    { id: "saved", label: "Saved reports", content: <SavedReports /> },
    ...(can.dq ? [{ id: "dq", label: "Data quality", content: <DataQuality /> }] : []),
  ];
  const boxed = items.map((it) => ({
    ...it,
    content: (
      <div className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
        {it.content}
      </div>
    ),
  }));
  return (
    <Tabs label="Analytics" surface="shell" items={boxed} value={tab} onValueChange={setTab} />
  );
}

function Dashboard() {
  const { tid, an } = useAnalytics();
  const [days, setDays] = useState("30");
  const res = useStableResource<AnDashboard>(tid ? `an-dash:${tid}:${days}` : null, (signal) =>
    an!.dashboard(Number(days), { signal }),
  );
  if (res.error) return <ErrorState title="Couldn't load analytics" description={res.error} />;
  const d = res.data;
  const k = (d?.kpis.rows[0] ?? {}) as Record<string, unknown>;
  const p = (d?.kpis.previous ?? {}) as Record<string, unknown>;
  const wf = (d?.workflows.rows[0] ?? {}) as Record<string, unknown>;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-4">
        <SelectorSwitch
          label="Period"
          value={days}
          onChange={setDays}
          options={[
            { value: "1", label: "1d" },
            { value: "7", label: "7d" },
            { value: "30", label: "30d" },
            { value: "90", label: "90d" },
          ]}
        />
        {d ? (
          <p className="text-xs text-panel-muted">
            Live from source tables · computed{" "}
            {new Date(d.freshness.computed_at).toLocaleTimeString()} · last call{" "}
            {d.freshness.last_call_at
              ? new Date(d.freshness.last_call_at).toLocaleString()
              : "never"}{" "}
            · {d.kpis.window.timezone}
          </p>
        ) : null}
      </div>
      {!d ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          <Device
            title="Operations panel"
            subtitle={`Last ${d.kpis.window.days} days`}
            status={
              <TowerLight
                label="Health"
                red={d.data_quality_open > 0 || num(wf.executions_failed)! > 0}
                amber={num(k.connection_rate) != null && num(k.connection_rate)! < 30}
                green={d.data_quality_open === 0 && !num(wf.executions_failed)}
              />
            }
          >
            <div className="flex flex-wrap gap-5">
              {[
                ["calls_total", "Calls", ""],
                ["calls_connected", "Connected", ""],
                ["connection_rate", "Connect rate", "%"],
                ["avg_connected_s", "Avg talk", "s"],
                ["talk_time_min", "Talk time", "min"],
                ["unique_leads", "Leads called", ""],
              ].map(([key, label, unit]) => (
                <span key={key} className="flex flex-col gap-1">
                  <SevenSegment
                    label={label!}
                    value={num(k[key!])}
                    unit={unit || undefined}
                    digits={key === "connection_rate" ? 4 : 5}
                  />
                  <span className="text-[10px] text-[var(--dev-muted)]">
                    {delta(num(k[key!]), num(p[key!]))}
                  </span>
                </span>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-4">
              <IndicatorLamp
                color="green"
                on={(num(k.calls_connected) ?? 0) > 0}
                label="Calls flowing"
              />
              <IndicatorLamp color="amber" on={d.data_quality_open > 0} label="Data issues" blink />
              <IndicatorLamp
                color="red"
                on={(num(wf.executions_failed) ?? 0) > 0}
                label="Workflow failures"
              />
              <IndicatorLamp
                color="blue"
                on={(num((d.intelligence.rows[0] ?? {}).analysis_completed) ?? 0) > 0}
                label="Analysis running"
              />
            </div>
          </Device>
          <div className="grid gap-4 lg:grid-cols-2">
            <BarChart title="Calls per day" res={d.trend} metric="calls_total" />
            <BarChart title="Outcomes (dispositions)" res={d.outcomes} metric="calls_total" />
            <BarChart
              title="CRM funnel (leads created in period, by status)"
              res={d.funnel}
              metric="leads_created"
            />
            <Panel title="AI vs human">
              <div className="flex flex-wrap gap-3">
                <LcdMeter label="AI calls" value={num((d.ai_vs_human.rows[0] ?? {}).calls_ai)} />
                <LcdMeter
                  label="Human calls"
                  value={num((d.ai_vs_human.rows[0] ?? {}).calls_human)}
                />
              </div>
            </Panel>
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <MiniPanel title="Call center" res={d.callcenter} />
            <MiniPanel title="Campaigns" res={d.campaigns} />
            <MiniPanel title="Workflows" res={d.workflows} />
            <MiniPanel title="Quality reviews" res={d.reviews} />
          </div>
          <Definitions res={[d.kpis, d.callcenter, d.workflows, d.reviews]} />
        </>
      )}
    </div>
  );
}

function fmt(v: unknown, unit: string): string {
  const n = num(v);
  if (n == null) return "—";
  return unit === "%" ? `${n}%` : unit === "s" ? `${n}s` : String(n);
}

function MiniPanel({ title, res }: { title: string; res: AnResult }) {
  const r = (res.rows[0] ?? {}) as Record<string, unknown>;
  const pr = (res.previous ?? {}) as Record<string, unknown>;
  return (
    <Panel title={title}>
      <dl className="grid grid-cols-2 gap-2 text-sm">
        {res.metrics.map((m) => (
          <div key={m.key} title={m.description}>
            <dt className="text-xs text-panel-muted">{m.label}</dt>
            <dd className="font-semibold tabular-nums">{fmt(r[m.key], m.unit)}</dd>
            {res.previous ? (
              <dd className="text-[10px] text-panel-muted">
                {delta(num(r[m.key]), num(pr[m.key]))}
              </dd>
            ) : null}
          </div>
        ))}
      </dl>
    </Panel>
  );
}

/** Single-series bar chart with hover values and a table view (identity is the label, never colour). */
function BarChart({ title, res, metric }: { title: string; res: AnResult; metric: string }) {
  const [table, setTable] = useState(false);
  const rows = res.rows.map((r) => ({
    label: String(r.label ?? r.dim ?? "—"),
    v: num(r[metric]) ?? 0,
  }));
  const max = Math.max(1, ...rows.map((r) => r.v));
  const def = res.metrics.find((m) => m.key === metric);
  return (
    <Panel
      title={title}
      actions={
        <Button size="sm" variant="ghost" onClick={() => setTable((x) => !x)}>
          {table ? "Chart" : "Table"}
        </Button>
      }
    >
      {rows.length === 0 ? (
        <p className="text-sm text-panel-muted">No data in this period.</p>
      ) : table ? (
        <TableShell
          caption={title}
          columns={[
            { key: "l", header: "Group" },
            { key: "v", header: def?.label ?? metric, align: "right" },
          ]}
        >
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-1">{r.label}</td>
              <td className="px-2 py-1 text-right tabular-nums">{r.v}</td>
            </tr>
          ))}
        </TableShell>
      ) : (
        <ul className="flex flex-col gap-1" aria-label={`${title} (${def?.label ?? metric})`}>
          {rows.slice(0, 31).map((r) => (
            <li
              key={r.label}
              className="grid grid-cols-[minmax(0,7.5rem)_1fr_3rem] items-center gap-2 text-xs"
              title={`${r.label}: ${r.v} ${def?.unit ?? ""}`}
            >
              <span className="truncate">{r.label}</span>
              <span className="h-3 rounded-[2px] bg-panel-border/40">
                <span
                  className="block h-3 rounded-r-[4px] bg-[#e2ac2f]"
                  style={{ width: `${(100 * r.v) / max}%` }}
                />
              </span>
              <span className="text-right tabular-nums">{r.v}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Definitions({ res }: { res: AnResult[] }) {
  const all = res.flatMap((r) => r.metrics);
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-semibold">
        How every number is calculated ({all.length} metrics, version {res[0]?.metric_version})
      </summary>
      <dl className="mt-2 grid gap-2 md:grid-cols-2">
        {all.map((m) => (
          <div key={m.key}>
            <dt className="font-semibold">
              {m.label} <span className="text-xs text-panel-muted">({m.unit})</span>
            </dt>
            <dd className="text-xs text-panel-muted">
              {m.description} Formula: {m.formula}. Empty: {m.nulls}.
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

// ------------------------------------------------------------------ builder

type Def = {
  domain: string;
  metrics: string[];
  dimension: string | null;
  filters: Record<string, string>;
  range: { days: number };
  sort: "dim" | "value";
};

function Builder({ initial, reportId }: { initial?: Def; reportId?: string }) {
  const { tid, an, can } = useAnalytics();
  const cat = useStableResource<AnCatalog>(tid ? `an-cat:${tid}` : null, (signal) =>
    an!.catalog({ signal }),
  );
  const [def, setDef] = useState<Def>(
    initial ?? {
      domain: "calls",
      metrics: ["calls_total", "calls_connected"],
      dimension: "day",
      filters: {},
      range: { days: 30 },
      sort: "dim",
    },
  );
  const [res, setRes] = useState<AnResult | null>(null);
  const [name, setName] = useState("");
  const [shared, setShared] = useState(false);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  if (cat.error)
    return <ErrorState title="Couldn't load the metric catalog" description={cat.error} />;
  if (!cat.data || !an) return <Skeleton className="h-48" />;
  const dom = cat.data.domains.find((x) => x.key === def.domain) ?? cat.data.domains[0]!;
  const run = () =>
    an
      .query(def as unknown as Record<string, unknown>)
      .then((r) => {
        setRes(r);
        setMsg(null);
      })
      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }));
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        {cat.data.templates.map((tp) => (
          <Button
            key={tp.key}
            size="sm"
            variant="secondary"
            onClick={() =>
              setDef({
                ...def,
                domain: tp.domain,
                metrics: tp.metrics,
                dimension: tp.dimension,
                filters: {},
              })
            }
          >
            {tp.name}
          </Button>
        ))}
      </div>
      <div className="grid gap-2 sm:grid-cols-4">
        <Select
          label="Data"
          value={def.domain}
          onChange={(e) => {
            const d2 = cat.data!.domains.find((x) => x.key === e.target.value)!;
            setDef({
              ...def,
              domain: d2.key,
              metrics: [d2.metrics[0]!.key],
              dimension: null,
              filters: {},
            });
          }}
          options={cat.data.domains.map((x) => ({ value: x.key, label: x.label }))}
        />
        <Select
          label="Break down by"
          value={def.dimension ?? ""}
          onChange={(e) => setDef({ ...def, dimension: e.target.value || null })}
          options={[
            { value: "", label: "Total" },
            ...dom.dimensions.map((x) => ({ value: x, label: x.replace("_", " ") })),
          ]}
        />
        <Input
          label="Last N days"
          type="number"
          min={1}
          max={366}
          value={def.range.days}
          onChange={(e) => setDef({ ...def, range: { days: Number(e.target.value) || 30 } })}
        />
        <Select
          label="Sort"
          value={def.sort}
          onChange={(e) => setDef({ ...def, sort: e.target.value as Def["sort"] })}
          options={[
            { value: "dim", label: "By group" },
            { value: "value", label: "By first metric" },
          ]}
        />
      </div>
      <fieldset>
        <legend className="mb-1 text-sm font-medium">Metrics (up to 8)</legend>
        <div className="flex flex-wrap gap-3">
          {dom.metrics.map((m) => (
            <Checkbox
              key={m.key}
              label={m.label}
              checked={def.metrics.includes(m.key)}
              onChange={(e) =>
                setDef({
                  ...def,
                  metrics: e.target.checked
                    ? [...def.metrics, m.key].slice(0, 8)
                    : def.metrics.filter((x) => x !== m.key),
                })
              }
            />
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <Button
          leadingIcon={<Play size={14} />}
          disabledReason={def.metrics.length ? undefined : "Choose at least one metric."}
          onClick={run}
        >
          Preview
        </Button>
        {can.export ? (
          <Button
            variant="secondary"
            leadingIcon={<Download size={14} />}
            disabledReason={def.metrics.length ? undefined : "Choose at least one metric."}
            onClick={() =>
              an
                .export(def as unknown as Record<string, unknown>, "csv")
                .then((x) => window.location.assign(x.url))
                .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
            }
          >
            Export CSV
          </Button>
        ) : null}
      </div>
      {can.reports ? (
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-56 flex-1">
            <Input
              label="Report name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={100}
            />
          </div>
          <Checkbox
            label="Share with the workspace"
            checked={shared}
            onChange={(e) => setShared(e.target.checked)}
          />
          <Button
            variant="secondary"
            leadingIcon={<Save size={14} />}
            disabledReason={name.trim() ? undefined : "Name the report."}
            onClick={() =>
              an
                .saveReport(reportId ?? null, {
                  name,
                  visibility: shared ? "workspace" : "private",
                  definition: def,
                })
                .then(() => setMsg({ tone: "success", text: "Report saved." }))
                .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
            }
          >
            Save report
          </Button>
        </div>
      ) : null}
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      {res ? <ResultTable res={res} /> : null}
    </div>
  );
}

function ResultTable({ res }: { res: AnResult }) {
  return (
    <Panel title={`Result (${res.rows.length} rows · ${res.query_ms} ms)`}>
      <p className="mb-2 text-xs text-panel-muted">
        {new Date(res.window.from).toLocaleDateString()} –{" "}
        {new Date(res.window.to).toLocaleDateString()} ({res.window.timezone}) · {res.freshness}
      </p>
      <TableShell
        caption="Report result"
        columns={[
          { key: "g", header: "Group" },
          ...res.metrics.map((m) => ({
            key: m.key,
            header: `${m.label} (${m.unit})`,
            align: "right" as const,
          })),
        ]}
        isEmpty={res.rows.length === 0}
        empty={<p className="px-2 py-3 text-sm text-panel-muted">No data.</p>}
      >
        {res.rows.map((r, i) => (
          <tr key={i} className="border-b border-panel-border last:border-0">
            <td className="px-2 py-1">{String(r.label ?? r.dim ?? "—")}</td>
            {res.metrics.map((m) => (
              <td key={m.key} className="px-2 py-1 text-right tabular-nums">
                {fmt(r[m.key], m.unit)}
              </td>
            ))}
          </tr>
        ))}
      </TableShell>
    </Panel>
  );
}

function SavedReports() {
  const { tid, an } = useAnalytics();
  const res = useStableResource<{ items: AnReport[] }>(tid ? `an-reports:${tid}` : null, (signal) =>
    an!.reports({ signal }),
  );
  const [open, setOpen] = useState<{ report: AnReport; result: AnResult } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!res.data) return <Skeleton className="h-32" />;
  return (
    <div className="flex flex-col gap-3">
      {res.data.items.length === 0 ? (
        <p className="text-sm text-panel-muted">
          No saved reports yet. Build one in the Report builder.
        </p>
      ) : null}
      <ul className="flex flex-col gap-1 text-sm">
        {res.data.items.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{r.name}</span>
            <Badge tone={r.visibility === "workspace" ? "info" : "neutral"}>{r.visibility}</Badge>
            <span className="text-xs text-panel-muted">
              v{r.version} · {r.owner ?? "—"}
            </span>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<RefreshCw size={14} />}
              onClick={() =>
                an!
                  .runReport(r.id)
                  .then(setOpen)
                  .catch((e: unknown) => setErr(describeError(e)))
              }
            >
              Run
            </Button>
          </li>
        ))}
      </ul>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      {open ? <ResultTable res={open.result} /> : null}
    </div>
  );
}

function DataQuality() {
  const { tid, an } = useAnalytics();
  const res = useStableResource<AnDq>(tid ? `an-dq:${tid}` : null, (signal) =>
    an!.dataQuality({ signal }),
  );
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <div>
        <Button
          leadingIcon={<RefreshCw size={14} />}
          loading={busy}
          onClick={() => {
            setBusy(true);
            an!
              .runDataQuality()
              .then((d) => res.setData(d))
              .finally(() => setBusy(false));
          }}
        >
          Run checks now
        </Button>
      </div>
      <Device title="Data quality" subtitle={`${res.data?.checks.length ?? 0} checks`}>
        <div className="flex flex-wrap gap-4">
          {(res.data?.items ?? []).length === 0 ? (
            <p className="text-sm text-[var(--dev-muted)]">No findings yet. Run the checks.</p>
          ) : null}
          {(res.data?.items ?? []).map((i) => (
            <span
              key={i.id}
              className="flex flex-col items-center gap-1"
              title={`${i.source_module}: ${i.count} rows`}
            >
              <IndicatorLamp
                color={
                  i.status === "resolved"
                    ? "green"
                    : i.severity === "critical"
                      ? "red"
                      : i.severity === "warning"
                        ? "amber"
                        : "blue"
                }
                on
                label={`${i.title} (${i.status === "resolved" ? "resolved" : i.count})`}
              />
            </span>
          ))}
        </div>
      </Device>
    </div>
  );
}
