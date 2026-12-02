"use client";

import {
  CheckCircle2,
  CircleAlert,
  Copy,
  History,
  Power,
  Rocket,
  Save,
  ShieldCheck,
  Trash2,
  Undo2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { Device, Lamp } from "@/components/device/device";
import { Knob } from "@/components/device/knob";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  EmptyState,
  ErrorState,
  Panel,
  Select,
  Skeleton,
} from "@/components/ui";
import { STATUS_TONE } from "@/features/agents/types";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { ApiError } from "@/lib/api/client";
import type {
  AgentDiff,
  ValidationReport,
  VoiceModelCaps,
  VoiceProfileDetail,
  VoiceProvider,
} from "@/lib/api/contracts";

import { PreviewPlayer } from "./preview-player";
import {
  asProfileConfig,
  DEFAULT_PREVIEW_TEXT,
  LANGUAGE_LABEL,
  type VoiceProfileConfig,
} from "./types";
import { useVoiceStudio } from "./use-voice-studio";

export function ProfileBuilder({ profileId }: { profileId: string }) {
  const router = useRouter();
  const { tid, vs, can } = useVoiceStudio();
  const [tick, setTick] = useState(0);
  const detail = useResource(
    tid ? `${tid}:voice-profile:${profileId}:${tick}` : null,
    useCallback((s: AbortSignal) => vs!.get(profileId, { signal: s }), [vs, profileId]),
  );
  const providers = useResource(
    tid ? `${tid}:voice-providers` : null,
    useCallback((s: AbortSignal) => vs!.providers({ signal: s }), [vs]),
  );
  const catalog = useResource(
    tid ? `${tid}:voice-catalog-all` : null,
    useCallback((s: AbortSignal) => vs!.catalog(new URLSearchParams(), { signal: s }), [vs]),
  );
  const [syncedFrom, setSyncedFrom] = useState<VoiceProfileDetail | null>(null);
  const [cfg, setCfg] = useState<VoiceProfileConfig | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);

  if (detail.data && detail.data !== syncedFrom && !dirty) {
    setSyncedFrom(detail.data);
    setCfg(asProfileConfig(detail.data.configuration));
  }

  if (!can.view) {
    return (
      <EmptyState
        title="Voice Studio isn't available for your role"
        description="Ask a workspace admin for access."
      />
    );
  }
  if (detail.error) {
    return (
      <ErrorState
        title="Couldn’t load this voice profile"
        description={detail.error}
        onRetry={detail.reload}
      />
    );
  }
  const d = detail.data;
  const provider = providers.data?.find((p) => p.key === cfg?.provider);
  if (!d || !cfg || !provider) return <Skeleton className="h-96" />;

  const readOnly = !can.manage || d.status === "archived";
  const model = provider.models.find((m) => m.model_key === cfg.model);
  const set = (fn: (c: VoiceProfileConfig) => VoiceProfileConfig) => {
    if (readOnly) return;
    setCfg((c) => (c ? fn(c) : c));
    setDirty(true);
  };

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await fn();
      setDirty(false);
      setTick((x) => x + 1);
    } catch (err) {
      setError(
        err instanceof ApiError && err.code === "voice_profile_revision_conflict"
          ? "Someone else saved this voice profile. Reload to see their changes (your edits are kept until you reload)."
          : describeError(err),
      );
    } finally {
      setBusy(null);
    }
  }
  const save = () => run("save", () => vs!.save(d.id, d.draft_revision, { ...cfg }));
  const validate = () =>
    run("validate", async () => {
      if (dirty) await vs!.save(d.id, d.draft_revision, { ...cfg });
      await vs!.validate(d.id);
    });

  return (
    <div className="flex flex-col gap-4">
      <Panel
        title={d.name}
        icon={<ShieldCheck size={16} />}
        actions={
          <span className="flex items-center gap-2 text-xs">
            <Badge tone={STATUS_TONE[d.status] ?? "neutral"}>{d.status}</Badge>
            {d.published_version_number ? (
              <Badge tone="success">Live v{d.published_version_number}</Badge>
            ) : null}
          </span>
        }
      >
        <div className="mb-3 flex flex-wrap gap-2">
          <Button
            size="sm"
            leadingIcon={<Save size={14} />}
            loading={busy === "save"}
            disabledReason={readOnly ? "Read-only." : dirty ? undefined : "No unsaved changes."}
            onClick={() => void save()}
          >
            Save draft
          </Button>
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<ShieldCheck size={14} />}
            loading={busy === "validate"}
            disabledReason={readOnly ? "Read-only." : undefined}
            onClick={() => void validate()}
          >
            Validate
          </Button>
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<Rocket size={14} />}
            disabledReason={
              !can.publish
                ? "Needs the voice studio publish permission."
                : dirty
                  ? "Save and validate first."
                  : !d.validated_current_draft
                    ? "Validate the current draft first."
                    : d.validation_report?.status === "blocked"
                      ? "Validation is blocked."
                      : undefined
            }
            onClick={() => setPublishing(true)}
          >
            Publish
          </Button>
          {dirty ? (
            <span className="self-center text-xs text-warning-ink">Unsaved changes</span>
          ) : null}
        </div>
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        {d.description ? <p className="text-sm text-panel-muted">{d.description}</p> : null}
        <p className="text-xs text-panel-muted">
          Draft revision {d.draft_revision}
          {d.published_version_number && d.draft_differs_from_published
            ? " · differs from the live version"
            : ""}
          {" · "}Updated {relativeTime(d.updated_at)}
        </p>
      </Panel>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <VoiceSection
            cfg={cfg}
            set={set}
            provider={provider}
            providers={providers.data ?? []}
            model={model}
            readOnly={readOnly}
            voices={(catalog.data?.items ?? []).filter((v) => v.provider === cfg.provider)}
            catalogReason={
              catalog.error ??
              (catalog.data?.providers && cfg.provider in catalog.data.providers
                ? catalog.data.providers[cfg.provider]!.reason
                : catalog.data?.refresh.reason)
            }
          />
          {model ? (
            <ControlsDevice
              cfg={cfg}
              set={set}
              model={model}
              readOnly={readOnly}
              provider={provider}
            />
          ) : null}
          <OutputSection
            cfg={cfg}
            set={set}
            model={model}
            provider={provider}
            readOnly={readOnly}
          />
          <PreviewSandbox cfg={cfg} set={set} readOnly={readOnly} profileId={d.id} />
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <ValidationPanel
            report={d.validation_report}
            current={d.validated_current_draft && !dirty}
          />
          <VersionsPanel
            profileId={d.id}
            canPublish={can.publish}
            tick={tick}
            onRolledBack={() => setTick((x) => x + 1)}
          />
          <Lifecycle
            d={d}
            readOnly={!can.manage}
            onChanged={() => setTick((x) => x + 1)}
            onDeleted={() => router.push("/voice-studio?tab=profiles")}
          />
        </div>
      </div>
      <PublishDialog
        open={publishing}
        onClose={() => setPublishing(false)}
        d={d}
        onPublished={() => {
          setPublishing(false);
          setTick((x) => x + 1);
        }}
      />
    </div>
  );
}

