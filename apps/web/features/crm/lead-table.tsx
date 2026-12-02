"use client";

import { ArrowDown, ArrowUp, Columns3, Download, Filter, Plus, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Select,
  Skeleton,
  useToast,
} from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { relativeTime } from "@/features/dashboard/format";
import { LEAD_SOURCES, LEAD_STATUSES, type Lead } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { EligibilityChip, StatusChip, TagChip } from "./chips";
import { SOURCE_LABEL, STATUS_LABEL } from "./labels";
import { useCrm } from "./use-crm";
import { useResource } from "./use-resource";

const FILTER_KEYS = [
  "q",
  "status",
  "assigned",
  "source",
  "tag",
  "eligibility",
  "archived",
  "next_action",
] as const;
const OPTIONAL_COLUMNS = {
  phone: "Phone",
  email: "Email",
  source: "Source",
  tags: "Tags",
  eligibility: "Contact",
  language: "Language",
  last_activity: "Last activity",
  created: "Created",
} as const;
type OptionalColumn = keyof typeof OPTIONAL_COLUMNS;
const DEFAULT_COLUMNS: OptionalColumn[] = [
  "phone",
  "email",
  "tags",
  "eligibility",
  "last_activity",
];
const COLUMNS_KEY = "kvl.crm.columns";

function readColumns(): OptionalColumn[] {
  try {
    const v = JSON.parse(window.localStorage.getItem(COLUMNS_KEY) ?? "null") as unknown;
    if (Array.isArray(v)) return v.filter((c): c is OptionalColumn => c in OPTIONAL_COLUMNS);
  } catch {
    /* ignore */
  }
  return DEFAULT_COLUMNS;
}

