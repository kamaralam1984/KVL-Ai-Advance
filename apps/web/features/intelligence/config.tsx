"use client";

import { Pencil, Plus, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Device, Lamp } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
  Toggle,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type {
  IntelCategory,
  IntelReview,
  IntelScorecard,
  IntelSettings,
} from "@/lib/api/contracts";

import { useIntelligence, useStableResource } from "./use-intelligence";

const TYPES = [
  "topic",
  "intent",
  "objection",
  "issue",
  "product",
  "resolution",
  "follow_up_reason",
];

// ------------------------------------------------------------------ reviews queue

export function ReviewQueue() {
  const { tid, intel } = useIntelligence();
  const [status, setStatus] = useState("ai_draft");
  const res = useStableResource<{ items: IntelReview[]; total: number }>(
    tid ? `intel-reviews:${tid}:${status}` : null,
    (signal) => intel!.reviews(status || null, { signal }),
  );
  return (
    <div className="flex flex-col gap-3">
      <div className="max-w-56">
        <Select
          label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "ai_draft", label: "AI draft — needs a reviewer" },
            { value: "in_review", label: "In review" },
            { value: "reopened", label: "Reopened" },
            { value: "submitted", label: "Submitted" },
            { value: "", label: "All" },
          ]}
        />
      </div>
      {res.error ? <ErrorState title="Couldn't load reviews" description={res.error} /> : null}
      {!res.data ? (
        <Skeleton className="h-40" />
      ) : (
        <Panel title={`Reviews (${res.data.total})`}>
          <TableShell
            caption="Reviews"
            columns={[
              { key: "call", header: "Call" },
              { key: "card", header: "Scorecard" },
              { key: "ai", header: "AI draft", width: "w-24", align: "right" },
              { key: "human", header: "Human", width: "w-24", align: "right" },
            ]}
            isEmpty={res.data.items.length === 0}
            empty={<p className="px-2 py-3 text-sm text-panel-muted">Nothing here.</p>}
          >
            {res.data.items.map((r) => (
              <tr key={r.id} className="border-b border-panel-border last:border-0">
                <td className="px-2 py-2">
                  <Link className="underline" href={`/intelligence/calls/${r.call_id}`}>
                    {r.agent ?? "Call"} · {new Date(r.updated_at).toLocaleDateString()}
                  </Link>
                </td>
                <td className="px-2 py-2">
                  {r.scorecard.name} <Badge tone="neutral">{r.status.replace("_", " ")}</Badge>
                </td>
                <td className="px-2 py-2 text-right tabular-nums">{r.ai_overall ?? "—"}</td>
                <td className="px-2 py-2 text-right tabular-nums">{r.overall_score ?? "—"}</td>
              </tr>
            ))}
          </TableShell>
        </Panel>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ scorecards

type Crit = IntelScorecard["criteria"][number];

export function Scorecards() {
  const { tid, intel, can } = useIntelligence();
  const res = useStableResource<{ items: IntelScorecard[] }>(
    tid ? `intel-cards:${tid}` : null,
    (signal) => intel!.scorecards({ signal }),
  );
  const [edit, setEdit] = useState<IntelScorecard | "new" | null>(null);
  if (res.error) return <ErrorState title="Couldn't load scorecards" description={res.error} />;
  if (!res.data) return <Skeleton className="h-40" />;
  return (
    <div className="flex flex-col gap-3">
      {res.data.items.map((sc) => (
        <Panel
          key={sc.id}
          title={`${sc.name} · v${sc.version}`}
          actions={
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Pencil size={14} />}
              disabledReason={can.scorecards ? undefined : "You need scorecard permission."}
              onClick={() => setEdit(sc)}
            >
              Edit
            </Button>
          }
        >
          <p className="text-sm text-panel-muted">
            Pass at {sc.pass_threshold}% · AI drafts {sc.ai_drafts ? "on" : "off"} ·{" "}
            {sc.enabled ? "enabled" : "disabled"}
            {sc.description ? ` · ${sc.description}` : ""}
          </p>
          <ul className="mt-2 grid gap-1 text-sm md:grid-cols-2">
            {sc.criteria.map((c) => (
              <li key={c.code}>
                <span className="font-semibold">{c.label}</span>{" "}
                <span className="text-xs text-panel-muted">
                  ({c.score_type === "binary" ? "met / not met" : `0–${c.scale_max}`}, weight{" "}
                  {c.weight}
                  {c.required ? ", required" : ""})
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      ))}
      {can.scorecards ? (
        <div>
          <Button leadingIcon={<Plus size={14} />} onClick={() => setEdit("new")}>
            New scorecard
          </Button>
        </div>
      ) : null}
      {edit ? (
        <ScorecardEditor
          card={edit === "new" ? null : edit}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            res.reload();
          }}
        />
      ) : null}
    </div>
  );
}

function ScorecardEditor({
  card,
  onClose,
  onSaved,
}: {
  card: IntelScorecard | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { intel } = useIntelligence();
  const [name, setName] = useState(card?.name ?? "");
  const [threshold, setThreshold] = useState(card?.pass_threshold ?? 70);
  const [aiDrafts, setAiDrafts] = useState(card?.ai_drafts ?? true);
  const [enabled, setEnabled] = useState(card?.enabled ?? true);
  const [crit, setCrit] = useState<Omit<Crit, "id">[]>(
    card?.criteria.map((c) => ({ ...c, id: undefined })) ?? [
      {
        code: "greeting",
        label: "Greeting",
        description: "Greets the customer and introduces themselves.",
        weight: 10,
        score_type: "binary",
        scale_max: 5,
        required: false,
        evidence_required: true,
        na_allowed: true,
      },
    ],
  );
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const upd = (n: number, patch: Partial<Crit>) =>
    setCrit(crit.map((c, k) => (k === n ? { ...c, ...patch } : c)));
  return (
    <Dialog
      open
      onClose={onClose}
      title={card ? `Edit ${card.name}` : "New scorecard"}
      description="Saving creates a new version; reviews already started keep the criteria they began with."
      className="w-[min(56rem,calc(100vw-2rem))]"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            leadingIcon={<Save size={14} />}
            disabledReason={
              name.trim() && crit.length
                ? undefined
                : "Name and at least one criterion are required."
            }
            onClick={() => {
              setBusy(true);
              setErr(null);
              intel!
                .saveScorecard(card?.id ?? null, {
                  name,
                  pass_threshold: threshold,
                  ai_drafts: aiDrafts,
                  enabled,
                  criteria: crit,
                })
                .then(onSaved)
                .catch((e: unknown) => setErr(describeError(e)))
                .finally(() => setBusy(false));
            }}
          >
            Save scorecard
          </Button>
        </div>
      }
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} />
        <Input
          label="Pass threshold (%)"
          type="number"
          min={0}
          max={100}
          value={threshold}
          onChange={(e) => setThreshold(Number(e.target.value))}
        />
        <div className="flex flex-col gap-2">
          <Toggle label="AI drafts" checked={aiDrafts} onCheckedChange={setAiDrafts} />
          <Toggle label="Enabled" checked={enabled} onCheckedChange={setEnabled} />
        </div>
      </div>
      <ol className="mt-3 flex flex-col gap-2">
        {crit.map((c, n) => (
          <li key={n} className="grid gap-2 rounded border border-panel-border p-2 sm:grid-cols-6">
            <Input
              label="Code"
              value={c.code}
              onChange={(e) =>
                upd(n, { code: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_") })
              }
              maxLength={40}
            />
            <Input
              label="Label"
              value={c.label}
              onChange={(e) => upd(n, { label: e.target.value })}
              maxLength={80}
            />
            <div className="sm:col-span-2">
              <Input
                label="What a reviewer checks"
                value={c.description}
                onChange={(e) => upd(n, { description: e.target.value })}
                maxLength={500}
              />
            </div>
            <Input
              label="Weight"
              type="number"
              min={1}
              max={100}
              value={c.weight}
              onChange={(e) => upd(n, { weight: Number(e.target.value) })}
            />
            <Select
              label="Type"
              value={c.score_type}
              onChange={(e) => upd(n, { score_type: e.target.value })}
              options={[
                { value: "binary", label: "Met / not met" },
                { value: "scale", label: "Scale 0–5" },
              ]}
            />
            <Checkbox
              label="Required"
              checked={c.required}
              onChange={(e) => upd(n, { required: e.target.checked })}
            />
            <Checkbox
              label="N/A allowed"
              checked={c.na_allowed && !c.required}
              disabled={c.required}
              onChange={(e) => upd(n, { na_allowed: e.target.checked })}
            />
            <Checkbox
              label="Evidence required"
              checked={c.evidence_required}
              onChange={(e) => upd(n, { evidence_required: e.target.checked })}
            />
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Remove ${c.label || "criterion"}`}
              leadingIcon={<Trash2 size={14} />}
              onClick={() => setCrit(crit.filter((_, k) => k !== n))}
            />
          </li>
        ))}
      </ol>
      <Button
        className="mt-2"
        size="sm"
        variant="secondary"
        leadingIcon={<Plus size={14} />}
        onClick={() =>
          setCrit([
            ...crit,
            {
              code: `criterion_${crit.length + 1}`,
              label: "",
              description: "",
              weight: 10,
              score_type: "binary",
              scale_max: 5,
              required: false,
              evidence_required: true,
              na_allowed: true,
            },
          ])
        }
      >
        Add criterion
      </Button>
      {err ? <FormAlert tone="error">{err}</FormAlert> : null}
    </Dialog>
  );
}

// ------------------------------------------------------------------ taxonomy

export function Taxonomy() {
  const { tid, intel, can } = useIntelligence();
  const res = useStableResource<{ items: IntelCategory[] }>(
    tid ? `intel-cats:${tid}` : null,
    (signal) => intel!.categories({ signal }),
  );
  const [draft, setDraft] = useState({ category_type: "topic", code: "", label: "", keywords: "" });
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  if (res.error) return <ErrorState title="Couldn't load categories" description={res.error} />;
  if (!res.data) return <Skeleton className="h-40" />;
  const act = (p: Promise<unknown>, ok: string) =>
    p
      .then(() => {
        setMsg({ tone: "success", text: ok });
        res.reload();
      })
      .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }));
  const ro = can.taxonomy ? undefined : "You need taxonomy permission.";
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-panel-muted">
        Starter categories are examples — edit them for your business. Keywords label calls without
        AI (with the matching lines as evidence); the AI can only choose from enabled categories.
      </p>
      {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
      {TYPES.filter((ty) => res.data!.items.some((c) => c.category_type === ty)).map((ty) => (
        <Panel key={ty} title={ty.replace(/_/g, " ")}>
          <ul className="flex flex-col gap-1 text-sm">
            {res
              .data!.items.filter((c) => c.category_type === ty)
              .map((c) => (
                <li key={c.id} className="flex flex-wrap items-center gap-2">
                  <span className={c.enabled ? "font-semibold" : "text-panel-muted line-through"}>
                    {c.label}
                  </span>
                  <span className="text-xs text-panel-muted">
                    {c.keywords.join(", ") || "no keywords"}
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabledReason={ro}
                    onClick={() =>
                      act(intel!.updateCategory(c.id, { enabled: !c.enabled }), "Saved.")
                    }
                  >
                    {c.enabled ? "Disable" : "Enable"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Delete ${c.label}`}
                    leadingIcon={<Trash2 size={14} />}
                    disabledReason={ro}
                    onClick={() => act(intel!.deleteCategory(c.id), "Deleted.")}
                  />
                </li>
              ))}
          </ul>
        </Panel>
      ))}
      {can.taxonomy ? (
        <form
          aria-label="New category"
          className="grid gap-2 sm:grid-cols-5 sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            void act(
              intel!.createCategory({
                ...draft,
                keywords: draft.keywords
                  .split(",")
                  .map((k) => k.trim())
                  .filter(Boolean),
              }),
              "Category added.",
            ).then(() => setDraft({ ...draft, code: "", label: "", keywords: "" }));
          }}
        >
          <Select
            label="Type"
            value={draft.category_type}
            onChange={(e) => setDraft({ ...draft, category_type: e.target.value })}
            options={TYPES.map((v) => ({ value: v, label: v.replace(/_/g, " ") }))}
          />
          <Input
            label="Code"
            value={draft.code}
            onChange={(e) =>
              setDraft({ ...draft, code: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_") })
            }
            maxLength={40}
          />
          <Input
            label="Label"
            value={draft.label}
            onChange={(e) => setDraft({ ...draft, label: e.target.value })}
            maxLength={80}
          />
          <Input
            label="Keywords (comma separated)"
            value={draft.keywords}
            onChange={(e) => setDraft({ ...draft, keywords: e.target.value })}
          />
          <Button
            type="submit"
            leadingIcon={<Plus size={14} />}
            disabledReason={draft.code && draft.label ? undefined : "Code and label are required."}
          >
            Add category
          </Button>
        </form>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------ settings

export function IntelligenceSettingsPanel() {
  const { tid, intel, can } = useIntelligence();
  const res = useStableResource<IntelSettings>(tid ? `intel-settings:${tid}` : null, (signal) =>
    intel!.settings({ signal }),
  );
  const [draft, setDraft] = useState<Partial<IntelSettings>>({});
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (res.error) return <ErrorState title="Couldn't load settings" description={res.error} />;
  if (!res.data) return <Skeleton className="h-48" />;
  const s = { ...res.data, ...draft };
  const ro = can.settings ? undefined : "You need intelligence settings permission.";
  const tog = (k: keyof IntelSettings, label: string) => (
    <Toggle
      key={k}
      label={label}
      tone="shell"
      checked={Boolean(s[k])}
      disabledReason={ro}
      onCheckedChange={(v) => setDraft({ ...draft, [k]: v })}
    />
  );
  return (
    <Device
      title="Intelligence engine"
      subtitle={`${s.processing_version} · redaction ${s.redaction_version}`}
      status={
        <Lamp
          on={s.ai_configured && s.ai_enabled}
          label={s.ai_configured ? (s.ai_enabled ? "AI on" : "AI off") : "AI key missing"}
          tone={s.ai_configured ? "ok" : "warn"}
        />
      }
    >
      {!s.ai_configured ? (
        <p className="mb-2 text-xs text-[var(--dev-warn,#f5b400)]">
          ANTHROPIC_API_KEY is not set on the server: calls get keyword labels only, no summaries or
          AI scorecard drafts.
        </p>
      ) : null}
      <div className="grid gap-4 md:grid-cols-3">
        <div className="flex flex-col gap-2">
          {tog("auto_process", "Analyse completed calls automatically")}
          {tog("ai_enabled", "AI summaries, labels and scorecard drafts")}
          {tog("sentiment_enabled", "Conversational signals (AI-estimated)")}
          <Select
            label="AI model"
            value={s.ai_model}
            disabled={Boolean(ro)}
            onChange={(e) => setDraft({ ...draft, ai_model: e.target.value })}
            options={[
              { value: "claude-opus-5-5", label: "Claude Opus 5.5 (best quality)" },
              { value: "claude-haiku-5-5", label: "Claude Haiku 5.5 (lower cost)" },
            ]}
          />
          {tog(
            "transcription_enabled",
            `Transcribe call-center recordings${s.transcription_configured ? "" : " (DEEPGRAM_API_KEY missing)"}`,
          )}
        </div>
        <div className="flex flex-col gap-2">
          <p className="text-xs font-bold tracking-widest uppercase text-[var(--dev-muted)]">
            Redaction (before storage and AI)
          </p>
          {tog("redact_phone", "Phone numbers")}
          {tog("redact_email", "Email addresses")}
          {tog("redact_payment", "Payment cards (Luhn-checked)")}
          {tog("redact_gov_id", "Government IDs (Aadhaar, PAN, SSN)")}
          {tog("store_original", "Keep original text (permissioned, audited)")}
          <p className="text-[11px] text-[var(--dev-muted)]">
            Pattern masking can miss values or over-mask; review transcripts that matter.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-6">
          <Knob
            label="Keep data"
            value={s.retention_days}
            min={7}
            max={730}
            step={1}
            disabled={Boolean(ro)}
            format={(v) => `${v} days`}
            onChange={(v) => setDraft({ ...draft, retention_days: v })}
            hint="Transcripts and AI results are deleted after this."
          />
          <Knob
            label="Min. cohort"
            value={s.min_cohort}
            min={1}
            max={50}
            step={1}
            disabled={Boolean(ro)}
            format={(v) => `${v} calls`}
            onChange={(v) => setDraft({ ...draft, min_cohort: v })}
            hint="Per-agent coaching needs at least this many reviewed calls."
          />
        </div>
      </div>
      {msg ? (
        <div className="mt-3">
          <FormAlert tone={msg.tone}>{msg.text}</FormAlert>
        </div>
      ) : null}
      <div className="mt-3 flex gap-2">
        <Button
          tone="shell"
          leadingIcon={<Save size={14} />}
          loading={busy}
          disabledReason={ro ?? (Object.keys(draft).length ? undefined : "No changes.")}
          onClick={() => {
            setBusy(true);
            setMsg(null);
            intel!
              .saveSettings({ version: res.data!.version, ...draft })
              .then((saved) => {
                res.setData(saved);
                setDraft({});
                setMsg({ tone: "success", text: "Settings saved." });
              })
              .catch((e: unknown) => setMsg({ tone: "error", text: describeError(e) }))
              .finally(() => setBusy(false));
          }}
        >
          Save settings
        </Button>
        {Object.keys(draft).length ? (
          <Button tone="shell" variant="ghost" onClick={() => setDraft({})}>
            Discard
          </Button>
        ) : null}
      </div>
    </Device>
  );
}
