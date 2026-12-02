"use client";

import { Download, Search as SearchIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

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
import { describeError } from "@/features/auth/schemas";
import type { IntelCategory, IntelSearch } from "@/lib/api/contracts";

import {
  fmtDur,
  JOB_LABEL,
  JOB_TONE,
  splitHighlight,
  useIntelligence,
  useStableResource,
} from "./use-intelligence";

const PAGE = 25;

export function Explorer() {
  const { tid, intel, can } = useIntelligence();
  const [f, setF] = useState<Record<string, string>>({});
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState("recent");
  const filters = { ...f, offset, limit: PAGE, sort };
  const key = tid ? `intel-calls:${tid}:${JSON.stringify(filters)}` : null;
  const res = useStableResource(key, (signal) => intel!.calls(filters, { signal }));
  const cats = useStableResource<{ items: IntelCategory[] }>(
    tid ? `intel-cats:${tid}` : null,
    (signal) => intel!.categories({ signal }),
  );
  const set = (k: string, v: string) => {
    setOffset(0);
    setF((x) => ({ ...x, [k]: v }));
  };
  return (
    <div className="flex flex-col gap-3">
      <form
        aria-label="Filters"
        className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(e) => e.preventDefault()}
      >
        <Input
          label="From"
          type="date"
          value={f.date_from ?? ""}
          onChange={(e) => set("date_from", e.target.value)}
        />
        <Input
          label="To"
          type="date"
          value={f.date_to ?? ""}
          onChange={(e) => set("date_to", e.target.value)}
        />
        <Select
          label="Direction"
          value={f.direction ?? ""}
          onChange={(e) => set("direction", e.target.value)}
          options={[
            { value: "", label: "Any" },
            { value: "inbound", label: "Inbound" },
            { value: "outbound", label: "Outbound" },
          ]}
        />
        <Select
          label="Analysis"
          value={f.processing ?? ""}
          onChange={(e) => set("processing", e.target.value)}
          options={[
            { value: "", label: "Any" },
            { value: "none", label: "Not analysed" },
            ...Object.entries(JOB_LABEL).map(([value, label]) => ({ value, label })),
          ]}
        />
        <Select
          label="Topic / intent / objection"
          value={f.category_id ?? ""}
          onChange={(e) => set("category_id", e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...(cats.data?.items ?? []).map((c) => ({
              value: c.id,
              label: `${c.category_type}: ${c.label}`,
            })),
          ]}
        />
        <Select
          label="Conversational signal"
          value={f.signal ?? ""}
          onChange={(e) => set("signal", e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...["positive", "neutral", "negative", "mixed", "insufficient"].map((v) => ({
              value: v,
              label: v,
            })),
          ]}
        />
        <Select
          label="Review"
          value={f.review ?? ""}
          onChange={(e) => set("review", e.target.value)}
          options={[
            { value: "", label: "Any" },
            { value: "ai_draft", label: "AI draft" },
            { value: "in_review", label: "In review" },
            { value: "submitted", label: "Submitted" },
          ]}
        />
        <Select
          label="Sort"
          value={sort}
          onChange={(e) => setSort(e.target.value)}
          options={[
            { value: "recent", label: "Most recent" },
            { value: "duration", label: "Longest" },
            { value: "score_low", label: "Lowest score" },
          ]}
        />
      </form>
      {res.error ? <ErrorState title="Couldn't load calls" description={res.error} /> : null}
      {!res.data ? (
        <Skeleton className="h-64" />
      ) : (
        <Panel
          title={`Calls (${res.data.total})`}
          actions={
            can.export ? (
              <a
                className="inline-flex items-center gap-1 text-sm underline"
                href={intel!.exportUrl({ ...f, sort })}
                download
              >
                <Download size={14} aria-hidden /> Export CSV
              </a>
            ) : null
          }
        >
          <TableShell
            caption="Calls"
            columns={[
              { key: "when", header: "When", width: "w-36" },
              { key: "who", header: "Call" },
              { key: "analysis", header: "Analysis", width: "w-36" },
              { key: "labels", header: "Labels" },
              { key: "score", header: "Score", width: "w-20", align: "right" },
            ]}
            isEmpty={res.data.items.length === 0}
            empty={
              <p className="px-2 py-3 text-sm text-panel-muted">No calls match these filters.</p>
            }
          >
            {res.data.items.map((c) => (
              <tr key={c.call_id} className="border-b border-panel-border last:border-0">
                <td className="px-2 py-2 align-top">
                  {c.ended_at ? new Date(c.ended_at).toLocaleString() : "—"}
                </td>
                <td className="px-2 py-2 align-top">
                  <Link className="font-medium underline" href={`/intelligence/calls/${c.call_id}`}>
                    {c.contact ?? c.number ?? "Call"}
                  </Link>
                  <span className="block text-xs text-panel-muted">
                    {c.direction} · {c.agent ?? "—"} · {fmtDur(c.duration_seconds)}
                    {c.disposition ? ` · ${c.disposition.replace(/_/g, " ")}` : ""}
                  </span>
                </td>
                <td className="px-2 py-2 align-top">
                  <Badge tone={JOB_TONE[c.processing ?? ""] ?? "neutral"}>
                    {c.processing ? (JOB_LABEL[c.processing] ?? c.processing) : "Not analysed"}
                  </Badge>
                  {c.signal ? (
                    <span className="block text-xs text-panel-muted">signals: {c.signal}</span>
                  ) : null}
                </td>
                <td className="px-2 py-2 align-top text-xs">{c.labels.join(", ") || "—"}</td>
                <td className="px-2 py-2 text-right align-top tabular-nums">
                  {c.score != null ? c.score : "—"}
                </td>
              </tr>
            ))}
          </TableShell>
          <div className="mt-2 flex items-center justify-between text-sm">
            <span>
              {res.data.total ? offset + 1 : 0}–{Math.min(offset + PAGE, res.data.total)} of{" "}
              {res.data.total}
            </span>
            <span className="flex gap-2">
              <Button
                size="sm"
                variant="secondary"
                disabledReason={offset === 0 ? "First page." : undefined}
                onClick={() => setOffset(offset - PAGE)}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabledReason={offset + PAGE >= res.data.total ? "Last page." : undefined}
                onClick={() => setOffset(offset + PAGE)}
              >
                Next
              </Button>
            </span>
          </div>
        </Panel>
      )}
    </div>
  );
}