export function LeadTable() {
  const { canTenant, handleAuthError } = useAuth();
  const { notify } = useToast();
  const { tid, crm, assignees, tags } = useCrm();
  const router = useRouter();
  const pathname = usePathname();
  const paramString = useSearchParams()?.toString() ?? "";
  const query = useMemo(() => new URLSearchParams(paramString), [paramString]);
  const [search, setSearch] = useState(query.get("q") ?? "");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [allMatching, setAllMatching] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [columns, setColumns] = useState<OptionalColumn[]>(DEFAULT_COLUMNS);
  const [colMenu, setColMenu] = useState(false);
  const [bulk, setBulk] = useState<null | "assign" | "status" | "add_tags" | "archive" | "set_dnc">(
    null,
  );
  const [bulkValue, setBulkValue] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setColumns(readColumns()), 0);
    return () => clearTimeout(id);
  }, []);

  const setQuery = useCallback(
    (mut: (q: URLSearchParams) => void, { keepPage = false }: { keepPage?: boolean } = {}) => {
      const q = new URLSearchParams(query.toString());
      mut(q);
      if (!keepPage) q.delete("page"); // any filter/sort change returns to page 1
      router.replace(`${pathname}?${q.toString()}`);
      setSelected(new Set());
      setAllMatching(false);
    },
    [query, router, pathname],
  );

  // Debounced search → URL.
  useEffect(() => {
    if ((query.get("q") ?? "") === search) return;
    const id = setTimeout(
      () => setQuery((q) => (search ? q.set("q", search) : q.delete("q"))),
      300,
    );
    return () => clearTimeout(id);
  }, [search, query, setQuery]);

  const listKey = tid ? `${tid}:leads:${query.toString()}` : null;
  const fetchList = useCallback((s: AbortSignal) => crm!.leads(query, { signal: s }), [crm, query]);
  const list = useResource(listKey, fetchList);
  const page = Number(query.get("page") ?? "1");
  const pageSize = Number(query.get("page_size") ?? "25");
  const sort = query.get("sort") ?? "created_at";
  const direction = query.get("direction") ?? "desc";
  const activeFilters = FILTER_KEYS.filter((k) => k !== "q" && query.getAll(k).length > 0).length;

  function toggleColumn(c: OptionalColumn) {
    const next = columns.includes(c) ? columns.filter((x) => x !== c) : [...columns, c];
    setColumns(next);
    try {
      window.localStorage.setItem(COLUMNS_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
  }

  function sortBy(key: string) {
    setQuery((q) => {
      const same = (q.get("sort") ?? "created_at") === key;
      q.set("sort", key);
      q.set(
        "direction",
        same && (q.get("direction") ?? "desc") === "desc"
          ? "asc"
          : same
            ? "desc"
            : key === "name"
              ? "asc"
              : "desc",
      );
    });
  }

  function filterPayload() {
    return {
      q: query.get("q") || undefined,
      status: query.getAll("status"),
      assigned: query.get("assigned") || undefined,
      source: query.getAll("source"),
      tag_ids: query.getAll("tag"),
      eligibility: query.getAll("eligibility"),
      archived: (query.get("archived") as "active" | "archived" | "all" | null) ?? "active",
    };
  }

  async function runBulk() {
    if (!crm || !bulk) return;
    setBusy(true);
    const params: Record<string, unknown> =
      bulk === "assign"
        ? { user_id: bulkValue || null }
        : bulk === "status"
          ? { status: bulkValue }
          : bulk === "add_tags"
            ? { tag_ids: [bulkValue] }
            : bulk === "set_dnc"
              ? { reason: bulkValue || "Bulk do-not-contact" }
              : {};
    try {
      const r = await crm.bulk({
        action: bulk,
        params,
        ...(allMatching ? { filter: filterPayload() } : { lead_ids: [...selected] }),
      });
      notify({
        tone: r.failed.length ? "warning" : "success",
        title: `Updated ${r.succeeded} of ${r.matched} lead(s)`,
        description: r.failed.length
          ? `${r.failed.length} skipped (no permission or not found).`
          : undefined,
      });
      setBulk(null);
      setSelected(new Set());
      setAllMatching(false);
      list.reload();
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Bulk action failed", description: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  async function exportCsv() {
    if (!crm) return;
    setBusy(true);
    try {
      const res = await crm.exportCsv(
        selected.size && !allMatching ? { lead_ids: [...selected] } : { filter: filterPayload() },
      );
      const blob = await res.blob();
      const href = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = href;
      a.download =
        /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? "leads.csv";
      a.click();
      URL.revokeObjectURL(href);
      notify({
        tone: "success",
        title: `Exported ${res.headers.get("x-export-rows") ?? ""} lead(s)`,
      });
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Export failed", description: describeError(err) });
    } finally {
      setBusy(false);
    }
  }

  const items = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const allOnPage = items.length > 0 && items.every((l) => selected.has(l.id));
  const selectionCount = allMatching ? total : selected.size;
  const show = (c: OptionalColumn) => columns.includes(c);

  return (
    <section className="flex flex-col gap-3" aria-label="Leads">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-0 flex-1 sm:max-w-sm">
          <Search
            size={15}
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-panel-muted"
          />
          <input
            type="search"
            aria-label="Search leads by name, phone, email, company or ID"
            placeholder="Search name, phone, email, company…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            maxLength={100}
            className="h-9 w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface pr-3 pl-9 text-sm text-panel-text"
          />
        </div>
        <Button
          tone="shell"
          variant="secondary"
          size="sm"
          className="h-9"
          aria-expanded={showFilters}
          onClick={() => setShowFilters((v) => !v)}
          leadingIcon={<Filter size={14} aria-hidden="true" />}
        >
          Filters{activeFilters ? ` (${activeFilters})` : ""}
        </Button>
        <div className="relative">
          <Button
            tone="shell"
            variant="secondary"
            size="sm"
            className="h-9"
            aria-expanded={colMenu}
            onClick={() => setColMenu((v) => !v)}
            leadingIcon={<Columns3 size={14} aria-hidden="true" />}
          >
            Columns
          </Button>
          {colMenu ? (
            <div className="absolute right-0 z-[var(--z-drawer)] mt-1 w-48 rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-2 shadow-[var(--shadow-overlay)]">
              {(Object.keys(OPTIONAL_COLUMNS) as OptionalColumn[]).map((c) => (
                <div key={c} className="py-1">
                  <Checkbox
                    label={OPTIONAL_COLUMNS[c]}
                    checked={show(c)}
                    onChange={() => toggleColumn(c)}
                  />
                </div>
              ))}
            </div>
          ) : null}
        </div>
        <div className="ml-auto flex gap-2">
          {canTenant("crm.leads.export") ? (
            <Button
              tone="shell"
              variant="secondary"
              size="sm"
              className="h-9"
              loading={busy && !bulk}
              onClick={() => void exportCsv()}
              leadingIcon={<Download size={14} aria-hidden="true" />}
            >
              Export{selected.size && !allMatching ? " selected" : ""}
            </Button>
          ) : null}
          {canTenant("crm.leads.create") ? (
            <Link
              href="/crm/leads/new"
              className="inline-flex h-9 items-center gap-1.5 rounded-[var(--radius-sm)] kvl-key kvl-key-gold px-3 text-[13px] font-medium "
            >
              <Plus size={15} aria-hidden="true" /> New lead
            </Link>
          ) : null}
        </div>
      </div>

      {showFilters ? (
        <div
          className="grid gap-3 kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 sm:grid-cols-2 lg:grid-cols-4"
          role="group"
          aria-label="Lead filters"
        >
          <Select
            label="Status"
            value={query.get("status") ?? ""}
            onChange={(e) =>
              setQuery((q) => {
                q.delete("status");
                if (e.target.value) q.set("status", e.target.value);
              })
            }
            options={[
              { value: "", label: "Any status" },
              ...LEAD_STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s] ?? s })),
            ]}
          />
          <Select
            label="Assigned to"
            value={query.get("assigned") ?? ""}
            onChange={(e) =>
              setQuery((q) =>
                e.target.value ? q.set("assigned", e.target.value) : q.delete("assigned"),
              )
            }
            options={[
              { value: "", label: "Anyone" },
              { value: "me", label: "Me" },
              { value: "unassigned", label: "Unassigned" },
              ...(assignees.data ?? []).map((a) => ({ value: a.user_id, label: a.name })),
            ]}
          />
          <Select
            label="Source"
            value={query.get("source") ?? ""}
            onChange={(e) =>
              setQuery((q) => {
                q.delete("source");
                if (e.target.value) q.set("source", e.target.value);
              })
            }
            options={[
              { value: "", label: "Any source" },
              ...LEAD_SOURCES.map((s) => ({ value: s, label: SOURCE_LABEL[s] ?? s })),
            ]}
          />
          <Select
            label="Tag"
            value={query.get("tag") ?? ""}
            onChange={(e) =>
              setQuery((q) => {
                q.delete("tag");
                if (e.target.value) q.set("tag", e.target.value);
              })
            }
            options={[
              { value: "", label: "Any tag" },
              ...(tags.data ?? []).map((t) => ({ value: t.id, label: t.name })),
            ]}
          />
          <Select
            label="Contact eligibility"
            value={query.get("eligibility") ?? ""}
            onChange={(e) =>
              setQuery((q) => {
                q.delete("eligibility");
                if (e.target.value) q.set("eligibility", e.target.value);
              })
            }
            options={[
              { value: "", label: "Any" },
              { value: "eligible", label: "Eligible (consent recorded)" },
              { value: "unknown", label: "Consent unknown" },
              { value: "restricted", label: "Do not contact" },
            ]}
          />
          <Select
            label="Follow-up"
            value={query.get("next_action") ?? ""}
            onChange={(e) =>
              setQuery((q) =>
                e.target.value ? q.set("next_action", e.target.value) : q.delete("next_action"),
              )
            }
            options={[
              { value: "", label: "Any" },
              { value: "overdue", label: "Overdue" },
              { value: "today", label: "Due today" },
              { value: "upcoming", label: "Upcoming" },
              { value: "none", label: "None set" },
            ]}
          />
          <Select
            label="Archived"
            value={query.get("archived") ?? "active"}
            onChange={(e) => setQuery((q) => q.set("archived", e.target.value))}
            options={[
              { value: "active", label: "Active leads" },
              { value: "archived", label: "Archived only" },
              { value: "all", label: "All" },
            ]}
          />
          <div className="flex items-end">
            <Button
              variant="ghost"
              size="sm"
              disabledReason={activeFilters ? undefined : "No filters applied"}
              onClick={() => setQuery((q) => FILTER_KEYS.forEach((k) => k !== "q" && q.delete(k)))}
              leadingIcon={<X size={14} aria-hidden="true" />}
            >
              Clear filters
            </Button>
          </div>
        </div>
      ) : null}

      {selectionCount > 0 ? (
        <div
          role="region"
          aria-label="Bulk actions"
          className="flex flex-wrap items-center gap-2 rounded-[var(--radius-md)] border border-primary/40 bg-primary/10 px-3 py-2 text-sm text-shell-text"
        >
          <span className="font-medium">{selectionCount} selected</span>
          {allOnPage && !allMatching && total > items.length ? (
            <button
              type="button"
              className="text-secondary underline"
              onClick={() => setAllMatching(true)}
            >
              Select all {total} matching leads
            </button>
          ) : null}
          <span className="mx-1 h-4 w-px bg-shell-border" aria-hidden="true" />
          {canTenant("crm.leads.assign") ? (
            <Button
              size="sm"
              tone="shell"
              variant="secondary"
              onClick={() => {
                setBulkValue("");
                setBulk("assign");
              }}
            >
              Assign
            </Button>
          ) : null}
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            onClick={() => {
              setBulkValue("contacted");
              setBulk("status");
            }}
          >
            Change status
          </Button>
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            onClick={() => {
              setBulkValue(tags.data?.[0]?.id ?? "");
              setBulk("add_tags");
            }}
            disabledReason={tags.data?.length ? undefined : "Create a tag first"}
          >
            Add tag
          </Button>
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            onClick={() => {
              setBulkValue("");
              setBulk("set_dnc");
            }}
          >
            Do not contact
          </Button>
          {canTenant("crm.leads.archive") ? (
            <Button size="sm" tone="shell" variant="secondary" onClick={() => setBulk("archive")}>
              Archive
            </Button>
          ) : null}
          <button
            type="button"
            className="ml-auto text-xs text-shell-muted underline"
            onClick={() => {
              setSelected(new Set());
              setAllMatching(false);
            }}
          >
            Clear selection
          </button>
        </div>
      ) : null}

      <div className="overflow-x-auto kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface text-panel-text shadow-[var(--shadow-panel)]">
        {list.error && !list.data ? (
          <ErrorState title="Couldn’t load leads" description={list.error} onRetry={list.reload} />
        ) : (
          <table className="w-full min-w-[720px] border-collapse text-sm" aria-busy={list.loading}>
            <caption className="sr-only">Leads, {total} total</caption>
            <thead>
              <tr className="border-b border-panel-border text-left text-panel-muted">
                <th scope="col" className="w-10 px-3 py-2">
                  <input
                    type="checkbox"
                    aria-label="Select all leads on this page"
                    checked={allOnPage}
                    disabled={!items.length}
                    onChange={() => {
                      setAllMatching(false);
                      setSelected(allOnPage ? new Set() : new Set(items.map((l) => l.id)));
                    }}
                    className="size-4 accent-primary"
                  />
                </th>
                <SortHeader
                  k="name"
                  label="Lead"
                  sort={sort}
                  direction={direction}
                  onSort={sortBy}
                />
                {show("phone") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Phone
                  </th>
                ) : null}
                {show("email") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Email
                  </th>
                ) : null}
                <SortHeader
                  k="status"
                  label="Status"
                  sort={sort}
                  direction={direction}
                  onSort={sortBy}
                />
                <SortHeader
                  k="assignee"
                  label="Assigned"
                  sort={sort}
                  direction={direction}
                  onSort={sortBy}
                />
                {show("source") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Source
                  </th>
                ) : null}
                {show("tags") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Tags
                  </th>
                ) : null}
                {show("eligibility") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Contact
                  </th>
                ) : null}
                {show("language") ? (
                  <th scope="col" className="px-2 py-2 text-[11.5px] font-medium">
                    Lang.
                  </th>
                ) : null}
                {show("last_activity") ? (
                  <SortHeader
                    k="last_activity"
                    label="Last activity"
                    sort={sort}
                    direction={direction}
                    onSort={sortBy}
                  />
                ) : null}
                {show("created") ? (
                  <SortHeader
                    k="created_at"
                    label="Created"
                    sort={sort}
                    direction={direction}
                    onSort={sortBy}
                  />
                ) : null}
              </tr>
            </thead>
            <tbody>
              {!list.data ? (
                Array.from({ length: 6 }, (_, i) => (
                  <tr key={i}>
                    <td colSpan={12} className="px-3 py-2">
                      <Skeleton className="h-6" />
                    </td>
                  </tr>
                ))
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={12}>
                    {/* Stays in view while the wide table scrolls sideways on phones. */}
                    <div className="sticky left-0 max-w-[calc(100vw-3rem)]">
                      <EmptyState
                        title={
                          query.toString().replace(/(^|&)(sort|direction|page)=[^&]*/g, "")
                            ? "No leads match these filters"
                            : "No leads yet"
                        }
                        description={
                          canTenant("crm.leads.create")
                            ? "Create a lead or import a CSV/XLSX file to get started."
                            : undefined
                        }
                        action={
                          canTenant("crm.leads.import") ? (
                            <Link
                              href="/crm/import"
                              className="text-sm font-medium text-primary underline"
                            >
                              Import leads
                            </Link>
                          ) : undefined
                        }
                      />
                    </div>
                  </td>
                </tr>
              ) : (
                items.map((l) => (
                  <LeadRow
                    key={l.id}
                    lead={l}
                    show={show}
                    selected={allMatching || selected.has(l.id)}
                    onToggle={() => {
                      setAllMatching(false);
                      setSelected((s) => {
                        const n = new Set(s);
                        if (n.has(l.id)) n.delete(l.id);
                        else n.add(l.id);
                        return n;
                      });
                    }}
                  />
                ))
              )}
            </tbody>
          </table>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-shell-muted">
        <span aria-live="polite">
          {total
            ? `${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total}`
            : "0 leads"}
        </span>
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-1.5">
            Rows
            <select
              aria-label="Rows per page"
              value={pageSize}
              onChange={(e) => setQuery((q) => q.set("page_size", e.target.value))}
              className="h-8 rounded-[var(--radius-sm)] border border-shell-border bg-shell-surface px-2 text-shell-text"
            >
              {[25, 50, 100].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            disabledReason={page <= 1 ? "First page" : undefined}
            onClick={() => setQuery((q) => q.set("page", String(page - 1)), { keepPage: true })}
          >
            Previous
          </Button>
          <Button
            size="sm"
            tone="shell"
            variant="secondary"
            disabledReason={page * pageSize >= total ? "Last page" : undefined}
            onClick={() => setQuery((q) => q.set("page", String(page + 1)), { keepPage: true })}
          >
            Next
          </Button>
        </div>
      </div>

      <Dialog
        open={bulk !== null}
        onClose={() => setBulk(null)}
        title={
          {
            assign: "Assign leads",
            status: "Change status",
            add_tags: "Add tag",
            archive: "Archive leads",
            set_dnc: "Mark do-not-contact",
          }[bulk ?? "assign"]
        }
        description={`Applies to ${selectionCount} lead(s).${bulk === "archive" ? " Archived leads leave active lists and can be restored." : ""}${bulk === "set_dnc" ? " Only an owner or admin can clear this later." : ""}`}
        footer={
          <>
            <Button variant="secondary" onClick={() => setBulk(null)}>
              Cancel
            </Button>
            <Button
              variant={bulk === "archive" || bulk === "set_dnc" ? "danger" : "primary"}
              loading={busy}
              onClick={() => void runBulk()}
            >
              Apply
            </Button>
          </>
        }
      >
        {bulk === "assign" ? (
          <Select
            label="Assign to"
            value={bulkValue}
            onChange={(e) => setBulkValue(e.target.value)}
            options={[
              { value: "", label: "Unassigned" },
              ...(assignees.data ?? []).map((a) => ({
                value: a.user_id,
                label: `${a.name} (${a.role})`,
              })),
            ]}
          />
        ) : bulk === "status" ? (
          <Select
            label="New status"
            value={bulkValue}
            onChange={(e) => setBulkValue(e.target.value)}
            options={LEAD_STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s] ?? s }))}
          />
        ) : bulk === "add_tags" ? (
          <Select
            label="Tag"
            value={bulkValue}
            onChange={(e) => setBulkValue(e.target.value)}
            options={(tags.data ?? []).map((t) => ({ value: t.id, label: t.name }))}
          />
        ) : bulk === "set_dnc" ? (
          <label className="flex flex-col gap-1 text-[13px] font-medium">
            Reason
            <input
              value={bulkValue}
              onChange={(e) => setBulkValue(e.target.value)}
              maxLength={200}
              className="h-9 rounded-[var(--radius-sm)] border border-panel-border px-3 text-sm font-normal"
              placeholder="e.g. Opted out via email"
            />
          </label>
        ) : null}
      </Dialog>
    </section>
  );
}

