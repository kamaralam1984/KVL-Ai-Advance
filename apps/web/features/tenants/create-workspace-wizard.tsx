"use client";

import { hardNavigate } from "@/lib/utilities/hard-navigate";
import { CheckCircle2, Loader2 } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";

import { Badge, Button, Input, Panel, Select } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import { describeError } from "@/features/auth/schemas";
import { api, ApiError } from "@/lib/api/client";
import type { SlugCheck } from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { BUSINESS_TYPE_OPTIONS, LOCALE_OPTIONS, timezoneOptions } from "./options";

const STEPS = ["Name", "Address", "Review"] as const;
const SLUG_RE = /^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$/;

function localSlugProblem(slug: string): string | null {
  if (!SLUG_RE.test(slug))
    return "Use 3–48 lowercase letters, numbers or hyphens, starting and ending with a letter or number.";
  if (slug.includes("--")) return "Avoid consecutive hyphens.";
  return null;
}

export function CreateWorkspaceWizard() {
  const { handleAuthError } = useAuth();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [businessType, setBusinessType] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [check, setCheck] = useState<SlugCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const detectedTz = useMemo(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
    [],
  );
  const [timezone, setTimezone] = useState(detectedTz);
  const [locale, setLocale] = useState("en-IN");
  const [nameError, setNameError] = useState<string | undefined>();
  const [state, setState] = useState<"idle" | "creating" | "created">("idle");
  const [formError, setFormError] = useState<string | null>(null);
  const tzOptions = useMemo(() => timezoneOptions(timezone), [timezone]);

  // Debounced server check: suggestion from the name, or availability of an edited slug.
  useEffect(() => {
    if (step !== 1) return;
    const candidate = slugTouched ? slug : undefined;
    if (candidate !== undefined && localSlugProblem(candidate)) {
      const id = setTimeout(
        () => setCheck({ slug: candidate, available: false, reason: localSlugProblem(candidate) }),
        0,
      );
      return () => clearTimeout(id);
    }
    const controller = new AbortController();
    const id = setTimeout(() => {
      setChecking(true);
      api
        .slugCheck(candidate !== undefined ? { slug: candidate } : { name }, {
          signal: controller.signal,
        })
        .then((res) => {
          setCheck(res);
          if (!slugTouched) setSlug(res.slug);
        })
        .catch((err: unknown) => {
          if (!controller.signal.aborted && !handleAuthError(err)) setCheck(null);
        })
        .finally(() => setChecking(false));
    }, 350);
    return () => {
      controller.abort();
      clearTimeout(id);
    };
  }, [step, slug, slugTouched, name, handleAuthError]);

  function next(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setFormError(null);
    if (step === 0) {
      const trimmed = name.trim().replace(/\s+/g, " ");
      if (trimmed.length < 2 || trimmed.length > 80) {
        setNameError("Enter a name between 2 and 80 characters.");
        return;
      }
      setNameError(undefined);
      setName(trimmed);
      setStep(1);
      return;
    }
    if (step === 1) {
      if (!check?.available || check.slug !== slug) return;
      setStep(2);
      return;
    }
    void create();
  }

  async function create() {
    setState("creating");
    setFormError(null);
    try {
      await api.createTenant({
        name,
        slug,
        timezone,
        locale,
        ...(businessType ? { business_type: businessType } : {}),
      });
      setState("created");
      // Full load so every page renders in the new workspace context.
      hardNavigate("/control-center");
    } catch (err) {
      setState("idle");
      if (handleAuthError(err)) return;
      if (err instanceof ApiError && (err.code === "slug_taken" || err.code === "invalid_slug")) {
        setStep(1);
        setSlugTouched(true);
        setCheck({ slug, available: false, reason: err.message });
      }
      setFormError(describeError(err));
    }
  }

  return (
    <Panel>
      <ol className="mb-5 flex items-center gap-2 text-[13px]" aria-label="Steps">
        {STEPS.map((label, i) => (
          <li
            key={label}
            className="flex items-center gap-2"
            aria-current={i === step ? "step" : undefined}
          >
            <span
              className={cn(
                "inline-flex size-6 items-center justify-center rounded-full border text-xs font-semibold",
                i < step && "border-success bg-success/15 text-success-ink",
                i === step && "border-primary bg-primary text-white",
                i > step && "border-panel-border text-panel-muted",
              )}
            >
              {i < step ? <CheckCircle2 size={14} aria-hidden="true" /> : i + 1}
            </span>
            <span className={i === step ? "font-medium" : "text-panel-muted"}>{label}</span>
            {i < STEPS.length - 1 ? (
              <span aria-hidden="true" className="h-px w-6 bg-panel-border sm:w-10" />
            ) : null}
          </li>
        ))}
      </ol>

      <form onSubmit={next} noValidate className="flex flex-col gap-4" aria-busy={state !== "idle"}>
        {formError ? <FormAlert tone="error">{formError}</FormAlert> : null}

        {step === 0 ? (
          <>
            <Input
              label="Business or workspace name"
              name="workspace-name"
              autoFocus
              maxLength={80}
              value={name}
              onChange={(e) => setName(e.target.value)}
              error={nameError}
              hint="Shown to your team. You can rename it later."
            />
            <Select
              label="Business type (optional)"
              options={[{ value: "", label: "Choose later" }, ...BUSINESS_TYPE_OPTIONS]}
              value={businessType}
              onChange={(e) => setBusinessType(e.target.value)}
            />
          </>
        ) : null}

        {step === 1 ? (
          <div className="flex flex-col gap-1.5">
            <Input
              label="Workspace address"
              name="workspace-slug"
              autoFocus
              maxLength={48}
              value={slug}
              onChange={(e) => {
                setSlugTouched(true);
                setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"));
              }}
              error={
                check && !check.available && check.slug === slug
                  ? (check.reason ?? "Not available")
                  : undefined
              }
              hint="A short unique identifier for this workspace (letters, numbers, hyphens)."
            />
            <p className="flex min-h-5 items-center gap-1.5 text-xs" aria-live="polite">
              {checking ? (
                <>
                  <Loader2 size={13} aria-hidden="true" className="animate-spin text-panel-muted" />
                  <span className="text-panel-muted">Checking availability…</span>
                </>
              ) : check?.available && check.slug === slug ? (
                <>
                  <CheckCircle2 size={13} aria-hidden="true" className="text-success" />
                  <span className="text-success-ink">{slug} is available</span>
                </>
              ) : null}
            </p>
          </div>
        ) : null}

        {step === 2 ? (
          <div className="flex flex-col gap-4">
            <dl className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-2 rounded-[var(--radius-sm)] border border-panel-border bg-panel-sunken p-4 text-sm">
              <dt className="text-panel-muted">Name</dt>
              <dd className="truncate font-medium">{name}</dd>
              <dt className="text-panel-muted">Address</dt>
              <dd className="truncate font-mono text-[13px]">{slug}</dd>
              <dt className="text-panel-muted">Business type</dt>
              <dd>
                {BUSINESS_TYPE_OPTIONS.find((o) => o.value === businessType)?.label ?? "Not set"}
              </dd>
              <dt className="text-panel-muted">Your role</dt>
              <dd>
                <Badge tone="info">Owner</Badge>
              </dd>
            </dl>
            <div className="grid gap-4 sm:grid-cols-2">
              <Select
                label="Time zone"
                options={tzOptions}
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
              <Select
                label="Language & region"
                options={LOCALE_OPTIONS}
                value={locale}
                onChange={(e) => setLocale(e.target.value)}
              />
            </div>
          </div>
        ) : null}

        <div className="flex items-center justify-between gap-3 pt-1">
          <Button
            type="button"
            variant="ghost"
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            disabledReason={
              step === 0
                ? "This is the first step"
                : state !== "idle"
                  ? "Creating workspace"
                  : undefined
            }
          >
            Back
          </Button>
          <Button
            type="submit"
            loading={state !== "idle"}
            disabledReason={
              step === 1 && !(check?.available && check.slug === slug)
                ? "Choose an available address first"
                : undefined
            }
          >
            {step < 2
              ? "Continue"
              : state === "created"
                ? "Opening workspace…"
                : "Create workspace"}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
