"use client";

import {
  Archive,
  ArchiveRestore,
  FileText,
  History,
  RefreshCw,
  Trash2,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { Badge, Button, Dialog, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";

import { JOB_STATUS, PROCESSING, SOURCE_LABEL, bytes, docStatus } from "./labels";
import { useKnowledge } from "./use-knowledge";

export function DocumentDetail({ documentId }: { documentId: string }) {
  const router = useRouter();
  const { tid, kb, can } = useKnowledge();
  const detail = useResource(
    tid && can.view ? `${tid}:kb-doc:${documentId}` : null,
    useCallback((s: AbortSignal) => kb!.document(documentId, { signal: s }), [kb, documentId]),
  );
  const busyDoc = detail.data
    ? PROCESSING.has(detail.data.document.status) ||
      detail.data.jobs.some((j) => j.status === "queued" || j.status === "running")
    : false;
  useVisiblePoll(detail.reload, busyDoc ? 2_000 : null);
  const preview = useResource(
    tid && detail.data?.document.has_searchable_version
      ? `${tid}:kb-preview:${documentId}:${detail.data.versions.find((v) => v.current)?.id}`
      : null,
    useCallback((s: AbortSignal) => kb!.preview(documentId, { signal: s }), [kb, documentId]),
  );
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (!can.view) return <EmptyState title="You can’t view the knowledge base" />;
  if (detail.error && !detail.data)
    return (
      <ErrorState
        title="Couldn’t load this document"
        description={detail.error}
        onRetry={detail.reload}
      />
    );
  if (!detail.data) return <Skeleton className="h-96" />;
  const { document: d, versions, jobs } = detail.data;
  const st = docStatus(d.status);
  const reason = can.manage ? undefined : "Needs the knowledge manage permission.";

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      detail.reload();
    } catch (err) {
      setError(describeError(err));
    }
  }

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div className="flex flex-col gap-4">
        <Panel
          title={d.title}
          icon={<FileText size={16} />}
          actions={
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<RefreshCw size={14} />}
                disabledReason={reason ?? (busyDoc ? "Processing is already running." : undefined)}
                onClick={() => act(() => kb!.reprocess(d.id))}
              >
                Reprocess
              </Button>
              {d.archived ? (
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<ArchiveRestore size={14} />}
                  disabledReason={reason}
                  onClick={() => act(() => kb!.restoreDocument(d.id))}
                >
                  Restore
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<Archive size={14} />}
                  disabledReason={reason}
                  onClick={() => act(() => kb!.archiveDocument(d.id))}
                >
                  Archive
                </Button>
              )}
              <Button
                size="sm"
                variant="danger"
                leadingIcon={<Trash2 size={14} />}
                disabledReason={reason}
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </Button>
            </div>
          }
        >
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
            <div>
              <dt className="text-xs text-panel-muted">Status</dt>
              <dd>
                <Badge tone={st.tone}>{st.label}</Badge>
                {d.archived ? <Badge tone="warning">Archived</Badge> : null}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Searchable</dt>
              <dd>{d.has_searchable_version && !d.archived ? "Yes" : "No"}</dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Source</dt>
              <dd>
                {SOURCE_LABEL[d.source_type] ?? d.source_type}
                {d.source_name ? ` · ${d.source_name}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Size</dt>
              <dd className="tabular">{bytes(d.size_bytes)}</dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Priority</dt>
              <dd className="tabular">{d.priority}</dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Collection</dt>
              <dd>
                <Link
                  href={`/knowledge/collections/${d.collection_id}`}
                  className="underline hover:text-primary-ink"
                >
                  Open collection
                </Link>
              </dd>
            </div>
            {d.tags.length ? (
              <div className="col-span-2">
                <dt className="text-xs text-panel-muted">Tags</dt>
                <dd className="flex flex-wrap gap-1">
                  {d.tags.map((t) => (
                    <Badge key={t}>{t}</Badge>
                  ))}
                </dd>
              </div>
            ) : null}
          </dl>
          {d.safe_error ? <FormAlert tone="error">{d.safe_error}</FormAlert> : null}
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        </Panel>

        <Panel title="Versions" icon={<History size={16} />}>
          <ol className="flex flex-col gap-2" aria-label="Versions">
            {versions.map((v) => {
              const warnings = (v.extraction.warnings as string[] | undefined) ?? [];
              return (
                <li
                  key={v.id}
                  className="rounded-[var(--radius-md)] border border-panel-border p-2.5 text-sm"
                >
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">Version {v.version_number}</span>
                    <Badge
                      tone={v.current ? "success" : v.status === "failed" ? "danger" : "neutral"}
                    >
                      {v.current ? "Searchable" : v.status}
                    </Badge>
                    <span className="text-xs text-panel-muted">
                      {v.chunk_count} passages · {bytes(v.size_bytes)} ·{" "}
                      {relativeTime(v.created_at)}
                      {v.embedding_model
                        ? ` · ${v.embedding_model}`
                        : v.status === "ready"
                          ? " · keyword only"
                          : ""}
                    </span>
                  </p>
                  {warnings.map((w) => (
                    <p key={w} className="text-xs text-warning-ink">
                      {w}
                    </p>
                  ))}
                  {typeof v.extraction.error === "string" ? (
                    <p className="text-xs text-danger-ink">{v.extraction.error}</p>
                  ) : null}
                </li>
              );
            })}
          </ol>
        </Panel>

        <Panel title="Processing jobs" icon={<Workflow size={16} />}>
          {jobs.length === 0 ? (
            <EmptyState compact title="No jobs" />
          ) : (
            <ol className="flex flex-col gap-2" aria-label="Processing jobs">
              {jobs.map((j) => {
                const js = JOB_STATUS[j.status] ?? { label: j.status, tone: "neutral" as const };
                return (
                  <li
                    key={j.id}
                    className="flex flex-wrap items-center justify-between gap-2 text-sm"
                  >
                    <span className="flex flex-wrap items-center gap-2">
                      <Badge tone={js.tone}>{js.label}</Badge>
                      <span className="text-xs text-panel-muted">
                        {j.job_type} · attempt {j.attempt_count}/{j.max_attempts}
                        {j.stage ? ` · ${j.stage}` : ""} · {relativeTime(j.created_at)}
                      </span>
                      {j.safe_error ? (
                        <span className="text-xs text-danger-ink">{j.safe_error}</span>
                      ) : null}
                    </span>
                    <span className="flex gap-2">
                      {["failed", "dead", "cancelled"].includes(j.status) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabledReason={reason}
                          onClick={() => act(() => kb!.retryJob(j.id))}
                        >
                          Retry
                        </Button>
                      ) : null}
                      {["queued", "running"].includes(j.status) ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabledReason={reason}
                          onClick={() => act(() => kb!.cancelJob(j.id))}
                        >
                          Cancel
                        </Button>
                      ) : null}
                    </span>
                  </li>
                );
              })}
            </ol>
          )}
        </Panel>
      </div>

      <Panel title="Extracted text" icon={<FileText size={16} />}>
        {!d.has_searchable_version ? (
          <EmptyState
            compact
            title="Nothing extracted yet"
            description="The text appears here once processing finishes."
          />
        ) : preview.error ? (
          <ErrorState
            title="Couldn’t load the preview"
            description={preview.error}
            onRetry={preview.reload}
          />
        ) : !preview.data ? (
          <Skeleton className="h-64" />
        ) : (
          <>
            <p className="mb-2 text-xs text-panel-muted">
              Version {preview.data.version} · {preview.data.chunks} passages
              {preview.data.truncated ? " · preview truncated" : ""}
            </p>
            <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap rounded-[var(--radius-sm)] bg-panel-sunken p-3 text-sm">
              {preview.data.text}
            </pre>
          </>
        )}
      </Panel>

      <Dialog
        open={confirmDelete}
        onClose={() => setConfirmDelete(false)}
        title="Delete this document?"
        description="Its file, versions and search passages are removed. AI calls stop using it immediately. This cannot be undone."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            onClick={async () => {
              setConfirmDelete(false);
              setError(null);
              try {
                await kb!.deleteDocument(d.id);
                router.push(`/knowledge/collections/${d.collection_id}`);
              } catch (err) {
                setError(describeError(err));
              }
            }}
          >
            Delete document
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