type SetCfg = (fn: (c: VoiceProfileConfig) => VoiceProfileConfig) => void;

function VoiceSection({
  cfg,
  set,
  provider,
  providers,
  model,
  readOnly,
  voices,
  catalogReason,
}: {
  cfg: VoiceProfileConfig;
  set: SetCfg;
  provider: VoiceProvider;
  providers: VoiceProvider[];
  model: VoiceModelCaps | undefined;
  readOnly: boolean;
  voices: { voice_id: string; name: string; licence?: string; commercial?: boolean }[];
  catalogReason: string | null | undefined;
}) {
  const known = voices.some((v) => v.voice_id === cfg.voice_id);
  const chosen = voices.find((v) => v.voice_id === cfg.voice_id);
  return (
    <Panel title="Voice, model & language">
      <div className="mb-3 max-w-md">
        <Select
          label="Voice engine"
          value={cfg.provider}
          disabled={readOnly}
          onChange={(e) => {
            const next = providers.find((p) => p.key === e.target.value);
            if (!next) return;
            set((c) => ({
              ...c,
              provider: next.key as VoiceProfileConfig["provider"],
              model: next.default_model ?? next.models[0]?.model_key ?? c.model,
              voice_id: "",
              voice_name: "",
              settings: { ...c.settings, speed: 1, stability: 0.5 },
            }));
          }}
          options={providers.map((p) => ({
            value: p.key,
            label: `${p.display_name}${p.configured ? "" : " (not configured)"}`,
          }))}
          hint={
            cfg.provider === "kvl_local"
              ? "Runs on your own server: no per-character cost."
              : "Cloud API: billed per character by the provider."
          }
        />
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Select
          label="Voice (provider catalog)"
          value={cfg.voice_id}
          disabled={readOnly}
          onChange={(e) => {
            const v = voices.find((x) => x.voice_id === e.target.value);
            set((c) => ({ ...c, voice_id: e.target.value, voice_name: v?.name ?? "" }));
          }}
          options={[
            { value: "", label: "Choose a voice…" },
            ...(cfg.voice_id && !known
              ? [
                  {
                    value: cfg.voice_id,
                    label: `${cfg.voice_name || cfg.voice_id} (not in catalog)`,
                  },
                ]
              : []),
            ...voices.map((v) => ({ value: v.voice_id, label: v.name })),
          ]}
        />
        <Select
          label="Model"
          value={cfg.model}
          disabled={readOnly}
          onChange={(e) => set((c) => ({ ...c, model: e.target.value }))}
          options={provider.models.map((m) => ({
            value: m.model_key,
            label: `${m.display_name}${provider.allowed_models.includes(m.model_key) ? "" : " (not allowed)"}`,
          }))}
        />
        <Select
          label="Call language"
          value={cfg.language}
          disabled={readOnly}
          onChange={(e) =>
            set((c) => ({ ...c, language: e.target.value as VoiceProfileConfig["language"] }))
          }
          options={(["multi", "hi", "en"] as const).map((l) => ({
            value: l,
            label: `${LANGUAGE_LABEL[l]}${l !== "multi" && model && !model.languages.includes(l) ? " (model lacks it)" : ""}`,
          }))}
        />
      </div>
      {model ? (
        <p className="mt-2 text-xs text-panel-muted">
          {model.display_name}: latency {model.latency_class}, {model.languages.length} documented
          languages
          {model.notes.length ? ` · ${model.notes.join(" ")}` : ""}
        </p>
      ) : null}
      {catalogReason ? <p className="mt-2 text-xs text-warning-ink">{catalogReason}</p> : null}
      {chosen?.licence ? (
        <p
          className={`mt-2 text-xs ${chosen.commercial ? "text-panel-muted" : "text-warning-ink"}`}
        >
          {chosen.commercial
            ? `Licence: ${chosen.licence}`
            : `Evaluation only — ${chosen.licence}. Live campaigns are blocked with this voice; train your own voice for real calls.`}
        </p>
      ) : null}
      <p className="mt-2 text-xs text-panel-muted">
        {cfg.provider === "kvl_local"
          ? "Self-hosted voices: built-in (evaluation only) or your own trained voice."
          : "Only the provider’s premade voices can be used."}{" "}
        <Link className="underline" href="/voice-studio?tab=catalog">
          Browse the catalog
        </Link>{" "}
        to listen first.
      </p>
    </Panel>
  );
}