function SortHeader({
  k,
  label,
  sort,
  direction,
  onSort,
  className,
}: {
  k: string;
  label: string;
  sort: string;
  direction: string;
  onSort: (k: string) => void;
  className?: string;
}) {
  return (
    <th
      scope="col"
      aria-sort={sort === k ? (direction === "asc" ? "ascending" : "descending") : "none"}
      className={cn("px-2 py-2", className)}
    >
      <button
        type="button"
        onClick={() => onSort(k)}
        className="inline-flex items-center gap-1 text-[11.5px] font-medium hover:text-panel-text"
      >
        {label}
        {sort === k ? (
          direction === "asc" ? (
            <ArrowUp size={12} aria-hidden="true" />
          ) : (
            <ArrowDown size={12} aria-hidden="true" />
          )
        ) : null}
      </button>
    </th>
  );
}

function LeadRow({
  lead: l,
  show,
  selected,
  onToggle,
}: {
  lead: Lead;
  show: (c: OptionalColumn) => boolean;
  selected: boolean;
  onToggle: () => void;
}) {
  return (
    <tr
      className={cn(
        "border-b border-panel-border/70 last:border-0 hover:bg-panel-sunken/60",
        selected && "bg-primary/5",
      )}
    >
      <td className="px-3 py-2">
        <input
          type="checkbox"
          aria-label={`Select ${l.name}`}
          checked={selected}
          onChange={onToggle}
          className="size-4 accent-primary"
        />
      </td>
      <td className="max-w-[16rem] px-2 py-2">
        <Link
          href={`/crm/leads/${l.id}`}
          className="block truncate font-medium text-primary-ink hover:underline"
        >
          {l.name}
        </Link>
        <span className="block truncate text-xs text-panel-muted">
          {[l.company_name, l.job_title].filter(Boolean).join(" · ") || "—"}
          {l.archived_at ? <Badge className="ml-1.5">Archived</Badge> : null}
        </span>
      </td>
      {show("phone") ? (
        <td className="px-2 py-2 font-mono text-[12.5px] whitespace-nowrap tabular">
          {l.phone ?? "—"}
        </td>
      ) : null}
      {show("email") ? (
        <td className="max-w-[14rem] truncate px-2 py-2">{l.email ?? "—"}</td>
      ) : null}
      <td className="px-2 py-2">
        <StatusChip status={l.status} />
      </td>
      <td className="max-w-[9rem] truncate px-2 py-2">
        {l.assigned_user_name ?? <span className="text-panel-muted">Unassigned</span>}
      </td>
      {show("source") ? <td className="px-2 py-2">{SOURCE_LABEL[l.source] ?? l.source}</td> : null}
      {show("tags") ? (
        <td className="px-2 py-2">
          <div className="flex max-w-[12rem] flex-wrap gap-1">
            {l.tags.slice(0, 3).map((t) => (
              <TagChip key={t.id} tag={t} />
            ))}
            {l.tags.length > 3 ? (
              <span className="text-xs text-panel-muted">+{l.tags.length - 3}</span>
            ) : null}
          </div>
        </td>
      ) : null}
      {show("eligibility") ? (
        <td className="px-2 py-2">
          <EligibilityChip value={l.contact_eligibility} />
        </td>
      ) : null}
      {show("language") ? <td className="px-2 py-2">{l.preferred_language ?? "—"}</td> : null}
      {show("last_activity") ? (
        <td className="px-2 py-2 whitespace-nowrap text-panel-muted">
          {l.last_activity_at ? relativeTime(l.last_activity_at) : "—"}
        </td>
      ) : null}
      {show("created") ? (
        <td className="px-2 py-2 whitespace-nowrap text-panel-muted">
          {relativeTime(l.created_at)}
        </td>
      ) : null}
    </tr>
  );
}
