"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button, Checkbox, Input, Panel, Select } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { ApiError } from "@/lib/api/client";
import {
  type CustomField,
  duplicateCandidatesSchema,
  LEAD_SOURCES,
  LEAD_STATUSES,
  type Lead,
} from "@/lib/api/contracts";

import { TagChip } from "./chips";
import { SOURCE_LABEL, STATUS_LABEL } from "./labels";
import { useCrm } from "./use-crm";

type Candidate = { id: string; name: string; matched_on: string[]; archived: boolean };
const TEXT = [
  "first_name",
  "last_name",
  "phone",
  "email",
  "company_name",
  "job_title",
  "website",
  "source_detail",
  "preferred_language",
  "next_action_note",
] as const;

function initial(lead?: Lead) {
  const v: Record<string, string> = {};
  for (const k of TEXT) v[k] = (lead?.[k as keyof Lead] as string | null) ?? "";
  if (lead?.contact_masked) {
    v.phone = "";
    v.email = "";
  }
  v.status = lead?.status ?? "new";
  v.source = lead?.source ?? "manual";
  v.priority = lead?.priority ?? "";
  v.assigned_user_id = lead?.assigned_user_id ?? "";
  v.next_action_at = lead?.next_action_at ? lead.next_action_at.slice(0, 16) : "";
  return v;
}

