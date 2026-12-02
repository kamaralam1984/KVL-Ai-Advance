"use client";

import { ListPlus, Tags, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";

import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  useToast,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { ApiError } from "@/lib/api/client";
import { type CustomField, TAG_COLORS, type TagWithUsage } from "@/lib/api/contracts";

import { TagChip } from "./chips";
import { useCrm } from "./use-crm";

const TYPE_LABEL: Record<string, string> = {
  text: "Text",
  number: "Number",
  date: "Date",
  boolean: "Yes / No",
  select: "Single choice",
  multi_select: "Multiple choice",
};

export function CrmSettings() {
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <TagsSettings />
      <FieldsSettings />
    </div>
  );
}

function TagsSettings() {
  const { canTenant, handleAuthError } = useAuth();
  const { crm, tags } = useCrm();
  const { notify } = useToast();
  const manage = canTenant("crm.settings.manage");
  const [name, setName] = useState("");
  const [color, setColor] = useState("blue");
  const [error, setError] = useState<string | null>(null);
  const [del, setDel] = useState<TagWithUsage | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!crm || !name.trim()) return;
    setError(null);
    try {
      await crm.createTag(name.trim(), color);
      setName("");
      tags.reload();
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }

  async function remove() {
    if (!crm || !del) return;
    try {
      const r = await crm.deleteTag(del.id);
      notify({
        tone: "success",
        title: `Tag deleted`,
        description: `Removed from ${r.leads_affected} lead(s).`,
      });
      setDel(null);
      tags.reload();
    } catch (err) {
      if (!handleAuthError(err))
        notify({ tone: "error", title: "Couldn’t delete tag", description: describeError(err) });
    }
  }

  return (
    <Panel title="Tags" icon={<Tags size={16} />}>
      {manage ? (
        <form
          onSubmit={add}
          className="mb-4 grid gap-2 sm:grid-cols-[minmax(0,1fr)_9rem_auto] sm:items-end"
        >
          <Input
            label="New tag"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={50}
          />
          <Select
            label="Colour"
            value={color}
            onChange={(e) => setColor(e.target.value)}
            options={TAG_COLORS.map((c) => ({ value: c, label: c[0]!.toUpperCase() + c.slice(1) }))}
          />
          <Button type="submit" disabledReason={name.trim() ? undefined : "Enter a name"}>
            Add
          </Button>
          {error ? (
            <FormAlert tone="error" className="sm:col-span-3">
              {error}
            </FormAlert>
          ) : null}
        </form>
      ) : (
        <p className="mb-3 text-xs text-panel-muted">Only owners and admins can manage tags.</p>
      )}
      {tags.error ? (
        <ErrorState title="Couldn’t load tags" description={tags.error} onRetry={tags.reload} />
      ) : !tags.data ? (
        <Skeleton className="h-16" />
      ) : tags.data.length === 0 ? (
        <EmptyState compact title="No tags yet" />
      ) : (
        <ul className="flex flex-col divide-y divide-panel-border">
          {tags.data.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-2 py-2">
              <span className="flex items-center gap-2">
                <TagChip tag={t} />
                <span className="text-xs text-panel-muted">{t.lead_count} lead(s)</span>
              </span>
              {manage ? (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Delete tag ${t.name}`}
                  onClick={() => setDel(t)}
                  leadingIcon={<Trash2 size={14} aria-hidden="true" />}
                >
                  Delete
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={del !== null}
        onClose={() => setDel(null)}
        title={`Delete tag “${del?.name ?? ""}”?`}
        description={`It will be removed from ${del?.lead_count ?? 0} lead(s). The leads themselves are not changed.`}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDel(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void remove()}>
              Delete tag
            </Button>
          </>
        }
      />
    </Panel>
  );
}

function FieldsSettings() {
  const { canTenant, handleAuthError } = useAuth();
  const { crm, fields } = useCrm();
  const { notify } = useToast();
  const manage = canTenant("crm.settings.manage");
  const [form, setForm] = useState({
    label: "",
    field_key: "",
    field_type: "text",
    options: "",
    required: false,
  });
  const [error, setError] = useState<string | null>(null);
  const [del, setDel] = useState<{ field: CustomField; values?: number } | null>(null);

  const keyFromLabel = (label: string) =>
    label
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .replace(/^(\d)/, "f_$1")
      .slice(0, 48);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!crm) return;
    setError(null);
    try {
      await crm.createField({
        label: form.label.trim(),
        field_key: form.field_key || keyFromLabel(form.label),
        field_type: form.field_type,
        options: form.options
          .split(",")
          .map((o) => o.trim())
          .filter(Boolean),
        required: form.required,
      });
      setForm({ label: "", field_key: "", field_type: "text", options: "", required: false });
      fields.reload();
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }

  async function remove(confirm: boolean) {
    if (!crm || !del) return;
    try {
      const r = await crm.deleteField(del.field.id, confirm);
      notify({
        tone: "success",
        title: "Field deleted",
        description: r.values_deleted ? `${r.values_deleted} value(s) removed.` : undefined,
      });
      setDel(null);
      fields.reload();
    } catch (err) {
      if (err instanceof ApiError && err.code === "confirmation_required") {
        setDel({
          field: del.field,
          values: (err.details as { values?: number } | undefined)?.values ?? 0,
        });
      } else if (!handleAuthError(err)) {
        notify({ tone: "error", title: "Couldn’t delete field", description: describeError(err) });
      }
    }
  }

  return (
    <Panel title="Custom fields" icon={<ListPlus size={16} />}>
      {manage ? (
        <form onSubmit={add} className="mb-4 grid gap-2 sm:grid-cols-2">
          <Input
            label="Label"
            value={form.label}
            onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
            maxLength={80}
          />
          <Select
            label="Type"
            value={form.field_type}
            onChange={(e) => setForm((f) => ({ ...f, field_type: e.target.value }))}
            options={Object.entries(TYPE_LABEL).map(([value, label]) => ({ value, label }))}
          />
          {form.field_type === "select" || form.field_type === "multi_select" ? (
            <Input
              label="Options (comma separated)"
              value={form.options}
              onChange={(e) => setForm((f) => ({ ...f, options: e.target.value }))}
              className="sm:col-span-2"
            />
          ) : null}
          <Input
            label="Key"
            value={form.field_key || keyFromLabel(form.label)}
            onChange={(e) => setForm((f) => ({ ...f, field_key: e.target.value }))}
            maxLength={48}
            hint="Used for imports and filters; cannot change later."
          />
          <div className="flex items-end gap-4">
            <Checkbox
              label="Required"
              checked={form.required}
              onChange={(e) => setForm((f) => ({ ...f, required: e.target.checked }))}
            />
            <Button type="submit" disabledReason={form.label.trim() ? undefined : "Enter a label"}>
              Add field
            </Button>
          </div>
          {error ? (
            <FormAlert tone="error" className="sm:col-span-2">
              {error}
            </FormAlert>
          ) : null}
        </form>
      ) : (
        <p className="mb-3 text-xs text-panel-muted">
          Only owners and admins can manage custom fields.
        </p>
      )}
      {fields.error ? (
        <ErrorState
          title="Couldn’t load fields"
          description={fields.error}
          onRetry={fields.reload}
        />
      ) : !fields.data ? (
        <Skeleton className="h-16" />
      ) : fields.data.length === 0 ? (
        <EmptyState
          compact
          title="No custom fields"
          description="Add fields such as Budget, Plan or City. Type and key can’t change once created, so existing data is never silently lost."
        />
      ) : (
        <ul className="flex flex-col divide-y divide-panel-border">
          {fields.data.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-2 py-2">
              <span className="min-w-0">
                <span className="font-medium">{f.label}</span>{" "}
                {f.required ? <Badge>Required</Badge> : null}
                <span className="block truncate text-xs text-panel-muted">
                  <code>{f.field_key}</code> · {TYPE_LABEL[f.field_type]}
                  {f.options.length ? ` · ${f.options.join(", ")}` : ""}
                </span>
              </span>
              {manage ? (
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Delete field ${f.label}`}
                  onClick={() => setDel({ field: f })}
                  leadingIcon={<Trash2 size={14} aria-hidden="true" />}
                >
                  Delete
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={del !== null}
        onClose={() => setDel(null)}
        title={`Delete field “${del?.field.label ?? ""}”?`}
        description={
          del?.values
            ? `${del.values} lead(s) have a value for this field. Deleting removes those values permanently.`
            : "Leads without a value are unaffected."
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => setDel(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void remove(Boolean(del?.values))}>
              {del?.values ? `Delete field and ${del.values} value(s)` : "Delete field"}
            </Button>
          </>
        }
      />
    </Panel>
  );
}
