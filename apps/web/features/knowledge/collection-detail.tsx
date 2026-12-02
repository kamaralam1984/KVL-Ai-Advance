"use client";

import { Archive, ArchiveRestore, ClipboardPaste, FileUp, Files, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";
import { ApiError } from "@/lib/api/client";

import { ACCEPT, PROCESSING, SOURCE_LABEL, bytes, docStatus } from "./labels";
import { useKnowledge } from "./use-knowledge";

export function CollectionDetail({ collectionId }: { collectionId: string }) {
  const router = useRouter();
  const { tid, kb, can } = useKnowledge();
  const col = useResource(
    tid && can.view ? `${tid}:kb-collection:${collectionId}` : null,
    useCallback(
      (s: AbortSignal) => kb!.collection(collectionId, { signal: s }),
      [kb, collectionId],
    ),
  );
  const query = useMemo(
    () => new URLSearchParams({ collection_id: collectionId, page_size: "100" }),
    [collectionId],
  );
  const documents = useResource(
    tid && can.view ? `${tid}:kb-docs:${collectionId}` : null,
    useCallback((s: AbortSignal) => kb!.documents(query, { signal: s }), [kb, query]),
  );
  const processing = documents.data?.items.some((d) => PROCESSING.has(d.status)) ?? false;
  useVisiblePoll(documents.reload, processing ? 2_000 : 30_000);
  const [dialog, setDialog] = useState<"upload" | "paste" | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!can.view) return <EmptyState title="You can’t view the knowledge base" />;
  if (col.error && !col.data)
    return (
      <ErrorState
        title="Couldn’t load this collection"
        description={col.error}
        onRetry={col.reload}
      />
    );
  if (!col.data) return <Skeleton className="h-96" />;
  const c = col.data;
  const archived = c.status === "archived";
  const manageReason = can.manage ? undefined : "Needs the knowledge manage permission.";

  async function act(fn: () => Promise<unknown>, after?: () => void) {
    setError(null);
    try {
      await fn();
      col.reload();
      after?.();
    } catch (err) {
      setError(describeError(err));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title={c.name}
        icon={<Files size={16} />}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              leadingIcon={<FileUp size={14} />}
              disabledReason={archived ? "Restore the collection first." : manageReason}
              onClick={() => setDialog("upload")}
            >
              Upload
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<ClipboardPaste size={14} />}
              disabledReason={archived ? "Restore the collection first." : manageReason}
              onClick={() => setDialog("paste")}
            >
              Paste text
            </Button>
            {archived ? (
              <>
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<ArchiveRestore size={14} />}
                  disabledReason={manageReason}
                  onClick={() => act(() => kb!.restoreCollection(c.id))}
                >
                  Restore
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  leadingIcon={<Trash2 size={14} />}
                  disabledReason={
                    manageReason ??
                    (c.documents ? "Delete or move its documents first." : undefined)
                  }
                  onClick={() =>
                    act(
                      () => kb!.deleteCollection(c.id),
                      () => router.push("/knowledge"),
                    )
                  }
                >
                  Delete
                </Button>
              </>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                leadingIcon={<Archive size={14} />}
                disabledReason={manageReason}
                onClick={() => act(() => kb!.archiveCollection(c.id))}
              >
                Archive
              </Button>
            )}
          </div>
        }
      >
        <p className="text-sm text-panel-muted">
          {c.description || "No description."} ·{" "}
          {c.access === "restricted" ? "Restricted" : "All members"}
          {archived ? " · Archived: not used by search or AI calls" : ""}
        </p>
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      </Panel>

      <Panel title="Documents" icon={<Files size={16} />}>
        {documents.error ? (
          <ErrorState
            title="Couldn’t load documents"
            description={documents.error}
            onRetry={documents.reload}
          />
        ) : !documents.data ? (
          <Skeleton className="h-48" />
        ) : (
          <TableShell
            caption="Documents"
            columns={[
              { key: "title", header: "Title" },
              { key: "status", header: "Status", width: "w-[8rem]" },
              {
                key: "type",
                header: "Source",
                className: "hidden md:table-cell",
                width: "w-[8rem]",
              },
              {
                key: "size",
                header: "Size",
                align: "right",
                className: "hidden sm:table-cell",
                width: "w-[6rem]",
              },
              { key: "updated", header: "Updated", align: "right", width: "w-[7rem]" },
            ]}
            isEmpty={documents.data.items.length === 0}
            empty={
              <EmptyState
                compact
                title="No documents yet"
                description="Upload files or paste text. Processing runs in the background."
              />
            }
          >
            {documents.data.items.map((d) => {
              const st = docStatus(d.status);
              return (
                <tr key={d.id} className="border-b border-panel-border last:border-0">
                  <td className="px-2 py-2">
                    <Link
                      href={`/knowledge/documents/${d.id}`}
                      className="font-medium hover:text-primary-ink"
                    >
                      {d.title}
                    </Link>
                    {d.safe_error ? (
                      <p className="text-xs text-danger-ink">{d.safe_error}</p>
                    ) : null}
                  </td>
                  <td className="px-2 py-2">
                    <Badge tone={st.tone}>{st.label}</Badge>
                  </td>
                  <td className="hidden px-2 py-2 text-sm md:table-cell">
                    {SOURCE_LABEL[d.source_type] ?? d.source_type}
                  </td>
                  <td className="hidden px-2 py-2 text-right tabular sm:table-cell">
                    {bytes(d.size_bytes)}
                  </td>
                  <td className="px-2 py-2 text-right text-xs text-panel-muted">
                    {relativeTime(d.updated_at)}
                  </td>
                </tr>
              );
            })}
          </TableShell>
        )}
      </Panel>

      <AddDialog
        mode={dialog}
        collectionId={c.id}
        onClose={() => setDialog(null)}
        onAdded={() => {
          documents.reload();
          col.reload();
        }}
      />
    </div>
  );
}

