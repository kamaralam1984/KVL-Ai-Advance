"use client";

import { ExternalLink } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, Fragment, useCallback, useState } from "react";

import { Button, ErrorState, Input, Panel, Select, Skeleton } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { ApiError } from "@/lib/api/client";
import type { ProviderType } from "@/lib/api/contracts";

import { SetupSteps } from "./setup-steps";
import { useTelephony } from "./use-telephony";

/** Credential inputs for one provider type. Secret fields are password inputs, never prefilled. */
export function CredentialFields({
  spec,
  values,
  onChange,
  errorField,
}: {
  spec: ProviderType;
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  errorField?: string | null;
}) {
  return (
    <>
      {spec.fields.map((f) => (
        <Input
          key={f.key}
          label={f.label}
          name={f.key}
          type={f.secret ? "password" : "text"}
          autoComplete={f.secret ? "new-password" : "off"}
          spellCheck={false}
          required
          value={values[f.key] ?? ""}
          onChange={(e) => onChange(f.key, e.target.value)}
          hint={f.help}
          error={errorField === f.key ? `${f.label} is not in the expected format.` : undefined}
        />
      ))}
    </>
  );
}

function fieldError(spec: ProviderType, values: Record<string, string>): string | null {
  for (const f of spec.fields) {
    const v = (values[f.key] ?? "").trim();
    if (!v) return f.key;
    try {
      if (!new RegExp(f.pattern).test(v)) return f.key;
    } catch {
      /* pattern unusable client-side: the server validates anyway */
    }
  }
  return null;
}

const WIZARD_STEPS = 4; // provider, environment, credentials, review & save

/** Add-provider wizard, steps 1–4 of the setup (spec §7). Steps 5–7 — connection test,
 *  capability review and activation — run on the provider page against real results. */
export function ProviderForm() {
  const router = useRouter();
  const { tid, tel, can } = useTelephony();
  const types = useResource(
    tid && `${tid}:tel-types`,
    useCallback((s: AbortSignal) => tel!.providerTypes({ signal: s }), [tel]),
  );
  const [step, setStep] = useState(0);
  const [key, setKey] = useState("twilio");
  const [name, setName] = useState("");
  const [env, setEnv] = useState<"sandbox" | "production">("production");
  const [config, setConfig] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorField, setErrorField] = useState<string | null>(null);

  if (!can.manageProviders)
    return (
      <Panel>
        <FormAlert tone="info">
          Only workspace owners and admins can connect telephony providers.
        </FormAlert>
      </Panel>
    );
  if (types.error)
    return (
      <Panel>
        <ErrorState
          title="Couldn’t load provider types"
          description={types.error}
          onRetry={types.reload}
        />
      </Panel>
    );
  if (!types.data) return <Skeleton className="h-80 rounded-[var(--radius-lg)]" />;
  const spec = types.data.find((t) => t.key === key) ?? types.data[0];
  if (!spec) return null;

  async function save() {
    if (!tel || !spec) return;
    setBusy(true);
    setError(null);
    setErrorField(null);
    try {
      const p = await tel.createProvider({
        provider_key: spec.key,
        display_name: name.trim() || spec.name,
        environment: env,
        config,
      });
      setConfig({}); // drop secrets from memory as soon as they are stored server-side
      router.push(`/telephony/providers/${p.id}?created=1`);
    } catch (err) {
      setError(describeError(err));
      const field =
        err instanceof ApiError ? (err.details as { field?: unknown } | undefined)?.field : null;
      if (typeof field === "string") {
        setErrorField(field);
        setStep(2); // back to the credentials step, with the field marked
      }
      setBusy(false);
    }
  }

  function next(e: FormEvent) {
    e.preventDefault();
    if (!spec) return;
    setError(null);
    if (step === 2) {
      const bad = fieldError(spec, config);
      setErrorField(bad);
      if (bad) return;
    }
    if (step < WIZARD_STEPS - 1) setStep(step + 1);
    else void save();
  }

  return (
    <Panel title="Connect a provider">
      <div className="mb-5">
        <SetupSteps current={step} />
      </div>
      <form
        onSubmit={next}
        className="flex max-w-xl flex-col gap-4"
        noValidate
        aria-busy={busy}
        aria-label="Connect a provider"
      >
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}

        {step === 0 ? (
          <>
            <Select
              label="Provider"
              value={key}
              onChange={(e) => {
                setKey(e.target.value);
                setConfig({});
              }}
              options={types.data.map((t) => ({ value: t.key, label: t.name }))}
            />
            <p className="-mt-2 text-[13px] text-panel-muted">
              {spec.description}{" "}
              <a
                href={spec.docs_url}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-0.5 text-primary-ink hover:underline"
              >
                Provider docs <ExternalLink size={12} aria-hidden="true" />
              </a>
            </p>
          </>
        ) : null}

        {step === 1 ? (
          <>
            <Select
              label="Environment"
              value={env}
              onChange={(e) => setEnv(e.target.value as "sandbox" | "production")}
              hint="Sandbox = test/trial credentials. Production calls real phone numbers and is billed by your carrier."
              options={[
                { value: "production", label: "Production" },
                { value: "sandbox", label: "Sandbox" },
              ]}
            />
            <Input
              label="Display name"
              value={name}
              maxLength={80}
              placeholder={`${spec.name} — main account`}
              onChange={(e) => setName(e.target.value)}
            />
          </>
        ) : null}

        {step === 2 ? (
          <fieldset className="flex flex-col gap-4 rounded-[var(--radius-md)] border border-panel-border p-3">
            <legend className="px-1 text-[13px] font-medium">Credentials</legend>
            <CredentialFields
              spec={spec}
              values={config}
              onChange={(k, v) => setConfig((c) => ({ ...c, [k]: v }))}
              errorField={errorField}
            />
            <p className="text-xs text-panel-muted">
              Secrets are encrypted before storage and are never shown again — only the last 4
              characters are displayed.
            </p>
          </fieldset>
        ) : null}

        {step === 3 ? (
          <>
            <dl className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
              <dt className="text-panel-muted">Provider</dt>
              <dd>{spec.name}</dd>
              <dt className="text-panel-muted">Environment</dt>
              <dd>{env === "production" ? "Production" : "Sandbox"}</dd>
              <dt className="text-panel-muted">Display name</dt>
              <dd>{name.trim() || spec.name}</dd>
              {spec.fields.map((f) => (
                <Fragment key={f.key}>
                  <dt className="text-panel-muted">{f.label}</dt>
                  <dd className="font-mono">
                    {f.secret ? "•••• (hidden)" : (config[f.key] ?? "").trim()}
                  </dd>
                </Fragment>
              ))}
            </dl>
            <FormAlert tone="info">
              Saving does not mark the provider connected. Next you will run a live connection test
              with {spec.name}, review the capabilities it reports, then activate it.
            </FormAlert>
          </>
        ) : null}

        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={busy}>
            {step === WIZARD_STEPS - 1 ? "Save provider" : "Continue"}
          </Button>
          {step > 0 ? (
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => {
                setError(null);
                setStep(step - 1);
              }}
            >
              Back
            </Button>
          ) : null}
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setConfig({});
              router.push("/telephony");
            }}
          >
            Cancel
          </Button>
        </div>
      </form>
    </Panel>
  );
}