export function TranscriptSearch() {
  const { intel } = useIntelligence();
  const [q, setQ] = useState("");
  const [phrase, setPhrase] = useState(false);
  const [res, setRes] = useState<IntelSearch | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <form
        role="search"
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!intel || q.trim().length < 2) return;
          setBusy(true);
          setErr(null);
          intel
            .search(q.trim(), phrase)
            .then(setRes)
            .catch((x: unknown) => setErr(describeError(x)))
            .finally(() => setBusy(false));
        }}
      >
        <div className="min-w-64 flex-1">
          <Input
            label="Search transcripts and summaries"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            maxLength={200}
          />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={phrase} onChange={(e) => setPhrase(e.target.checked)} />{" "}
          Exact phrase
        </label>
        <Button
          type="submit"
          leadingIcon={<SearchIcon size={14} />}
          loading={busy}
          disabledReason={q.trim().length < 2 ? "Type at least 2 characters." : undefined}
        >
          Search
        </Button>
      </form>
      {err ? <ErrorState title="Search failed" description={err} /> : null}
      {res ? (
        <Panel title={`${res.items.length} results (${res.took_ms} ms)`}>
          <p className="mb-2 text-xs text-panel-muted">{res.note}</p>
          {res.items.length === 0 ? (
            <p className="text-sm text-panel-muted">Nothing found.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {res.items.map((h, n) => (
                <li key={n} className="text-sm">
                  <Link className="font-medium underline" href={`/intelligence/calls/${h.call_id}`}>
                    {h.kind === "summary"
                      ? "Summary"
                      : `Transcript · ${h.speaker} · line ${(h.segment_index ?? 0) + 1}`}
                  </Link>
                  <p>
                    {splitHighlight(h.snippet).map((p, k) =>
                      p.hit ? <mark key={k}>{p.text}</mark> : <span key={k}>{p.text}</span>,
                    )}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      ) : null}
    </div>
  );
}