const fmt2 = (v: number) => v.toFixed(2);

function ControlsDevice({
  cfg,
  set,
  model,
  readOnly,
  provider,
}: {
  cfg: VoiceProfileConfig;
  set: SetCfg;
  model: VoiceModelCaps;
  readOnly: boolean;
  provider: VoiceProvider;
}) {
  const s = model.settings;
  const knob = (
    key: keyof VoiceProfileConfig["settings"],
    format = fmt2,
    minLabel?: string,
    maxLabel?: string,
  ) => {
    const r = s[key];
    if (!r) return null;
    return (
      <Knob
        key={key}
        label={r.label}
        value={cfg.settings[key]}
        min={r.min}
        max={r.max}
        step={r.step}
        defaultValue={r.default}
        format={format}
        minLabel={minLabel}
        maxLabel={maxLabel}
        hint={r.help}
        disabled={readOnly}
        onChange={(v) => set((c) => ({ ...c, settings: { ...c.settings, [key]: v } }))}
      />
    );
  };
  return (
    <Device
      title="Voice controls"
      subtitle={`${provider.display_name} · ${model.display_name} · only controls the model supports`}
      status={
        <Lamp
          on={provider.configured}
          label={provider.configured ? "Provider key set" : "No provider key"}
          tone={provider.configured ? "ok" : "warn"}
        />
      }
    >
      <div className="flex flex-wrap justify-center gap-x-6 gap-y-4">
        {knob("speed", (v) => `${v.toFixed(2)}×`, "Slow", "Fast")}
        {knob("stability", fmt2, "Varied", "Even")}
        {knob("similarity_boost", fmt2, "Low", "High")}
        {knob("style", fmt2, "Off", "Max")}
        <Knob
          label={model.gain.label}
          value={cfg.gain_db}
          min={model.gain.min}
          max={model.gain.max}
          step={model.gain.step}
          defaultValue={model.gain.default}
          bipolar
          format={(v) => `${v > 0 ? "+" : ""}${v.toFixed(1)} dB`}
          minLabel={`${model.gain.min}`}
          maxLabel={`+${model.gain.max}`}
          hint={model.gain.help}
          disabled={readOnly}
          onChange={(v) => set((c) => ({ ...c, gain_db: v }))}
        />
      </div>
      <p className="mt-3 text-center text-[11px] text-[var(--dev-muted)]">
        {model.pitch ? "" : `No pitch knob: ${provider.display_name} has no pitch control. `}
        {model.pronunciation ? "" : "Pronunciation lexicons are not available on live calls yet."}
      </p>
    </Device>
  );
}

