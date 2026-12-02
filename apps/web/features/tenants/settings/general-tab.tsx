"use client";

import { Building2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, useMemo, useState } from "react";

import { Button, ErrorState, Input, Panel, Select, Skeleton, useToast } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import type { TenantDetail } from "@/lib/api/contracts";
import { formatDateTime } from "@/lib/utilities/format";

import { BUSINESS_TYPE_OPTIONS, LOCALE_OPTIONS, timezoneOptions } from "../options";
import { useTenantData } from "./use-tenant-data";

const loadTenant = (id: string) => api.tenant(id);

export function GeneralTab() {
  const { data, error, reload } = useTenantData(loadTenant);
  if (error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load settings" description={error} onRetry={reload} />
      </Panel>
    );
  if (!data)
    return (
      <Panel>
        <Skeleton className="h-48" />
      </Panel>
    );
  return <GeneralForm key={data.id + data.slug + data.name} detail={data} onSaved={reload} />;
}

function GeneralForm({ detail, onSaved }: { detail: TenantDetail; onSaved: () => Promise<void> }) {
  const { canTenant, refresh, handleAuthError } = useAuth();
  const router = useRouter();
  const { notify } = useToast();
  const editable = canTenant("tenant.settings.manage");
  const readOnly = editable ? undefined : "Your role can view but not change workspace settings";
  const [values, setValues] = useState({
    name: detail.name,
    slug: detail.slug,
    timezone: detail.settings?.timezone ?? "Asia/Kolkata",
    locale: detail.settings?.locale ?? "en-IN",
    business_type: detail.settings?.business_type ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const tz = useMemo(() => timezoneOptions(values.timezone), [values.timezone]);
  const set = (k: keyof typeof values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!editable || saving) return;
    setFormError(null);
    if (!values.name.trim()) {
      setFormError("Enter a workspace name.");
      return;
    }
    setSaving(true);
    try {
      await api.updateTenant(detail.id, { ...values, business_type: values.business_type || null });
      notify({ tone: "success", title: "Workspace settings saved" });
      await Promise.all([onSaved(), refresh()]);
      router.refresh();
    } catch (err) {
      if (!handleAuthError(err)) setFormError(describeError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel title="Workspace profile" icon={<Building2 size={16} />}>
      <form
        onSubmit={onSubmit}
        noValidate
        className="grid max-w-2xl gap-4 sm:grid-cols-2"
        aria-busy={saving}
      >
        {formError ? (
          <FormAlert tone="error" className="sm:col-span-2">
            {formError}
          </FormAlert>
        ) : null}
        <Input
          label="Name"
          value={values.name}
          onChange={set("name")}
          maxLength={80}
          disabled={!editable}
        />
        <Input
          label="Address"
          value={values.slug}
          onChange={(e) => setValues((v) => ({ ...v, slug: e.target.value.toLowerCase() }))}
          maxLength={48}
          disabled={!editable}
          hint="Changing it is recorded in the audit log."
        />
        <Select
          label="Time zone"
          options={tz}
          value={values.timezone}
          onChange={set("timezone")}
          disabled={!editable}
        />
        <Select
          label="Language & region"
          options={LOCALE_OPTIONS}
          value={values.locale}
          onChange={set("locale")}
          disabled={!editable}
        />
        <Select
          label="Business type"
          options={[{ value: "", label: "Not set" }, ...BUSINESS_TYPE_OPTIONS]}
          value={values.business_type}
          onChange={set("business_type")}
          disabled={!editable}
        />
        <div className="flex flex-col gap-1.5 text-sm">
          <span className="text-[13px] font-medium">Status</span>
          <span className="flex h-9 items-center capitalize text-panel-muted">
            {detail.status} · created {formatDateTime(detail.created_at)}
          </span>
        </div>
        <div className="sm:col-span-2">
          <Button type="submit" loading={saving} disabledReason={readOnly}>
            Save changes
          </Button>
        </div>
      </form>
    </Panel>
  );
}
