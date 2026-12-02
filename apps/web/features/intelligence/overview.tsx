"use client";

import { useState } from "react";

import { Device, Lamp, LedMeter, Readout } from "@/components/device/device";
import { Badge, ErrorState, Panel, Select, Skeleton } from "@/components/ui";
import type { IntelCoaching, IntelOverview } from "@/lib/api/contracts";

import { fmtDur, JOB_LABEL, useIntelligence, useStableResource } from "./use-intelligence";

function Bars({ title, rows }: { title: string; rows: { label: string; calls: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.calls));
  return (
    <Panel title={title}>
      {rows.length === 0 ? (
        <p className="text-sm text-panel-muted">No data in this window.</p>
      ) : (
        <ul className="flex flex-col gap-1.5" aria-label={title}>
          {rows.map((r) => (
            <li
              key={r.label}
              className="grid grid-cols-[minmax(0,10rem)_1fr_3rem] items-center gap-2 text-sm"
            >
              <span className="truncate">{r.label}</span>
              <span className="h-2 rounded bg-panel-border" aria-hidden>
                <span
                  className="block h-2 rounded bg-[#e2ac2f]"
                  style={{ width: `${(100 * r.calls) / max}%` }}
                />
              </span>
              <span className="text-right tabular-nums">{r.calls}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function Overview() {
  const { tid, intel } = useIntelligence();
  const [days, setDays] = useState(30);
  const res = useStableResource<IntelOverview>(
    tid ? `intel-overview:${tid}:${days}` : null,
    (signal) => intel!.overview(days, { signal }),
  );
  if (res.error) return <ErrorState title="Couldn't load the overview" description={res.error} />;
  const d = res.data;
  return (
    <div className="flex flex-col gap-4">
      <div className="max-w-48">
        <Select
          label="Window"
          value={String(days)}
          onChange={(e) => setDays(Number(e.target.value))}
          options={[
            { value: "7", label: "Last 7 days" },
            { value: "30", label: "Last 30 days" },
            { value: "90", label: "Last 90 days" },
          ]}
        />
      </div>
      {!d ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          <Device
            title="Processing"
            subtitle={`Since ${new Date(d.since).toLocaleDateString()}`}
            status={
              <Lamp
                on={d.backlog > 0}
                label={d.backlog ? "Working" : "Idle"}
                tone={d.failed ? "bad" : "ok"}
              />
            }
          >
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <Readout label="Eligible calls" value={String(d.eligible_calls)} />
              <Readout label="Analysed" value={String(d.processed_calls)} tone="ok" />
              <Readout
                label="Backlog"
                value={String(d.backlog)}
                tone={d.backlog ? "warn" : undefined}
              />
              <Readout
                label="Need transcript"
                value={String(d.transcription_pending)}
                tone={d.transcription_pending ? "warn" : undefined}
              />
              <Readout
                label="Failed"
                value={String(d.failed)}
                tone={d.failed ? "bad" : undefined}
              />
              <Readout label="Awaiting review" value={String(d.review_required)} />
            </div>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              <LedMeter
                label="Analysed share"
                level={d.eligible_calls ? d.processed_calls / d.eligible_calls : null}
                valueText={`${d.processed_calls} of ${d.eligible_calls}`}
              />
              <LedMeter
                label="Summary rate"
                level={d.summary_rate != null ? d.summary_rate / 100 : null}
                valueText={d.summary_rate != null ? `${d.summary_rate}%` : "no analysed calls"}
              />
            </div>
            <p className="mt-2 text-xs text-[var(--dev-muted)]">
              Latency (call end → analysed): median {fmtDur(d.latency_s.p50)}, 90th percentile{" "}
              {fmtDur(d.latency_s.p90)} over {d.latency_s.jobs} jobs.{" "}
              {d.not_started ? `${d.not_started} eligible calls not analysed yet.` : ""}
            </p>
          </Device>
          <div className="grid gap-4 lg:grid-cols-3">
            <Bars title="Topics" rows={d.topics} />
            <Bars title="Customer intent" rows={d.intents} />
            <Bars title="Objections" rows={d.objections} />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <Bars
              title={`Quality — human reviews (${d.quality_human.reviews}${d.quality_human.mean != null ? `, mean ${d.quality_human.mean}` : ""})`}
              rows={d.quality_human.distribution.map((b) => ({ label: b.range, calls: b.calls }))}
            />
            <Bars
              title={`Quality — AI drafts (${d.quality_ai_drafts.drafts}, not final)`}
              rows={d.quality_ai_drafts.distribution.map((b) => ({
                label: b.range,
                calls: b.calls,
              }))}
            />
            <Bars
              title="Outcomes (dispositions)"
              rows={d.dispositions.map((x) => ({
                label: x.code.replace(/_/g, " "),
                calls: x.calls,
              }))}
            />
          </div>
          <Panel title="How these numbers are calculated">
            <dl className="grid gap-2 text-sm md:grid-cols-2">
              {Object.entries(d.definitions).map(([k, v]) => (
                <div key={k}>
                  <dt className="font-semibold">{k.replace(/_/g, " ")}</dt>
                  <dd className="text-panel-muted">{v}</dd>
                </div>
              ))}
              <div>
                <dt className="font-semibold">status counts</dt>
                <dd className="flex flex-wrap gap-1">
                  {Object.entries(d.status_counts).map(([k, v]) => (
                    <Badge key={k} tone="neutral">
                      {JOB_LABEL[k] ?? k}: {v}
                    </Badge>
                  ))}
                </dd>
              </div>
            </dl>
          </Panel>
        </>
      )}
    </div>
  );
}

export function Coaching() {
  const { tid, intel } = useIntelligence();
  const res = useStableResource<IntelCoaching>(tid ? `intel-coaching:${tid}` : null, (signal) =>
    intel!.coaching(30, { signal }),
  );
  if (res.error)
    return <ErrorState title="Couldn't load coaching insights" description={res.error} />;
  const d = res.data;
  if (!d) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-panel-muted">{d.note}</p>
      <Panel title={`Suggestions (last ${d.window_days} days, ${d.reviews} reviewed calls)`}>
        {d.suggestions.length === 0 ? (
          <p className="text-sm text-panel-muted">
            No suggestions yet: they need at least {d.min_cohort} reviewed calls per criterion or
            objection.
          </p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {d.suggestions.map((s, n) => (
              <li key={n}>
                <Badge tone="info">{s.type.replace("_", " ")}</Badge> {s.text}{" "}
                {s.evidence_calls.map((c, k) => (
                  <a key={c} className="ml-1 underline" href={`/intelligence/calls/${c}`}>
                    call {k + 1}
                  </a>
                ))}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <div className="grid gap-4 lg:grid-cols-2">
        <Bars
          title="Criteria met (human reviews)"
          rows={d.criteria.map((c) => ({ label: `${c.label} (${c.scored})`, calls: c.met_rate }))}
        />
        <Bars title="Common objections" rows={d.objections} />
      </div>
      {d.documentation_gaps ? (
        <p className="text-sm text-panel-muted">
          {d.documentation_gaps.without_outcome} of {d.documentation_gaps.calls} connected human
          calls have no recorded outcome.
        </p>
      ) : null}
    </div>
  );
}
