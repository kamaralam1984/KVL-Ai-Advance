"use client";

import { Bot, Check, RefreshCw, Upload, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Device, Lamp, Readout } from "@/components/device/device";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type {
  IntelCategory,
  IntelDetail,
  IntelReview,
  IntelScorecard,
  IntelTranscript,
} from "@/lib/api/contracts";

import {
  fmtDur,
  JOB_LABEL,
  JOB_TONE,
  useIntelligence,
  useStableResource,
} from "./use-intelligence";

type Evidence = { claim: string; segment_ids: string[]; verified: boolean };
const ACTIVE = new Set(["pending", "queued", "processing", "transcribing", "analyzing"]);

export function CallDetail({ callId }: { callId: string }) {
  const { tid, intel, can } = useIntelligence();
  const res = useStableResource<IntelDetail>(tid ? `intel-call:${tid}:${callId}` : null, (signal) =>
    intel!.call(callId, { signal }),
  );
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [focus, setFocus] = useState<string[]>([]);
  const [unredacted, setUnredacted] = useState(false);
  const d = res.data;
  const running = Boolean(d?.job && ACTIVE.has(d.job.status));
  const { reload } = res;
  useEffect(() => {
    if (!running) return;
    const id = setInterval(reload, 3000); // follow the job until it finishes
    return () => clearInterval(id);
  }, [running, reload]);
  if (res.error) return <ErrorState title="Couldn't load this call" description={res.error} />;
  if (!d || !intel) return <Skeleton className="h-96" />;
  const act = (fn: () => Promise<unknown>, ok: string) =>
    fn()
      .then(() => {
        setMsg({ tone: "success", text: ok });
        res.reload();
      })
      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }));
  const sum = d.summary?.data as Record<string, unknown> | undefined;
  const evidence = (d.summary?.evidence ?? []) as Evidence[];
  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Call"
        subtitle={`${d.call.direction} · ${d.call.channel.replace("_", " ")}${d.call.queue ? ` · ${d.call.queue}` : ""}${d.call.campaign ? ` · ${d.call.campaign.name}` : ""}`}
        status={
          d.job ? (
            <Lamp
              on={running}
              label={JOB_LABEL[d.job.status] ?? d.job.status}
              tone={d.job.status === "failed" ? "bad" : d.job.status === "partial" ? "warn" : "ok"}
            />
          ) : (
            <Lamp on={false} label="Not analysed" />
          )
        }
      >
        <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
          <Readout
            label="Ended"
            value={d.call.ended_at ? new Date(d.call.ended_at).toLocaleString() : "—"}
          />
          <Readout label="Duration" value={fmtDur(d.call.duration_seconds)} />
          <Readout label="Agent" value={d.call.agent ?? "—"} />
          <Readout label="Contact" value={d.contact?.name ?? d.call.number ?? "—"} />
          <Readout label="Outcome" value={d.call.disposition?.replace(/_/g, " ") ?? "—"} />
        </div>
        {d.call.wrap_up_notes ? (
          <p className="mt-2 text-xs text-[var(--dev-muted)]">
            Wrap-up notes: {d.call.wrap_up_notes}
          </p>
        ) : null}
        <JobBar d={d} callId={callId} act={act} />
      </Device>
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)_minmax(0,1fr)]">
        <TranscriptPanel
          d={d}
          callId={callId}
          focus={focus}
          unredacted={unredacted}
          setUnredacted={setUnredacted}
        />
        <div className="flex flex-col gap-4">
          <Panel
            title="Summary"
            actions={sum ? <Badge tone="info">AI-generated · {d.summary?.model}</Badge> : null}
          >
            {!sum ? (
              <p className="text-sm text-panel-muted">
                {d.job?.status === "partial"
                  ? `No AI summary: ${d.job.error ?? "skipped"}`
                  : "No summary yet."}
              </p>
            ) : (
              <div className="flex flex-col gap-2 text-sm">
                {d.summary_correction ? (
                  <FormAlert tone="info">
                    Corrected by {d.summary_correction.by ?? "a reviewer"}:{" "}
                    {String(d.summary_correction.text)}
                  </FormAlert>
                ) : null}
                <p>{String(sum.summary ?? "")}</p>
                <Facts label="Purpose" value={sum.call_purpose} />
                <Facts label="Needs" value={sum.customer_needs} />
                <Facts label="Questions" value={sum.questions} />
                <Facts label="Objections" value={sum.objections} />
                <Facts label="Commitments" value={sum.commitments} />
                <Facts label="Next steps" value={sum.next_steps} />
                <Facts label="Outcome" value={sum.outcome} />
                <p className="text-xs text-panel-muted">
                  Follow-up needed: {sum.follow_up_required ? "yes" : "no"}
                </p>
                <div>
                  <p className="text-xs font-semibold">Evidence</p>
                  <ul className="mt-1 flex flex-col gap-1">
                    {evidence.map((e, n) => (
                      <li key={n} className="text-xs">
                        <button
                          type="button"
                          className="text-left underline disabled:no-underline"
                          disabled={!e.verified}
                          onClick={() => setFocus(e.segment_ids)}
                        >
                          {e.claim}
                        </button>{" "}
                        {e.verified ? (
                          <Badge tone="success">{e.segment_ids.length} line(s)</Badge>
                        ) : (
                          <Badge tone="warning">unverified — no matching transcript line</Badge>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
                {can.review && d.summary ? (
                  <CorrectSummary callId={callId} resultId={d.summary.id} onDone={res.reload} />
                ) : null}
              </div>
            )}
          </Panel>
          <SignalsPanel d={d} setFocus={setFocus} />
        </div>
        <div className="flex flex-col gap-4">
          <LabelsPanel d={d} callId={callId} setFocus={setFocus} onDone={res.reload} />
          <ReviewsPanel d={d} callId={callId} onDone={res.reload} />
          <Panel title="Corrections & feedback">
            {d.feedback.length === 0 ? (
              <p className="text-sm text-panel-muted">
                None yet. Corrections never overwrite the original AI result.
              </p>
            ) : (
              <ul className="flex flex-col gap-1 text-xs">
                {d.feedback.map((f) => (
                  <li key={f.id}>
                    <span className="font-semibold">{f.type.replace(/_/g, " ")}</span> by{" "}
                    {f.by ?? "—"} · {new Date(f.at).toLocaleString()}
                    {f.reason ? ` — ${f.reason}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}

function Facts({ label, value }: { label: string; value: unknown }) {
  const items = Array.isArray(value) ? (value as string[]) : value ? [String(value)] : [];
  if (!items.length) return null;
  return (
    <div>
      <p className="text-xs font-semibold">{label}</p>
      <ul className="list-disc pl-4">
        {items.map((x, n) => (
          <li key={n}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function JobBar({
  d,
  callId,
  act,
}: {
  d: IntelDetail;
  callId: string;
  act: (fn: () => Promise<unknown>, ok: string) => void;
}) {
  const { intel, can } = useIntelligence();
  const [upload, setUpload] = useState(false);
  const j = d.job;
  const running = Boolean(j && ACTIVE.has(j.status));
  return (
    <div className="mt-3 flex flex-col gap-2">
      {j ? (
        <p className="text-xs text-[var(--dev-muted)]">
          <Badge tone={JOB_TONE[j.status] ?? "neutral"} surface="shell">
            {JOB_LABEL[j.status] ?? j.status}
          </Badge>{" "}
          stage {j.stage} · attempt {j.attempts}/{j.max_attempts} · {j.processing_version}
          {j.error ? ` · ${j.error}` : ""}
        </p>
      ) : null}
      {j && Object.keys(j.stage_log).length ? (
        <ul
          aria-label="Processing steps"
          className="flex flex-wrap gap-x-4 text-[11px] text-[var(--dev-muted)]"
        >
          {Object.entries(j.stage_log).map(([k, v]) => (
            <li key={k}>
              <span className="font-semibold">{k}</span>: {v}
            </li>
          ))}
        </ul>
      ) : null}
      {can.process ? (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            tone="shell"
            leadingIcon={<RefreshCw size={14} />}
            disabledReason={running ? "Analysis is running." : undefined}
            onClick={() =>
              act(
                () => intel!.process(callId, Boolean(j)),
                "Analysis queued. This page updates when it finishes.",
              )
            }
          >
            {j ? "Re-analyse" : "Analyse"}
          </Button>
          {d.transcript?.source === "recording_stt" ? (
            <Button
              size="sm"
              tone="shell"
              variant="secondary"
              disabledReason={running ? "Analysis is running." : undefined}
              onClick={() =>
                act(() => intel!.process(callId, true, true), "Re-transcription queued.")
              }
            >
              Re-transcribe
            </Button>
          ) : null}
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            leadingIcon={<Upload size={14} />}
            onClick={() => setUpload(true)}
          >
            Upload transcript
          </Button>
        </div>
      ) : null}
      <UploadDialog
        open={upload}
        onClose={() => setUpload(false)}
        callId={callId}
        onDone={() => act(async () => undefined, "Transcript uploaded; analysis queued.")}
      />
    </div>
  );
}

function UploadDialog({
  open,
  onClose,
  callId,
  onDone,
}: {
  open: boolean;
  onClose: () => void;
  callId: string;
  onDone: () => void;
}) {
  const { intel } = useIntelligence();
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Upload a transcript"
      description="One line per turn, e.g. “Agent: Hello” / “Customer: Hi”. It is redacted before storage and analysis."
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            disabledReason={text.trim() ? undefined : "Paste the transcript."}
            onClick={() => {
              setBusy(true);
              setErr(null);
              intel!
                .uploadTranscript(callId, text)
                .then(() => {
                  setText("");
                  onClose();
                  onDone();
                })
                .catch((e: unknown) => setErr(describeError(e)))
                .finally(() => setBusy(false));
            }}
          >
            Upload
          </Button>
        </div>
      }
    >
      <label className="flex flex-col gap-1 text-sm">
        <span>Transcript</span>
        <textarea
          className="min-h-48 rounded-[var(--radius-sm)] border border-panel-border bg-transparent p-2 text-sm"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={200000}
        />
      </label>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
    </Dialog>
  );
}

function TranscriptPanel({
  d,
  callId,
  focus,
  unredacted,
  setUnredacted,
}: {
  d: IntelDetail;
  callId: string;
  focus: string[];
  unredacted: boolean;
  setUnredacted: (v: boolean) => void;
}) {
  const { tid, intel, can } = useIntelligence();
  const ok = Boolean(d.transcript && can.transcript);
  const tr = useStableResource<IntelTranscript>(
    ok && tid ? `intel-tr:${tid}:${callId}:${d.transcript?.version}:${unredacted}` : null,
    (signal) => intel!.transcript(callId, unredacted, { signal }),
  );
  useEffect(() => {
    if (focus.length)
      document
        .getElementById(`seg-${focus[0]}`)
        ?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focus]);
  const meta = d.transcript?.metadata ?? {};
  return (
    <Panel
      title="Transcript"
      actions={
        can.unredacted && d.transcript ? (
          <label className="flex items-center gap-1 text-xs">
            <input
              type="checkbox"
              checked={unredacted}
              onChange={(e) => setUnredacted(e.target.checked)}
            />{" "}
            Original text (audited)
          </label>
        ) : null
      }
    >
      {!d.transcript ? (
        <EmptyState
          compact
          title="No transcript"
          description={
            d.job?.status === "transcription_pending"
              ? (d.job.error ?? undefined)
              : "Not analysed yet."
          }
        />
      ) : !can.transcript ? (
        <p className="text-sm text-panel-muted">You do not have permission to read transcripts.</p>
      ) : tr.error ? (
        <p className="text-sm text-red-600">{tr.error}</p>
      ) : !tr.data ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          <p className="mb-2 text-xs text-panel-muted">
            {d.transcript.source.replace("_", " ")} v{d.transcript.version}
            {d.transcript.language ? ` · ${d.transcript.language}` : ""} ·{" "}
            {String(meta.speaker_attribution ?? "")}
            {meta.provider_confidence_mean != null
              ? ` · provider confidence ${String(meta.provider_confidence_mean)}`
              : ""}
            {unredacted && !tr.data.unredacted
              ? " · originals are not kept, showing redacted text"
              : ""}
          </p>
          <p className="mb-2 text-[11px] text-panel-muted">
            Masking (e.g. [PHONE]) is automatic and can miss or over-mask some values.
          </p>
          <ol
            className="flex max-h-[32rem] flex-col gap-1 overflow-y-auto text-sm"
            aria-label="Transcript lines"
          >
            {tr.data.segments.map((s) => (
              <li
                key={s.id}
                id={`seg-${s.id}`}
                className={`rounded px-1 ${focus.includes(s.id) ? "bg-amber-100 dark:bg-amber-900/40" : ""}`}
              >
                <span className="mr-1 text-xs font-semibold uppercase text-panel-muted">
                  {s.speaker}
                  {s.start_ms != null ? ` ${fmtDur(s.start_ms / 1000)}` : ""}
                </span>
                {s.text}
              </li>
            ))}
          </ol>
        </>
      )}
    </Panel>
  );
}

function SignalsPanel({ d, setFocus }: { d: IntelDetail; setFocus: (ids: string[]) => void }) {
  const s = d.signals?.data as
    | {
        overall?: string;
        trend?: string;
        notes?: { signal: string; segment_ids: string[] }[];
        disclaimer?: string;
      }
    | undefined;
  if (!s) return null;
  return (
    <Panel title="Conversational signals" actions={<Badge tone="info">AI-estimated</Badge>}>
      <p className="text-sm">
        Overall: <strong>{s.overall}</strong> · trend: {s.trend}
      </p>
      <ul className="mt-1 flex flex-col gap-1 text-sm">
        {(s.notes ?? []).map((n, k) => (
          <li key={k}>
            <button
              type="button"
              className="text-left underline"
              onClick={() => setFocus(n.segment_ids)}
            >
              {n.signal}
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-panel-muted">
        {s.disclaimer} Never use these alone for decisions about a person.
      </p>
    </Panel>
  );
}

function LabelsPanel({
  d,
  callId,
  setFocus,
  onDone,
}: {
  d: IntelDetail;
  callId: string;
  setFocus: (ids: string[]) => void;
  onDone: () => void;
}) {
  const { tid, intel, can } = useIntelligence();
  const cats = useStableResource<{ items: IntelCategory[] }>(
    can.review && tid ? `intel-cats:${tid}` : null,
    (signal) => intel!.categories({ signal }),
  );
  const [add, setAdd] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const fb = (body: Record<string, unknown>) =>
    intel!
      .feedback(callId, { feedback_type: "label_correction", ...body })
      .then(onDone)
      .catch((e: unknown) => setErr(describeError(e)));
  const groups = useMemo(() => {
    const g: Record<string, IntelDetail["labels"]> = {};
    for (const l of d.labels) (g[l.type] ??= []).push(l);
    return g;
  }, [d.labels]);
  return (
    <Panel title="Topics, intent & objections">
      {d.labels.length === 0 ? <p className="text-sm text-panel-muted">No labels.</p> : null}
      {Object.entries(groups).map(([type, rows]) => (
        <div key={type} className="mb-2">
          <p className="text-xs font-semibold capitalize">{type.replace("_", " ")}</p>
          <ul className="flex flex-col gap-1">
            {rows.map((l) => (
              <li key={l.id} className="flex flex-wrap items-center gap-1 text-sm">
                <button
                  type="button"
                  className={`underline ${l.review_status === "rejected" ? "line-through" : ""}`}
                  onClick={() => setFocus(l.evidence)}
                >
                  {l.label}
                </button>
                <Badge
                  tone={l.source === "ai" ? "info" : l.source === "rule" ? "neutral" : "success"}
                >
                  {l.source === "ai"
                    ? `AI · ${String(l.confidence.stated_certainty ?? "")}`
                    : l.source === "rule"
                      ? "keyword"
                      : "human"}
                </Badge>
                {l.review_status !== "unreviewed" ? (
                  <Badge tone={l.review_status === "confirmed" ? "success" : "danger"}>
                    {l.review_status}
                  </Badge>
                ) : null}
                {can.review && l.source !== "human" && l.review_status === "unreviewed" ? (
                  <>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Confirm ${l.label}`}
                      leadingIcon={<Check size={12} />}
                      onClick={() => fb({ label_id: l.id, verdict: "confirmed" })}
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Reject ${l.label}`}
                      leadingIcon={<X size={12} />}
                      onClick={() => fb({ label_id: l.id, verdict: "rejected" })}
                    />
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ))}
      {can.review ? (
        <div className="mt-2 flex items-end gap-2">
          <div className="flex-1">
            <Select
              label="Add a label"
              value={add}
              onChange={(e) => setAdd(e.target.value)}
              options={[
                { value: "", label: "Choose…" },
                ...(cats.data?.items ?? [])
                  .filter((c) => c.enabled)
                  .map((c) => ({ value: c.id, label: `${c.category_type}: ${c.label}` })),
              ]}
            />
          </div>
          <Button
            size="sm"
            disabledReason={add ? undefined : "Choose a category."}
            onClick={() => fb({ add_category_id: add }).then(() => setAdd(""))}
          >
            Add
          </Button>
        </div>
      ) : null}
      {err ? <p className="mt-1 text-xs text-red-600">{err}</p> : null}
    </Panel>
  );
}

function CorrectSummary({
  callId,
  resultId,
  onDone,
}: {
  callId: string;
  resultId: string;
  onDone: () => void;
}) {
  const { intel } = useIntelligence();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        Correct summary
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Correct the summary"
        description="Your correction is shown next to the AI summary. The original is kept."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              disabledReason={text.trim() ? undefined : "Write the corrected summary."}
              onClick={() =>
                intel!
                  .feedback(callId, {
                    feedback_type: "summary_correction",
                    result_id: resultId,
                    corrected_value: text,
                    reason,
                  })
                  .then(() => {
                    setOpen(false);
                    onDone();
                  })
                  .catch((e: unknown) => setErr(describeError(e)))
              }
            >
              Save correction
            </Button>
          </div>
        }
      >
        <label className="flex flex-col gap-1 text-sm">
          <span>Corrected summary</span>
          <textarea
            className="min-h-28 rounded border border-panel-border bg-transparent p-2"
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={2000}
          />
        </label>
        <Input
          label="Reason (optional)"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={500}
        />
        {err ? <FormAlert tone="error">{err}</FormAlert> : null}
      </Dialog>
    </>
  );
}

function ReviewsPanel({
  d,
  callId,
  onDone,
}: {
  d: IntelDetail;
  callId: string;
  onDone: () => void;
}) {
  const { tid, intel, can } = useIntelligence();
  const cards = useStableResource<{ items: IntelScorecard[] }>(
    can.review && tid ? `intel-cards:${tid}` : null,
    (signal) => intel!.scorecards({ signal }),
  );
  const [editing, setEditing] = useState<IntelReview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  return (
    <Panel title="Quality review">
      {d.reviews.length === 0 ? <p className="text-sm text-panel-muted">No review yet.</p> : null}
      <ul className="flex flex-col gap-2">
        {d.reviews.map((rv) => (
          <li key={rv.id} className="text-sm">
            <p className="font-semibold">
              {rv.scorecard.name} v{rv.scorecard.version}{" "}
              <Badge tone={rv.status === "submitted" ? "success" : "info"}>
                {rv.status.replace("_", " ")}
              </Badge>
            </p>
            <p className="text-xs">
              AI draft: {rv.ai_overall != null ? `${rv.ai_overall}` : "—"}
              {rv.ai_model ? ` (${rv.ai_model}, suggestion only)` : ""} · Human score:{" "}
              {rv.overall_score != null
                ? `${rv.overall_score} ${rv.passed ? "· passed" : "· below threshold"}`
                : "not submitted"}
              {rv.reviewer ? ` · ${rv.reviewer}` : ""}
            </p>
            {can.review ? (
              <Button
                size="sm"
                variant="secondary"
                className="mt-1"
                onClick={() =>
                  rv.status === "submitted"
                    ? intel!
                        .reopenReview(rv.id, "Revision")
                        .then(onDone)
                        .catch((e: unknown) => setErr(describeError(e)))
                    : intel!
                        .startReview(callId, rv.scorecard.id)
                        .then(setEditing)
                        .catch((e: unknown) => setErr(describeError(e)))
                }
              >
                {rv.status === "submitted" ? "Reopen" : "Review"}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      {can.review && d.reviews.length === 0 && cards.data?.items.length ? (
        <Button
          size="sm"
          className="mt-2"
          onClick={() =>
            intel!
              .startReview(callId, cards.data!.items[0]!.id)
              .then(setEditing)
              .catch((e: unknown) => setErr(describeError(e)))
          }
        >
          Start review ({cards.data.items[0]!.name})
        </Button>
      ) : null}
      {err ? <p className="mt-1 text-xs text-red-600">{err}</p> : null}
      {editing ? (
        <ReviewEditor
          review={editing}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            onDone();
          }}
        />
      ) : null}
    </Panel>
  );
}

function ReviewEditor({
  review,
  onClose,
  onDone,
}: {
  review: IntelReview;
  onClose: () => void;
  onDone: () => void;
}) {
  const { intel } = useIntelligence();
  const aiBy = Object.fromEntries(review.ai_items.map((i) => [String(i.code), i]));
  const humanBy = Object.fromEntries(review.human_items.map((i) => [String(i.code), i]));
  const [items, setItems] = useState<
    Record<string, { applicable: boolean; score: string; comment: string }>
  >(() =>
    Object.fromEntries(
      review.criteria.map((c) => {
        const h = humanBy[c.code];
        return [
          c.code,
          {
            applicable: h ? Boolean(h.applicable) : true,
            score: h?.score != null ? String(h.score) : "",
            comment: h?.comment ? String(h.comment) : "",
          },
        ];
      }),
    ),
  );
  const [comments, setComments] = useState(review.comments ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const body = () => ({
    comments,
    items: review.criteria.map((c) => ({
      code: c.code,
      applicable: items[c.code]!.applicable,
      score:
        items[c.code]!.applicable && items[c.code]!.score !== ""
          ? Number(items[c.code]!.score)
          : null,
      comment: items[c.code]!.comment || null,
    })),
  });
  const save = (submit: boolean) => {
    setBusy(true);
    setErr(null);
    intel!
      .saveReview(review.id, body(), submit)
      .then(() => (submit ? onDone() : setErr(null)))
      .catch((e: unknown) => setErr(describeError(e)))
      .finally(() => setBusy(false));
  };
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Review: ${review.scorecard.name}`}
      description="Your scores are final. The AI draft is shown for reference and stored separately."
      className="w-[min(52rem,calc(100vw-2rem))]"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          <Button variant="secondary" loading={busy} onClick={() => save(false)}>
            Save draft
          </Button>
          <Button loading={busy} onClick={() => save(true)}>
            Submit review
          </Button>
        </div>
      }
    >
      <ol className="flex flex-col gap-3">
        {review.criteria.map((c) => {
          const a = aiBy[c.code];
          const it = items[c.code]!;
          const top = c.score_type === "binary" ? 1 : c.scale_max;
          return (
            <li key={c.code} className="rounded border border-panel-border p-2 text-sm">
              <p className="font-semibold">
                {c.label}{" "}
                <span className="text-xs font-normal text-panel-muted">
                  weight {c.weight}
                  {c.required ? " · required" : ""}
                </span>
              </p>
              <p className="text-xs text-panel-muted">{c.description}</p>
              {a ? (
                <p className="mt-1 flex items-center gap-1 text-xs">
                  <Bot size={12} aria-hidden /> AI:{" "}
                  {a.insufficient_evidence
                    ? "insufficient evidence"
                    : a.applicable === false
                      ? "N/A"
                      : `${String(a.score)} / ${top}`}
                  {a.comment ? ` — ${String(a.comment)}` : ""}
                </p>
              ) : null}
              <div className="mt-1 grid gap-2 sm:grid-cols-[auto_8rem_1fr] sm:items-end">
                <label className="flex items-center gap-1 text-xs">
                  <input
                    type="checkbox"
                    checked={!it.applicable}
                    disabled={!c.na_allowed}
                    onChange={(e) =>
                      setItems({ ...items, [c.code]: { ...it, applicable: !e.target.checked } })
                    }
                  />{" "}
                  N/A
                </label>
                <Select
                  label={`Score (0–${top})`}
                  value={it.score}
                  disabled={!it.applicable}
                  onChange={(e) =>
                    setItems({ ...items, [c.code]: { ...it, score: e.target.value } })
                  }
                  options={[
                    { value: "", label: "—" },
                    ...Array.from({ length: top + 1 }, (_, n) => ({
                      value: String(n),
                      label: c.score_type === "binary" ? (n ? "Met" : "Not met") : String(n),
                    })),
                  ]}
                />
                <Input
                  label="Comment"
                  value={it.comment}
                  onChange={(e) =>
                    setItems({ ...items, [c.code]: { ...it, comment: e.target.value } })
                  }
                  maxLength={1000}
                />
              </div>
            </li>
          );
        })}
      </ol>
      <Input
        label="Overall comments"
        value={comments}
        onChange={(e) => setComments(e.target.value)}
        maxLength={2000}
      />
      <p className="mt-1 text-xs text-panel-muted">
        Scores support coaching. Do not use them alone for employment decisions.
      </p>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
    </Dialog>
  );
}