function OutputSection({
  cfg,
  set,
  model,
  provider,
  readOnly,
}: {
  cfg: VoiceProfileConfig;
  set: SetCfg;
  model: VoiceModelCaps | undefined;
  provider: VoiceProvider;
  readOnly: boolean;
}) {
  const transport = provider.transports[cfg.output.transport];
  const fmt = provider.output_formats[cfg.output.format];
  const ok = Boolean(
    transport?.formats.includes(cfg.output.format) &&
    cfg.output.streaming &&
    model?.output_formats.includes(cfg.output.format),
  );
  return (
    <Panel title="Audio format & runtime compatibility">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Select
          label="Output format"
          value={cfg.output.format}
          disabled={readOnly}
          onChange={(e) =>
            set((c) => ({
              ...c,
              output: {
                ...c.output,
                format: e.target.value as VoiceProfileConfig["output"]["format"],
              },
            }))
          }
          options={(model?.output_formats ?? [cfg.output.format]).map((k) => {
            const f = provider.output_formats[k];
            return { value: k, label: f ? `${f.encoding} · ${f.sample_rate / 1000} kHz` : k };
          })}
        />
        <div className="text-sm">
          <p className="text-xs text-panel-muted">Transport</p>
          <p>{transport?.label ?? cfg.output.transport}</p>
        </div>
        <div className="text-sm">
          <p className="text-xs text-panel-muted">Streaming</p>
          <p>{cfg.output.streaming ? "On (required for calls)" : "Off"}</p>
        </div>
      </div>
      <p
        className={`mt-3 flex items-center gap-2 text-sm ${ok ? "text-success-ink" : "text-danger-ink"}`}
        role="status"
      >
        {ok ? (
          <CheckCircle2 size={15} aria-hidden="true" />
        ) : (
          <CircleAlert size={15} aria-hidden="true" />
        )}
        {ok
          ? `Compatible with phone calls: ${fmt?.encoding} ${fmt ? fmt.sample_rate / 1000 : ""} kHz, mono, no transcoding.`
          : `Not compatible with phone calls: ${transport?.label} needs ${transport?.formats.join(", ")}. Publishing will be blocked.`}
      </p>
    </Panel>
  );
}

