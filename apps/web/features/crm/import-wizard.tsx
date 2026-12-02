"use client";

import { CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Panel,
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { relativeTime } from "@/features/dashboard/format";
import type { ImportJob, ImportPreview, ImportRowError } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { useCrm } from "./use-crm";
import { useResource } from "./use-resource";

type Step = "upload" | "map" | "preview" | "result";
const POLICIES = [
  {
    value: "skip",
    label: "Skip duplicates (recommended)",
    hint: "Existing leads are left untouched.",
  },
  {
    value: "update",
    label: "Update existing leads",
    hint: "Only fills empty name/company/title/website/language fields and adds tags. Never changes status, owner, consent or clears do-not-contact.",
  },
  {
    value: "create",
    label: "Import as separate leads",
    hint: "Creates new records even when phone or email already exists.",
  },
];

export function ImportWizard() {
  const { handleAuthError } = useAuth();
  const { tid, crm } = useCrm();
  const [step, setStep] = useState<Step>("upload");
  const [job, setJob] = useState<ImportJob | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [policy, setPolicy] = useState("skip");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const [hasFile, setHasFile] = useState(false);
  const history = useResource(
    tid && `${tid}:imports:${step}`,
    useCallback((s: AbortSignal) => crm!.imports({ signal: s }), [crm]),
  );

  // Poll a running import until it finishes.
  useEffect(() => {
    if (step !== "result" || !job || !crm || job.status !== "running") return;
    const id = setInterval(() => {
      crm
        .importJob(job.id)
        .then(setJob)
        .catch((err: unknown) => handleAuthError(err));
    }, 1500);
    return () => clearInterval(id);
  }, [step, job, crm, handleAuthError]);

  async function upload(e: FormEvent) {
    e.preventDefault();
    const file = fileRef.current?.files?.[0];
    if (!crm || !file) return;
    setBusy(true);
    setError(null);
    try {
      const j = await crm.upload(file);
      setJob(j);
      setMapping(j.suggested_mapping);
      setStep("map");
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function runPreview() {
    if (!crm || !job) return;
    setBusy(true);
    setError(null);
    try {
      setPreview(await crm.preview(job.id, mapping));
      setStep("preview");
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function run() {
    if (!crm || !job) return;
    setBusy(true);
    setError(null);
    try {
      await crm.run(job.id, mapping, policy);
      setJob(await crm.importJob(job.id));
      setStep("result");
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setStep("upload");
    setJob(null);
    setPreview(null);
    setMapping({});
    setError(null);
    if (fileRef.current) fileRef.current.value = "";
  }

  const steps: Step[] = ["upload", "map", "preview", "result"];
  return (
    <div className="flex flex-col gap-4">
      <ol aria-label="Import steps" className="flex flex-wrap gap-2 text-[13px]">
        {["Upload", "Map columns", "Review", "Result"].map((label, i) => (
          <li
            key={label}
            aria-current={steps[i] === step ? "step" : undefined}
            className={cn(
              "rounded-full border px-3 py-1",
              steps[i] === step
                ? "border-secondary bg-secondary/15 text-shell-text"
                : steps.indexOf(step) > i
                  ? "border-success/40 text-success"
                  : "border-shell-border text-shell-muted",
            )}
          >
            {i + 1}. {label}
          </li>
        ))}
      </ol>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}

      {step === "upload" ? (
        <Panel title="Upload a file" icon={<Upload size={16} />}>
          <form onSubmit={upload} className="flex flex-col gap-3">
            <label htmlFor="import-file" className="text-[13px] font-medium">
              CSV or Excel (.xlsx) file
            </label>
            <input
              id="import-file"
              ref={fileRef}
              type="file"
              accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(e) => setHasFile(Boolean(e.target.files?.length))}
              className="text-sm file:mr-3 file:rounded-[var(--radius-sm)] file:border file:border-panel-border file:bg-panel-sunken file:px-3 file:py-1.5"
            />
            <ul className="list-disc pl-5 text-xs text-panel-muted">
              <li>Up to 5 MB and 10,000 rows; the first row must contain column names.</li>
              <li>Macro-enabled (.xlsm) and old (.xls) workbooks are not accepted.</li>
              <li>Phone numbers without a country code use your workspace’s country.</li>
              <li>
                Importing never records consent, and never clears an existing do-not-contact flag.
              </li>
            </ul>
            <div>
              <Button
                type="submit"
                loading={busy}
                disabledReason={hasFile ? undefined : "Choose a CSV or Excel file first"}
                leadingIcon={<FileSpreadsheet size={15} aria-hidden="true" />}
              >
                Upload and continue
              </Button>
            </div>
          </form>
        </Panel>
      ) : null}

      {step === "map" && job ? (
        <Panel title={`Map columns — ${job.file_name} (${job.total_rows} rows)`}>
          <p className="mb-3 text-sm text-panel-muted">
            We suggested matches from your column names. Choose “Don’t import” for columns you don’t
            need.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <caption className="sr-only">Column mapping</caption>
              <thead>
                <tr className="border-b border-panel-border text-left text-xs text-panel-muted">
                  <th className="py-2 pr-3 font-medium">Column in file</th>
                  <th className="py-2 pr-3 font-medium">Sample values</th>
                  <th className="py-2 font-medium">Import as</th>
                </tr>
              </thead>
              <tbody>
                {job.headers.map((h, idx) => (
                  <tr key={h} className="border-b border-panel-border/70">
                    <td className="py-2 pr-3 font-medium">{h}</td>
                    <td className="max-w-[16rem] truncate py-2 pr-3 text-panel-muted">
                      {job.sample
                        .map((r) => r[idx])
                        .filter(Boolean)
                        .slice(0, 3)
                        .join(" · ") || "—"}
                    </td>
                    <td className="py-2">
                      <Select
                        label={`Import ${h} as`}
                        hideLabel
                        value={mapping[h] ?? ""}
                        onChange={(e) =>
                          setMapping((m) => {
                            const n = { ...m };
                            if (e.target.value) n[h] = e.target.value;
                            else delete n[h];
                            return n;
                          })
                        }
                        options={[
                          { value: "", label: "Don’t import" },
                          ...Object.entries(job.targets).map(([v, label]) => ({ value: v, label })),
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex gap-2">
            <Button
              loading={busy}
              onClick={() => void runPreview()}
              disabledReason={Object.keys(mapping).length ? undefined : "Map at least one column"}
            >
              Check rows
            </Button>
            <Button variant="ghost" onClick={reset}>
              Start over
            </Button>
          </div>
        </Panel>
      ) : null}

      {step === "preview" && preview && job ? (
        <Panel title="Review before importing">
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Rows", preview.job.total_rows],
              ["Valid", preview.valid_rows],
              ["Invalid (skipped)", preview.invalid_rows],
              ["Duplicates", preview.duplicate_rows],
            ].map(([k, v]) => (
              <div
                key={k as string}
                className="rounded-[var(--radius-sm)] border border-panel-border p-3"
              >
                <dt className="text-xs text-panel-muted">{k}</dt>
                <dd className="text-xl font-semibold tabular">{v}</dd>
              </div>
            ))}
          </dl>
          {preview.errors.length ? (
            <div className="mt-4">
              <h3 className="text-sm font-semibold">First problems found</h3>
              <ul className="mt-1 text-[13px] text-panel-muted">
                {preview.errors.map((e, i) => (
                  <li key={i}>
                    Row {e.row_number}: {e.message}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {preview.duplicate_rows ? (
            <fieldset className="mt-4 flex flex-col gap-2">
              <legend className="mb-1 text-sm font-semibold">
                {preview.duplicate_rows} row(s) match an existing lead or an earlier row (same phone
                or email)
              </legend>
              {POLICIES.map((p) => (
                <label key={p.value} className="flex items-start gap-2 text-sm">
                  <input
                    type="radio"
                    name="policy"
                    value={p.value}
                    checked={policy === p.value}
                    onChange={() => setPolicy(p.value)}
                    className="mt-1 accent-primary"
                  />
                  <span>
                    <span className="font-medium">{p.label}</span>
                    <span className="block text-xs text-panel-muted">{p.hint}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          ) : null}
          <div className="mt-4 flex gap-2">
            <Button
              loading={busy}
              onClick={() => void run()}
              disabledReason={preview.valid_rows ? undefined : "No valid rows to import"}
            >
              Import {preview.valid_rows} valid row(s)
            </Button>
            <Button variant="ghost" onClick={() => setStep("map")}>
              Back to mapping
            </Button>
          </div>
        </Panel>
      ) : null}

      {step === "result" && job ? <ImportResult job={job} onAgain={reset} /> : null}

      <Panel title="Import history">
        {history.error ? (
          <ErrorState
            title="Couldn’t load history"
            description={history.error}
            onRetry={history.reload}
          />
        ) : !history.data ? (
          <Skeleton className="h-16" />
        ) : (
          <TableShell
            caption="Recent imports"
            isEmpty={history.data.imports.length === 0}
            empty={<EmptyState compact title="No imports yet" />}
            columns={[
              { key: "file", header: "File" },
              { key: "status", header: "Status", width: "w-[7rem]" },
              {
                key: "res",
                header: "Created / updated / skipped / invalid",
                width: "w-[16rem]",
                className: "hidden md:table-cell",
              },
              { key: "when", header: "When", width: "w-[7rem]" },
            ]}
          >
            {history.data.imports.map((j) => (
              <tr key={j.id} className="border-b border-panel-border/70 last:border-0">
                <td className="truncate px-2 py-2">
                  {j.file_name}{" "}
                  <span className="text-xs text-panel-muted">· {j.total_rows} rows</span>
                </td>
                <td className="px-2 py-2">
                  <Badge
                    tone={
                      j.status === "completed"
                        ? "success"
                        : j.status === "failed"
                          ? "danger"
                          : "info"
                    }
                  >
                    {j.status}
                  </Badge>
                </td>
                <td className="hidden px-2 py-2 tabular md:table-cell">
                  {j.created_rows} / {j.updated_rows} / {j.skipped_rows} / {j.invalid_rows}
                </td>
                <td className="px-2 py-2 text-panel-muted">{relativeTime(j.created_at)}</td>
              </tr>
            ))}
          </TableShell>
        )}
      </Panel>
    </div>
  );
}

function ImportResult({ job, onAgain }: { job: ImportJob; onAgain: () => void }) {
  const { crm } = useCrm();
  const [errors, setErrors] = useState<ImportRowError[] | null>(null);
  useEffect(() => {
    if (!crm || job.status !== "completed" || !job.invalid_rows) return;
    crm
      .importErrors(job.id)
      .then(setErrors)
      .catch(() => setErrors([]));
  }, [crm, job.id, job.status, job.invalid_rows]);

  if (job.status === "running") {
    return (
      <Panel>
        <p role="status" className="py-6 text-center text-sm">
          Importing {job.total_rows} rows… this page updates automatically.
        </p>
      </Panel>
    );
  }
  if (job.status === "failed") {
    return (
      <Panel>
        <ErrorState
          title="Import failed"
          description={job.error_message ?? "The import stopped."}
        />
      </Panel>
    );
  }
  const duration =
    job.started_at && job.completed_at
      ? Math.max(
          0,
          (new Date(job.completed_at).getTime() - new Date(job.started_at).getTime()) / 1000,
        )
      : null;
  return (
    <Panel title="Import complete" icon={<CheckCircle2 size={16} className="text-success" />}>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5" aria-label="Import results">
        {[
          ["Created", job.created_rows],
          ["Updated", job.updated_rows],
          ["Skipped (duplicates)", job.skipped_rows],
          ["Invalid", job.invalid_rows],
          ["Total rows", job.total_rows],
        ].map(([k, v]) => (
          <div
            key={k as string}
            className="rounded-[var(--radius-sm)] border border-panel-border p-3"
          >
            <dt className="text-xs text-panel-muted">{k}</dt>
            <dd className="text-xl font-semibold tabular">{v}</dd>
          </div>
        ))}
      </dl>
      {duration !== null ? (
        <p className="mt-2 text-xs text-panel-muted">Finished in {duration.toFixed(1)} s.</p>
      ) : null}
      {job.invalid_rows ? (
        <div className="mt-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Rows not imported</h3>
            {crm ? (
              <a
                href={crm.importErrorsCsvUrl(job.id)}
                className="text-sm font-medium text-primary-ink underline"
              >
                Download error report (CSV)
              </a>
            ) : null}
          </div>
          <ul className="mt-1 max-h-48 overflow-y-auto text-[13px] text-panel-muted">
            {(errors ?? []).slice(0, 50).map((e, i) => (
              <li key={i}>
                Row {e.row_number}
                {e.field ? ` (${e.field})` : ""}: {e.error_message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="mt-4 flex gap-2">
        <Link
          href="/crm/leads?sort=created_at&direction=desc"
          className="inline-flex h-9 items-center rounded-[var(--radius-sm)] kvl-key kvl-key-gold px-4 text-sm font-medium "
        >
          View leads
        </Link>
        <Button variant="secondary" onClick={onAgain}>
          Import another file
        </Button>
      </div>
    </Panel>
  );
}