export function LeadForm({
  lead,
  onSaved,
  onCancel,
}: {
  lead?: Lead;
  onSaved: (lead: Lead) => void;
  onCancel?: () => void;
}) {
  const { canTenant, handleAuthError, me } = useAuth();
  const { crm, assignees, tags, fields } = useCrm();
  const [values, setValues] = useState(() => initial(lead));
  const [custom, setCustom] = useState<Record<string, unknown>>(() => ({
    ...(lead?.custom_fields ?? {}),
  }));
  const [tagIds, setTagIds] = useState<string[]>([]);
  const [dnc, setDnc] = useState(false);
  const [error, setError] = useState<{ message: string; field?: string } | null>(null);
  const [dups, setDups] = useState<Candidate[] | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: string) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));
  const canAssign = canTenant("crm.leads.assign");

  function payload() {
    const body: Record<string, unknown> = {};
    for (const k of TEXT) {
      if (lead?.contact_masked && (k === "phone" || k === "email")) continue; // never overwrite with masked values
      if (lead && k === "phone" && !values.phone && lead.phone === null) continue;
      body[k] = values[k]?.trim() ? values[k]?.trim() : null;
    }
    body.status = values.status;
    body.source = values.source;
    body.priority = values.priority || null;
    body.next_action_at = values.next_action_at
      ? new Date(values.next_action_at).toISOString()
      : null;
    if (canAssign) body.assigned_user_id = values.assigned_user_id || null;
    if (Object.keys(custom).length) body.custom_fields = custom;
    if (!lead) {
      if (tagIds.length) body.tag_ids = tagIds;
      if (dnc) {
        body.do_not_contact = true;
        body.dnc_reason = "Marked at creation";
      }
    }
    return body;
  }

  async function save(allowDuplicate: boolean) {
    if (!crm) return;
    setSaving(true);
    setError(null);
    try {
      const saved = lead
        ? await crm.update(lead.id, payload(), allowDuplicate)
        : await crm.create(payload(), allowDuplicate);
      setDups(null);
      onSaved(saved);
    } catch (err) {
      if (handleAuthError(err)) return;
      if (err instanceof ApiError && err.code === "duplicate_lead") {
        setDups(duplicateCandidatesSchema.safeParse(err.details).data?.candidates ?? []);
      } else {
        const field =
          err instanceof ApiError
            ? ((err.details as { field?: string } | undefined)?.field ?? undefined)
            : undefined;
        setError({ message: describeError(err), field });
      }
    } finally {
      setSaving(false);
    }
  }

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void save(false);
  }

  const fe = (k: string) => (error?.field === k ? error.message : undefined);
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4" aria-busy={saving}>
      {error && !TEXT.includes(error.field as (typeof TEXT)[number]) ? (
        <FormAlert tone="error">{error.message}</FormAlert>
      ) : null}
      {dups ? (
        <FormAlert tone="info">
          <p className="font-medium">Possible duplicate</p>
          <ul className="mt-1 list-disc pl-4">
            {dups.map((d) => (
              <li key={d.id}>
                <Link href={`/crm/leads/${d.id}`} className="underline" target="_blank">
                  {d.name}
                </Link>{" "}
                — same {d.matched_on.join(" and ")}
                {d.archived ? " (archived)" : ""}
              </li>
            ))}
          </ul>
          <div className="mt-2 flex gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              loading={saving}
              onClick={() => void save(true)}
            >
              Save anyway
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setDups(null)}>
              Review
            </Button>
          </div>
        </FormAlert>
      ) : null}

      <Panel title="Person">
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label="First name"
            value={values.first_name}
            onChange={set("first_name")}
            maxLength={100}
            error={fe("first_name")}
            autoComplete="off"
          />
          <Input
            label="Last name"
            value={values.last_name}
            onChange={set("last_name")}
            maxLength={100}
            error={fe("last_name")}
            autoComplete="off"
          />
          <Input
            label="Phone"
            type="tel"
            value={values.phone}
            onChange={set("phone")}
            maxLength={40}
            error={fe("phone")}
            hint={
              lead?.contact_masked
                ? "Hidden for your role — leave blank to keep."
                : "Include the country code if not from your workspace's country."
            }
            disabled={lead?.contact_masked}
          />
          <Input
            label="Email"
            type="email"
            value={values.email}
            onChange={set("email")}
            maxLength={320}
            error={fe("email")}
            disabled={lead?.contact_masked}
            hint={lead?.contact_masked ? "Hidden for your role." : undefined}
          />
          <Input
            label="Preferred language"
            value={values.preferred_language}
            onChange={set("preferred_language")}
            maxLength={16}
            error={fe("preferred_language")}
            hint="e.g. en, hi, en-IN"
          />
        </div>
      </Panel>
      <Panel title="Business">
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label="Company"
            value={values.company_name}
            onChange={set("company_name")}
            maxLength={200}
            error={fe("company_name")}
          />
          <Input
            label="Job title"
            value={values.job_title}
            onChange={set("job_title")}
            maxLength={150}
            error={fe("job_title")}
          />
          <Input
            label="Website"
            value={values.website}
            onChange={set("website")}
            maxLength={300}
            error={fe("website")}
          />
        </div>
      </Panel>
      <Panel title="Pipeline">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Select
            label="Status"
            value={values.status}
            onChange={set("status")}
            options={LEAD_STATUSES.map((s) => ({ value: s, label: STATUS_LABEL[s] ?? s }))}
          />
          <Select
            label="Priority"
            value={values.priority}
            onChange={set("priority")}
            options={[
              { value: "", label: "None" },
              { value: "low", label: "Low" },
              { value: "normal", label: "Normal" },
              { value: "high", label: "High" },
            ]}
          />
          <Select
            label="Assigned to"
            value={values.assigned_user_id}
            onChange={set("assigned_user_id")}
            disabled={!canAssign}
            hint={
              canAssign
                ? undefined
                : lead
                  ? "Your role cannot reassign leads."
                  : `New leads you create are assigned to you (${me.user.full_name}).`
            }
            options={[
              { value: "", label: "Unassigned" },
              ...(assignees.data ?? []).map((a) => ({ value: a.user_id, label: a.name })),
            ]}
          />
          <Select
            label="Source"
            value={values.source}
            onChange={set("source")}
            options={LEAD_SOURCES.map((s) => ({ value: s, label: SOURCE_LABEL[s] ?? s }))}
          />
          <Input
            label="Source detail"
            value={values.source_detail}
            onChange={set("source_detail")}
            maxLength={200}
            hint="Campaign, page or referrer"
          />
        </div>
      </Panel>
      <Panel title="Next action">
        <div className="grid gap-3 sm:grid-cols-2">
          <Input
            label="Follow up on"
            type="datetime-local"
            value={values.next_action_at}
            onChange={set("next_action_at")}
          />
          <Input
            label="What to do"
            value={values.next_action_note}
            onChange={set("next_action_note")}
            maxLength={200}
            hint="Planning only, not a reminder. Use an Automation workflow to send reminders."
          />
        </div>
      </Panel>
      {(fields.data?.length ?? 0) > 0 ? (
        <Panel title="Custom fields">
          <div className="grid gap-3 sm:grid-cols-2">
            {fields.data!.map((f) => (
              <CustomFieldInput
                key={f.id}
                field={f}
                value={custom[f.field_key]}
                error={fe(f.field_key)}
                onChange={(v) => setCustom((c) => ({ ...c, [f.field_key]: v }))}
              />
            ))}
          </div>
        </Panel>
      ) : null}
      {!lead ? (
        <Panel title="Tags & contact">
          <div className="flex flex-col gap-3">
            {(tags.data?.length ?? 0) > 0 ? (
              <fieldset className="flex flex-wrap gap-3">
                <legend className="mb-1 text-[13px] font-medium">Tags</legend>
                {tags.data!.map((t) => (
                  <label key={t.id} className="inline-flex items-center gap-1.5 text-sm">
                    <input
                      type="checkbox"
                      className="size-4 accent-primary"
                      checked={tagIds.includes(t.id)}
                      onChange={() =>
                        setTagIds((ids) =>
                          ids.includes(t.id) ? ids.filter((i) => i !== t.id) : [...ids, t.id],
                        )
                      }
                    />
                    <TagChip tag={t} />
                  </label>
                ))}
              </fieldset>
            ) : null}
            <Checkbox
              label="This person asked not to be contacted (do not contact)"
              checked={dnc}
              onChange={(e) => setDnc(e.target.checked)}
            />
            <p className="text-xs text-panel-muted">
              Creating a lead never records consent. Consent evidence is added on the lead page by
              an owner or admin.
            </p>
          </div>
        </Panel>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" loading={saving}>
          {lead ? "Save changes" : "Create lead"}
        </Button>
        {onCancel ? (
          <Button type="button" variant="ghost" tone="shell" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
      </div>
    </form>
  );
}

function CustomFieldInput({
  field: f,
  value,
  onChange,
  error,
}: {
  field: CustomField;
  value: unknown;
  onChange: (v: unknown) => void;
  error?: string;
}) {
  const label = `${f.label}${f.required ? " *" : ""}`;
  if (f.field_type === "select") {
    return (
      <Select
        label={label}
        value={(value as string) ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        error={error}
        options={[{ value: "", label: "—" }, ...f.options.map((o) => ({ value: o, label: o }))]}
      />
    );
  }
  if (f.field_type === "multi_select") {
    const current = Array.isArray(value) ? (value as string[]) : [];
    return (
      <fieldset>
        <legend className="mb-1 text-[13px] font-medium">{label}</legend>
        <div className="flex flex-wrap gap-3">
          {f.options.map((o) => (
            <Checkbox
              key={o}
              label={o}
              checked={current.includes(o)}
              onChange={() =>
                onChange(current.includes(o) ? current.filter((x) => x !== o) : [...current, o])
              }
            />
          ))}
        </div>
        {error ? <p className="text-xs text-danger-ink">{error}</p> : null}
      </fieldset>
    );
  }
  if (f.field_type === "boolean") {
    return (
      <Select
        label={label}
        value={value === true ? "true" : value === false ? "false" : ""}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value === "true")}
        error={error}
        options={[
          { value: "", label: "—" },
          { value: "true", label: "Yes" },
          { value: "false", label: "No" },
        ]}
      />
    );
  }
  return (
    <Input
      label={label}
      type={f.field_type === "number" ? "number" : f.field_type === "date" ? "date" : "text"}
      value={value === null || value === undefined ? "" : String(value)}
      onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
      error={error}
    />
  );
}
