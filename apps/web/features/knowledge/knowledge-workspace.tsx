"use client";

import { Brain, FolderPlus, Info, Library, Search } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useCallback, useState } from "react";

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
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import type { KbCollection, KbDiagnostics, KbSearch } from "@/lib/api/contracts";

import { bytes } from "./labels";
import { useKnowledge } from "./use-knowledge";

export function KnowledgeWorkspace() {
  const { tid, kb, can } = useKnowledge();
  const overview = useResource(
    tid && can.view ? `${tid}:kb-overview` : null,
    useCallback((s: AbortSignal) => kb!.overview({ signal: s }), [kb]),
  );
  if (!can.view) {
    return (
      <EmptyState
        title="The knowledge base isn't available for your role"
        description="Ask a workspace admin for knowledge access."
      />
    );
  }
  const o = overview.data;
  return (
    <div className="flex flex-col gap-4">
      {overview.error ? (
        <ErrorState
          title="Couldn’t load the knowledge base"
          description={overview.error}
          onRetry={overview.reload}
        />
      ) : !o ? (
        <Skeleton className="h-24" />
      ) : (
        <Panel title="Overview" icon={<Brain size={16} />}>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <Stat label="Collections" value={o.collections} />
            <Stat label="Documents" value={o.documents} />
            <Stat label="Ready" value={o.by_status.ready ?? 0} />
            <Stat
              label="Failed jobs"
              value={o.failed_jobs}
              tone={o.failed_jobs ? "danger" : undefined}
            />
          </dl>
          <p className="mt-3 flex items-start gap-2 text-xs text-panel-muted">
            <Info size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
            <span>
              {o.embeddings.configured
                ? `Semantic + keyword search (${o.embeddings.model}).`
                : (o.embeddings.reason ?? "Keyword search only.")}{" "}
              Uploads up to {bytes(o.limits.max_upload_bytes)}, {o.limits.max_pages} PDF pages,{" "}
              {o.limits.max_csv_rows.toLocaleString()} CSV rows. Scanned PDFs need OCR (not
              available yet).
              {o.last_updated ? ` Last change ${relativeTime(o.last_updated)}.` : ""}
            </span>
          </p>
        </Panel>
      )}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <CollectionsPanel onChanged={overview.reload} />
        <SearchPanel />
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "danger" }) {
  return (
    <div>
      <dt className="text-xs text-panel-muted">{label}</dt>
      <dd
        className={
          tone === "danger"
            ? "text-lg font-semibold tabular text-danger-ink"
            : "text-lg font-semibold tabular"
        }
      >
        {value.toLocaleString()}
      </dd>
    </div>
  );
}

function CollectionsPanel({ onChanged }: { onChanged: () => void }) {
  const { tid, kb, can } = useKnowledge();
  const [status, setStatus] = useState<"active" | "archived">("active");
  const [open, setOpen] = useState(false);
  const list = useResource(
    tid ? `${tid}:kb-collections:${status}` : null,
    useCallback((s: AbortSignal) => kb!.collections(status, { signal: s }), [kb, status]),
  );
  return (
    <Panel
      title="Collections"
      icon={<Library size={16} />}
      actions={
        <div className="flex items-end gap-2">
          <Select
            label="Show"
            hideLabel
            value={status}
            onChange={(e) => setStatus(e.target.value as "active" | "archived")}
            options={[
              { value: "active", label: "Active" },
              { value: "archived", label: "Archived" },
            ]}
          />
          <Button
            size="sm"
            leadingIcon={<FolderPlus size={14} />}
            disabledReason={
              can.manage ? undefined : "Creating collections needs the knowledge manage permission."
            }
            onClick={() => setOpen(true)}
          >
            New collection
          </Button>
        </div>
      }
    >
      {list.error ? (
        <ErrorState
          title="Couldn’t load collections"
          description={list.error}
          onRetry={list.reload}
        />
      ) : !list.data ? (
        <Skeleton className="h-40" />
      ) : list.data.length === 0 ? (
        <EmptyState
          compact
          title={status === "active" ? "No collections yet" : "No archived collections"}
          description="Collections group documents and decide who can use them."
        />
      ) : (
        <ul className="flex flex-col divide-y divide-panel-border" aria-label="Collections">
          {list.data.map((c) => (
            <CollectionRow key={c.id} c={c} />
          ))}
        </ul>
      )}
      <CreateCollectionDialog
        open={open}
        onClose={() => setOpen(false)}
        onCreated={() => {
          list.reload();
          onChanged();
        }}
      />
    </Panel>
  );
}

function CollectionRow({ c }: { c: KbCollection }) {
  const processing = Object.entries(c.by_status)
    .filter(([s]) => !["ready", "failed", "cancelled", "stale"].includes(s))
    .reduce((n, [, v]) => n + v, 0);
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2.5">
      <div className="min-w-0">
        <Link
          href={`/knowledge/collections/${c.id}`}
          className="font-medium hover:text-primary-ink"
        >
          {c.name}
        </Link>
        <p className="text-xs text-panel-muted">
          {c.documents} document{c.documents === 1 ? "" : "s"} · {c.chunks} passages
          {c.last_updated ? ` · updated ${relativeTime(c.last_updated)}` : ""}
        </p>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {c.access === "restricted" ? <Badge tone="warning">Restricted</Badge> : null}
        {processing ? <Badge tone="info">{processing} processing</Badge> : null}
        {c.by_status.failed ? <Badge tone="danger">{c.by_status.failed} failed</Badge> : null}
        {c.language ? <Badge>{c.language}</Badge> : null}
      </div>
    </li>
  );
}

function CreateCollectionDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const { kb } = useKnowledge();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [language, setLanguage] = useState("");
  const [access, setAccess] = useState<"all_members" | "restricted">("all_members");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!kb) return;
    setBusy(true);
    setError(null);
    try {
      await kb.createCollection({
        name: name.trim(),
        description: description.trim() || undefined,
        language: language || null,
        access,
      });
      setName("");
      setDescription("");
      onCreated();
      onClose();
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
      title="New collection"
      description="Group related documents. Access applies to search and AI calls."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <Input
          label="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          required
        />
        <Input
          label="Description"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          maxLength={1000}
        />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Select
            label="Language"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            options={[
              { value: "", label: "Not set" },
              { value: "multi", label: "Mixed (Hindi + English)" },
              { value: "hi", label: "Hindi" },
              { value: "en", label: "English" },
            ]}
          />
          <Select
            label="Who can use it"
            value={access}
            onChange={(e) => setAccess(e.target.value as "all_members" | "restricted")}
            options={[
              { value: "all_members", label: "All members with knowledge access" },
              { value: "restricted", label: "Only managers and listed members" },
            ]}
          />
        </div>
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabledReason={name.trim().length < 2 ? "Enter a name (2+ characters)." : undefined}
          >
            Create
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function SearchPanel() {
  const { kb, can } = useKnowledge();
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"hybrid" | "keyword" | "semantic">("hybrid");
  const [showDiag, setShowDiag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<KbSearch | KbDiagnostics | null>(null);

  async function run(e: FormEvent) {
    e.preventDefault();
    if (!kb || !query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const body = { query: query.trim(), mode, limit: 10 };
      setResult(showDiag && can.diagnostics ? await kb.diagnostics(body) : await kb.search(body));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  const diag = result && "diagnostics" in result ? result : null;
  return (
    <Panel title="Search" icon={<Search size={16} />}>
      <form className="flex flex-col gap-2" onSubmit={run} role="search">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[12rem] flex-1">
            <Input
              label="Search the knowledge base"
              hideLabel
              placeholder="Ask in English or Hindi…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              maxLength={500}
            />
          </div>
          <Select
            label="Mode"
            hideLabel
            value={mode}
            onChange={(e) => setMode(e.target.value as typeof mode)}
            options={[
              { value: "hybrid", label: "Hybrid" },
              { value: "keyword", label: "Keyword" },
              { value: "semantic", label: "Semantic" },
            ]}
          />
          <Button
            type="submit"
            loading={busy}
            disabledReason={query.trim() ? undefined : "Type something to search."}
          >
            Search
          </Button>
        </div>
        {can.diagnostics ? (
          <label className="flex items-center gap-2 text-xs text-panel-muted">
            <input
              type="checkbox"
              checked={showDiag}
              onChange={(e) => setShowDiag(e.target.checked)}
              className="size-4 accent-primary"
            />
            Show retrieval diagnostics (ranks, scores, index)
          </label>
        ) : null}
      </form>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {result ? (
        <div className="mt-3 flex flex-col gap-2">
          {result.degraded_reason ? (
            <p className="text-xs text-warning-ink">{result.degraded_reason}</p>
          ) : null}
          {result.hits.length === 0 ? (
            <EmptyState
              compact
              title="No matching passages"
              description="Only ready documents in collections you can use are searched."
            />
          ) : (
            <ol className="flex flex-col gap-2" aria-label="Search results">
              {result.hits.map((h, i) => (
                <li
                  key={h.chunk_id}
                  className="rounded-[var(--radius-md)] border border-panel-border p-3"
                >
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    <Link
                      href={`/knowledge/documents/${h.document_id}`}
                      className="hover:text-primary-ink"
                    >
                      {h.title}
                    </Link>
                    <span className="text-xs font-normal text-panel-muted">
                      {h.collection}
                      {h.anchor ? ` · ${h.anchor}` : ""}
                    </span>
                    {h.stale ? <Badge tone="warning">Review due</Badge> : null}
                  </p>
                  <p className="mt-1 whitespace-pre-line text-sm text-panel-text">{h.snippet}</p>
                  {diag ? (
                    <p className="mt-1 font-mono text-[11px] text-panel-muted">
                      #{i + 1} · rrf {h.score.toFixed(4)} · keyword{" "}
                      {diag.hits[i]?.keyword_rank ?? "—"} · semantic{" "}
                      {diag.hits[i]?.semantic_rank ?? "—"}
                      {diag.hits[i]?.semantic_distance != null
                        ? ` (dist ${diag.hits[i]!.semantic_distance!.toFixed(3)})`
                        : ""}{" "}
                      · priority {h.priority}
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          )}
          {diag ? (
            <p className="font-mono text-[11px] text-panel-muted">
              {String(diag.index.fusion)} · {JSON.stringify(diag.diagnostics)}
            </p>
          ) : null}
        </div>
      ) : null}
    </Panel>
  );
}