function PreviewSandbox({
  cfg,
  set,
  readOnly,
  profileId,
}: {
  cfg: VoiceProfileConfig;
  set: SetCfg;
  readOnly: boolean;
  profileId: string;
}) {
  const { tid, vs, can } = useVoiceStudio();
  const [mode, setMode] = useState<"telephone" | "studio">("telephone");
  const [usageTick, setUsageTick] = useState(0);
  const usage = useResource(
    tid ? `${tid}:voice-preview-usage:${usageTick}` : null,
    useCallback((s: AbortSignal) => vs!.usage({ signal: s }), [vs]),
  );
  const text = cfg.preview_text || DEFAULT_PREVIEW_TEXT;
  const max = usage.data?.max_text_length ?? 300;
  const reason = !can.preview
    ? "Needs the voice studio preview permission."
    : !cfg.voice_id
      ? "Choose a voice first."
      : usage.data && !usage.data.enabled
        ? "Previews are turned off on this server."
        : usage.data && usage.data.remaining <= 0
          ? "This workspace used its preview quota for the last 24 hours."
          : text.length > max
            ? `Preview text is limited to ${max} characters.`
            : undefined;
  return (
    <Panel title="Preview sandbox">
      <label className="flex flex-col gap-1 text-sm" htmlFor={`pt-${profileId}`}>
        <span className="font-medium">Preview text</span>
        <textarea
          id={`pt-${profileId}`}
          className="min-h-20 rounded-[var(--radius-md)] border border-panel-border bg-panel-surface p-2 text-sm"
          value={cfg.preview_text}
          placeholder={DEFAULT_PREVIEW_TEXT}
          maxLength={1000}
          readOnly={readOnly}
          onChange={(e) => set((c) => ({ ...c, preview_text: e.target.value }))}
        />
        <span className="text-xs text-panel-muted">
          {text.length} / {max} characters
        </span>
      </label>
      <fieldset className="mt-3 flex flex-wrap gap-4 text-sm">
        <legend className="sr-only">Preview quality</legend>
        {(["telephone", "studio"] as const).map((m) => (
          <label key={m} className="flex items-center gap-2">
            <input
              type="radio"
              name={`mode-${profileId}`}
              checked={mode === m}
              onChange={() => setMode(m)}
            />
            {m === "telephone"
              ? "Telephone (exactly what callers hear: 8 kHz, with volume)"
              : cfg.provider === "kvl_local"
                ? "Studio (WAV at the voice's full quality, better than calls)"
                : "Studio (MP3, higher quality than calls)"}
          </label>
        ))}
      </fieldset>
      <div className="mt-3">
        <PreviewPlayer
          label="Generate & play"
          disabledReason={reason}
          onLoaded={() => setUsageTick((x) => x + 1)}
          load={async (signal) => {
            const res = await vs!.preview(
              {
                text,
                output: mode,
                provider: cfg.provider,
                model: cfg.model,
                voice_id: cfg.voice_id,
                language: cfg.language,
                settings: cfg.settings,
                gain_db: cfg.gain_db,
              },
              { signal },
            );
            return res.blob();
          }}
          note={`Generated preview, not a live call: no calls, messages or CRM changes. Audio is not stored. ${
            usage.data
              ? `${usage.data.remaining} of ${usage.data.limit_24h} previews left in this workspace (24 h).`
              : ""
          }`}
        />
      </div>
    </Panel>
  );
}