function AddDialog({
  mode,
  collectionId,
  onClose,
  onAdded,
}: {
  mode: "upload" | "paste" | null;
  collectionId: string;
  onClose: () => void;
  onAdded: () => void;
}) {
  const { kb } = useKnowledge();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [allowDuplicate, setAllowDuplicate] = useState(false);
  const [duplicates, setDuplicates] = useState<{ id: string; title: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function reset() {
    setFile(null);
    setTitle("");
    setText("");
    setAllowDuplicate(false);
    setDuplicates([]);
    setError(null);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!kb) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "upload" && file) {
        await kb.upload(collectionId, file, { title: title.trim() || undefined, allowDuplicate });
      } else if (mode === "paste") {
        await kb.paste({
          collection_id: collectionId,
          title: title.trim(),
          text,
          allow_duplicate: allowDuplicate,
        });
      }
      reset();
      onAdded();
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.code === "kb_duplicate") {
        const found =
          (err.details as { documents?: { id: string; title: string }[] } | null)?.documents ?? [];
        setDuplicates(found);
      }
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  const reason =
    mode === "upload"
      ? file
        ? undefined
        : "Choose a file."
      : !title.trim()
        ? "Enter a title."
        : !text.trim()
          ? "Paste some text."
          : undefined;
  return (
    <Dialog
      open={mode !== null}
      onClose={() => {
        reset();
        onClose();
      }}
      title={mode === "upload" ? "Upload a document" : "Paste text"}
      description="It becomes searchable when processing finishes."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        {mode === "upload" ? (
          <div className="flex flex-col gap-1.5">
            <label htmlFor="kb-file" className="text-[13px] font-medium">
              File (PDF, Word, TXT, Markdown, CSV, HTML)
            </label>
            <input
              id="kb-file"
              type="file"
              accept={ACCEPT}
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="text-sm"
            />
          </div>
        ) : null}
        <Input
          label={mode === "upload" ? "Title (optional)" : "Title"}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={200}
        />
        {mode === "paste" ? (
          <div className="flex flex-col gap-1.5">
            <label htmlFor="kb-text" className="text-[13px] font-medium">
              Text
            </label>
            <textarea
              id="kb-text"
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={8}
              className="w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface p-2.5 text-sm"
            />
          </div>
        ) : null}
        {duplicates.length ? (
          <div className="text-sm">
            <p>The same content already exists:</p>
            <ul className="list-disc pl-5">
              {duplicates.map((d) => (
                <li key={d.id}>
                  <Link href={`/knowledge/documents/${d.id}`} className="underline">
                    {d.title}
                  </Link>
                </li>
              ))}
            </ul>
            <Checkbox
              label="Add it anyway as a separate document"
              checked={allowDuplicate}
              onChange={(e) => setAllowDuplicate(e.target.checked)}
            />
          </div>
        ) : null}
        {error && !duplicates.length ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={busy} disabledReason={reason}>
            {mode === "upload" ? "Upload" : "Add"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
