"use client";

import { BarChart3 } from "lucide-react";
import { useState } from "react";

import { ErrorState, Panel, Skeleton, Tabs } from "@/components/ui";
import type { ChartData } from "@/lib/api/contracts";

import { bucketLabel, formatNumber } from "./format";
import { UpdatedAt } from "./widget-meta";

function Bars({ data }: { data: ChartData }) {
  const { buckets, period } = data;
  const max = Math.max(1, ...buckets.map((b) => b.count));
  const labelEvery = Math.ceil(buckets.length / 8);
  const noun = data.series === "calls" ? "call attempts" : "workspace events";
  const Noun = data.series === "calls" ? "Call attempts" : "Workspace events";
  const busiest = buckets.reduce(
    (a, b) => (b.count > a.count ? b : a),
    buckets[0] ?? { start: "", count: 0 },
  );
  const summary =
    data.total === 0
      ? `No ${noun} in this period.`
      : `${formatNumber(data.total)} ${noun}. Busiest ${period.granularity}: ${bucketLabel(busiest.start, period.granularity, period.timezone)} with ${busiest.count}.`;
  return (
    <figure className="flex flex-col gap-2">
      <figcaption className="text-[13px] text-panel-muted">{summary}</figcaption>
      <div className="relative h-44" aria-hidden="true">
        <div className="absolute inset-0 flex flex-col justify-between">
          {[...new Set([max, Math.round(max / 2), 0])].map((v, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-6 text-right font-mono text-[10px] text-panel-muted tabular">
                {v}
              </span>
              <span className="h-px flex-1 bg-panel-border/70" />
            </div>
          ))}
        </div>
        <div className="absolute inset-y-0 right-0 left-8 flex items-end gap-[3px] pb-[1px]">
          {buckets.map((b) => (
            <div
              key={b.start}
              title={`${bucketLabel(b.start, period.granularity, period.timezone)}: ${b.count}`}
              className="flex-1 rounded-t-[2px] bg-secondary/80 transition-[height] duration-[var(--duration-base)] motion-reduce:transition-none"
              style={{ height: `${(b.count / max) * 100}%`, minHeight: b.count ? 3 : 0 }}
            />
          ))}
        </div>
      </div>
      <div className="ml-8 flex gap-[3px]" aria-hidden="true">
        {buckets.map((b, i) => (
          <span
            key={b.start}
            className="flex-1 truncate text-center font-mono text-[9.5px] text-panel-muted"
          >
            {i % labelEvery === 0 ? bucketLabel(b.start, period.granularity, period.timezone) : ""}
          </span>
        ))}
      </div>
      <table className="sr-only">
        <caption>
          {Noun} per {period.granularity} ({period.timezone})
        </caption>
        <thead>
          <tr>
            <th scope="col">{period.granularity === "hour" ? "Hour" : "Day"}</th>
            <th scope="col">Events</th>
          </tr>
        </thead>
        <tbody>
          {buckets.map((b) => (
            <tr key={b.start}>
              <td>{bucketLabel(b.start, period.granularity, period.timezone)}</td>
              <td>{b.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export function ActivityChartPanel({
  activity,
  calls,
  error,
  updatedAt,
  stale,
  onRetry,
}: {
  activity: ChartData | null;
  calls: ChartData | null;
  error: string | null;
  updatedAt: Date | null;
  stale: boolean;
  onRetry: () => void;
}) {
  const [tab, setTab] = useState("activity");
  return (
    <Panel
      title="Performance"
      icon={<BarChart3 size={16} />}
      actions={<UpdatedAt at={updatedAt} stale={stale} />}
    >
      <Tabs
        label="Chart series"
        value={tab}
        onValueChange={setTab}
        items={[
          {
            id: "activity",
            label: "Workspace activity",
            content:
              error && !activity ? (
                <ErrorState
                  title="Couldn’t load chart"
                  description={error}
                  onRetry={onRetry}
                  className="py-6"
                />
              ) : activity ? (
                <Bars data={activity} />
              ) : (
                <Skeleton className="h-52" />
              ),
          },
          {
            id: "calls",
            label: "Calls",
            content:
              error && !calls ? (
                <ErrorState
                  title="Couldn’t load chart"
                  description={error}
                  onRetry={onRetry}
                  className="py-6"
                />
              ) : !calls ? (
                <Skeleton className="h-52" />
              ) : calls.available ? (
                <Bars data={calls} />
              ) : (
                <div className="flex h-52 flex-col items-center justify-center gap-2 rounded-[var(--radius-sm)] border border-dashed border-panel-border text-center">
                  <p className="text-sm font-medium">Call data is restricted</p>
                  <p className="max-w-xs text-xs text-panel-muted">
                    Viewing calls requires the call history permission in this workspace.
                  </p>
                </div>
              ),
          },
        ]}
      />
    </Panel>
  );
}