function ValidationPanel({
  report,
  current,
}: {
  report: ValidationReport | null;
  current: boolean;
}) {
  return (
    <Panel title="Validation" icon={<ShieldCheck size={16} />}>
      {!report ? (
        <EmptyState
          compact
          title="Not validated yet"
          description="Validate to check capabilities, language and phone compatibility."
        />
      ) : (
        <div className="flex flex-col gap-2">
          <p className="flex items-center gap-2 text-sm">
            {report.status === "passed" ? (
              <CheckCircle2 size={16} className="text-success-ink" aria-hidden="true" />
            ) : (
              <CircleAlert
                size={16}
                className={report.status === "blocked" ? "text-danger-ink" : "text-warning-ink"}
                aria-hidden="true"
              />
            )}
            <span className="font-medium capitalize">{report.status}</span>
            {!current ? <Badge tone="warning">Draft changed since</Badge> : null}
          </p>
          <ul className="flex flex-col gap-1.5" aria-label="Validation checks">
            {report.checks.map((c) => (
              <li key={c.id} className="flex items-start gap-2 text-sm">
                <Badge
                  tone={
                    c.severity === "blocked"
                      ? "danger"
                      : c.severity === "warning"
                        ? "warning"
                        : "neutral"
                  }
                >
                  {c.severity}
                </Badge>
                <span>
                  <span className="text-xs text-panel-muted">{c.section} · </span>
                  {c.message}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

function VersionsPanel({
  profileId,
  canPublish,
  tick,
  onRolledBack,
}: {
  profileId: string;
  canPublish: boolean;
  tick: number;
  onRolledBack: () => void;
}) {
  const { tid, vs } = useVoiceStudio();
  const list = useResource(
    tid ? `${tid}:voice-profile-versions:${profileId}:${tick}` : null,
    useCallback((s: AbortSignal) => vs!.versions(profileId, { signal: s }), [vs, profileId]),
  );
  const [diff, setDiff] = useState<{ v: number; d: AgentDiff } | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <Panel title="Version history" icon={<History size={16} />}>
      {!list.data ? (
        <Skeleton className="h-24" />
      ) : list.data.length === 0 ? (
        <EmptyState
          compact
          title="Not published yet"
          description="Publishing creates an immutable version that agents can pin."
        />
      ) : (
        <ol className="flex flex-col gap-2" aria-label="Versions">
          {list.data.map((v) => (
            <li key={v.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">v{v.version_number}</span>
                {v.current ? <Badge tone="success">Live</Badge> : null}
                <span className="text-xs text-panel-muted">
                  {v.voice_name || "—"} · {relativeTime(v.published_at)} · {v.change_count} change
                  {v.change_count === 1 ? "" : "s"}
                  {v.source_version_id ? " · rollback" : ""}
                </span>
              </span>
              <span className="flex gap-1">
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={async () =>
                    setDiff({ v: v.version_number, d: await vs!.diff(profileId, v.id, null) })
                  }
                >
                  Diff vs draft
                </Button>
                {!v.current ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    leadingIcon={<Undo2 size={13} />}
                    disabledReason={
                      canPublish ? undefined : "Needs the voice studio publish permission."
                    }
                    onClick={async () => {
                      setError(null);
                      try {
                        await vs!.rollback(profileId, v.id);
                        list.reload();
                        onRolledBack();
                      } catch (err) {
                        setError(describeError(err));
                      }
                    }}
                  >
                    Roll back
                  </Button>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      )}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {diff ? (
        <div className="mt-3 text-xs">
          <p className="font-medium">
            v{diff.v} → current draft: {diff.d.count} difference{diff.d.count === 1 ? "" : "s"}
          </p>
          <ul className="mt-1 flex flex-col gap-1" aria-label="Differences">
            {diff.d.changed.slice(0, 30).map((c) => (
              <li key={c.field} className="break-all font-mono">
                {c.field}: {JSON.stringify(c.from)} → {JSON.stringify(c.to)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Panel>
  );
}

function PublishDialog({
  open,
  onClose,
  d,
  onPublished,
}: {
  open: boolean;
  onClose: () => void;
  d: VoiceProfileDetail;
  onPublished: () => void;
}) {
  const { vs } = useVoiceStudio();
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const warnings = d.validation_report?.checks.filter((c) => c.severity === "warning") ?? [];
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Publish ${d.name}?`}
      description="Creates a new immutable version. Agents keep the version they pinned until you update their binding."
    >
      <div className="flex flex-col gap-3">
        {warnings.length ? (
          <>
            <ul className="list-disc pl-5 text-sm">
              {warnings.map((w) => (
                <li key={w.id}>{w.message}</li>
              ))}
            </ul>
            <Checkbox
              label="I reviewed these warnings"
              checked={ack}
              onChange={(e) => setAck(e.target.checked)}
            />
          </>
        ) : null}
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            leadingIcon={<Rocket size={14} />}
            loading={busy}
            disabledReason={warnings.length && !ack ? "Acknowledge the warnings first." : undefined}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await vs!.publish(d.id, d.draft_revision, ack);
                onPublished();
              } catch (err) {
                setError(describeError(err));
              } finally {
                setBusy(false);
              }
            }}
          >
            Publish
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Lifecycle({
  d,
  readOnly,
  onChanged,
  onDeleted,
}: {
  d: VoiceProfileDetail;
  readOnly: boolean;
  onChanged: () => void;
  onDeleted: () => void;
}) {
  const router = useRouter();
  const { vs } = useVoiceStudio();
  const [error, setError] = useState<string | null>(null);
  const reason = readOnly
    ? "Needs the voice studio manage permission."
    : d.status === "archived"
      ? "Archived profiles are read-only."
      : undefined;
  async function act(fn: () => Promise<unknown>, after = onChanged) {
    setError(null);
    try {
      await fn();
      after();
    } catch (err) {
      setError(describeError(err));
    }
  }
  return (
    <Panel title="Lifecycle" icon={<Power size={16} />}>
      <div className="flex flex-wrap gap-2">
        {d.status === "disabled" ? (
          <Button
            size="sm"
            variant="secondary"
            disabledReason={reason}
            onClick={() => act(() => vs!.enable(d.id))}
          >
            Enable
          </Button>
        ) : (
          <Button
            size="sm"
            variant="secondary"
            disabledReason={
              reason ?? (d.published_version_id ? undefined : "Nothing published to disable.")
            }
            onClick={() => act(() => vs!.disable(d.id))}
          >
            Disable for new calls
          </Button>
        )}
        <Button
          size="sm"
          variant="secondary"
          leadingIcon={<Copy size={14} />}
          disabledReason={readOnly ? "Needs the voice studio manage permission." : undefined}
          onClick={() =>
            act(
              async () => {
                const c = await vs!.duplicate(d.id, `${d.name} copy`.slice(0, 80));
                router.push(`/voice-studio/profiles/${c.id}`);
              },
              () => undefined,
            )
          }
        >
          Duplicate
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabledReason={reason}
          onClick={() => act(() => vs!.archive(d.id))}
        >
          Archive
        </Button>
        <Button
          size="sm"
          variant="danger"
          leadingIcon={<Trash2 size={14} />}
          disabledReason={
            reason ??
            (d.published_version_id
              ? "Published profiles are kept for call history: archive instead."
              : undefined)
          }
          onClick={() => act(() => vs!.remove(d.id), onDeleted)}
        >
          Delete draft
        </Button>
      </div>
      <p className="mt-2 text-xs text-panel-muted">
        Disabling makes new calls with this voice fail with a clear error (there is no automatic
        fallback voice). Calls in progress are not affected.
      </p>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
    </Panel>
  );
}
