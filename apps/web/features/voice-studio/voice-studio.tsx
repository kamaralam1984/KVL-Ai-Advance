"use client";

import { AudioLines, Library, Plus, RefreshCw, Settings2, Star, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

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
  TableShell,
  Tabs,
  Toggle,
} from "@/components/ui";
import { STATUS_TONE } from "@/features/agents/types";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import type { CatalogVoice, VoiceProvider } from "@/lib/api/contracts";

import { PreviewPlayer } from "./preview-player";
import { MyVoiceHome } from "./my-voice";
import { DEFAULT_PROFILE, ISO_LANGUAGE, LANGUAGE_LABEL } from "./types";
import { useVoiceStudio } from "./use-voice-studio";

const TABS = ["overview", "catalog", "profiles", "my-voice", "settings"] as const;
type Tab = (typeof TABS)[number];

export function VoiceStudio() {
  const { can } = useVoiceStudio();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = (TABS as readonly string[]).includes(raw ?? "") ? (raw as Tab) : "overview";
  const setTab = (id: string) => router.replace(`${pathname}?tab=${id}`, { scroll: false });
  if (!can.view) {
    return (
      <EmptyState
        title="Voice Studio isn't available for your role"
        description="Ask a workspace admin for access."
      />
    );
  }
  return (
    <Tabs
      label="Voice Studio sections"
      surface="shell"
      value={tab}
      onValueChange={setTab}
      items={[
        { id: "overview", label: "Overview", content: <Overview onOpen={setTab} /> },
        { id: "catalog", label: "Voice catalog", content: <Catalog /> },
        { id: "profiles", label: "Voice profiles", content: <Profiles /> },
        { id: "my-voice", label: "My voice", content: <MyVoiceHome /> },
        {
          id: "settings",
          label: "Provider settings",
          content: <ProviderSettings />,
          disabled: !can.settings,
        },
      ]}
    />
  );
}

// ------------------------------------------------------------------ overview

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-[var(--radius-md)] border border-panel-border p-3">
      <p className="text-xs text-panel-muted">{label}</p>
      <p className="text-xl font-semibold tabular">{value}</p>
      {hint ? <p className="text-xs text-panel-muted">{hint}</p> : null}
    </div>
  );
}

function Overview({ onOpen }: { onOpen: (tab: string) => void }) {
  const { tid, vs } = useVoiceStudio();
  const ov = useResource(
    tid ? `${tid}:voice-studio:overview` : null,
    useCallback((s: AbortSignal) => vs!.overview({ signal: s }), [vs]),
  );
  if (ov.error)
    return (
      <ErrorState title="Couldn’t load Voice Studio" description={ov.error} onRetry={ov.reload} />
    );
  if (!ov.data) return <Skeleton className="h-48" />;
  const d = ov.data;
  const p = d.providers[0];
  const published = d.profiles.published ?? 0;
  const drafts = d.profiles.draft ?? 0;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Panel title="At a glance" icon={<AudioLines size={16} />}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Catalog voices" value={String(d.catalog_voices)} hint="Provider premade" />
          <Stat label="Published profiles" value={String(published)} />
          <Stat label="Draft profiles" value={String(drafts)} />
          <Stat
            label="Previews (24 h)"
            value={`${d.preview.used_24h} / ${d.preview.limit_24h}`}
            hint={d.preview.failed_24h ? `${d.preview.failed_24h} failed` : undefined}
          />
        </div>
        {d.profiles_needing_attention ? (
          <p className="mt-3 text-sm text-warning-ink">
            {d.profiles_needing_attention} profile
            {d.profiles_needing_attention === 1 ? " has" : "s have"} validation warnings or blocks.
          </p>
        ) : null}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button size="sm" leadingIcon={<Library size={14} />} onClick={() => onOpen("catalog")}>
            Browse voices
          </Button>
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<UserRound size={14} />}
            onClick={() => onOpen("profiles")}
          >
            Voice profiles
          </Button>
        </div>
        <h3 className="mt-5 text-sm font-semibold">Recently changed</h3>
        {d.recent.length ? (
          <ul className="mt-2 flex flex-col gap-1.5 text-sm">
            {d.recent.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-2">
                <Link href={`/voice-studio/profiles/${r.id}`} className="hover:text-primary-ink">
                  {r.name}
                </Link>
                <span className="flex items-center gap-2 text-xs text-panel-muted">
                  <Badge tone={STATUS_TONE[r.status] ?? "neutral"}>{r.status}</Badge>
                  {relativeTime(r.updated_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-panel-muted">No voice profiles yet.</p>
        )}
      </Panel>
      {p ? <ProviderStatus p={p} /> : null}
    </div>
  );
}

function ProviderStatus({ p }: { p: VoiceProvider }) {
  return (
    <Panel title={`Provider · ${p.display_name}`} icon={<Settings2 size={16} />}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
        <dt className="text-panel-muted">Key</dt>
        <dd>
          {p.configured ? (
            <Badge tone="success">Configured</Badge>
          ) : (
            <Badge tone="warning">Not set</Badge>
          )}
        </dd>
        <dt className="text-panel-muted">Live check</dt>
        <dd>{p.verified ? <Badge tone="success">Verified</Badge> : <Badge>Not verified</Badge>}</dd>
        <dt className="text-panel-muted">Workspace</dt>
        <dd>{p.enabled ? "Enabled" : "Disabled"}</dd>
        <dt className="text-panel-muted">Catalog</dt>
        <dd>
          {p.catalog.refreshed_at
            ? `${p.catalog.ok ? `${p.catalog.voice_count} voices` : `failed (${p.catalog.error_code})`} · ${relativeTime(p.catalog.refreshed_at)}`
            : "Never fetched"}
        </dd>
      </dl>
      {p.reason ? <p className="mt-3 text-xs text-warning-ink">{p.reason}</p> : null}
      <p className="mt-3 text-xs text-panel-muted">
        “Verified” comes only from the live provider check on the AI Call Machine page. Pitch
        control is not offered: {p.display_name} has none.
      </p>
    </Panel>
  );
}

// ------------------------------------------------------------------ catalog

function Catalog() {
  const { tid, vs, can } = useVoiceStudio();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [language, setLanguage] = useState("");
  const [gender, setGender] = useState("");
  const [accent, setAccent] = useState("");
  const [favorites, setFavorites] = useState(false);
  const [tick, setTick] = useState(0);
  const [creating, setCreating] = useState<CatalogVoice | null>(null);
  const query = new URLSearchParams();
  if (q.trim()) query.set("q", q.trim());
  if (language) query.set("language", language);
  if (gender) query.set("gender", gender);
  if (accent) query.set("accent", accent);
  if (favorites) query.set("favorites", "true");
  const qs = query.toString();
  const cat = useResource(
    tid ? `${tid}:voice-catalog:${qs}:${tick}` : null,
    useCallback((s: AbortSignal) => vs!.catalog(new URLSearchParams(qs), { signal: s }), [vs, qs]),
  );
  const facets = cat.data?.facets;
  return (
    <Panel
      title="Voice catalog"
      icon={<Library size={16} />}
      actions={
        cat.data?.refresh.refreshed_at ? (
          <span className="text-xs text-panel-muted">
            Checked {relativeTime(cat.data.refresh.refreshed_at)}
            {cat.data.refresh.ok === false
              ? ` · last refresh failed (${cat.data.refresh.error_code})`
              : ""}
          </span>
        ) : null
      }
    >
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
        <Input label="Search" value={q} onChange={(e) => setQ(e.target.value)} maxLength={80} />
        <Select
          label="Language"
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...(facets?.languages ?? []).map((l) => ({ value: l, label: ISO_LANGUAGE[l] ?? l })),
          ]}
        />
        <Select
          label="Gender (provider label)"
          value={gender}
          onChange={(e) => setGender(e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...(facets?.genders ?? []).map((g) => ({ value: g, label: g })),
          ]}
        />
        <Select
          label="Accent (provider label)"
          value={accent}
          onChange={(e) => setAccent(e.target.value)}
          options={[
            { value: "", label: "Any" },
            ...(facets?.accents ?? []).map((a) => ({ value: a, label: a })),
          ]}
        />
        <div className="flex items-end pb-1">
          <Checkbox
            label="Favorites only"
            checked={favorites}
            onChange={(e) => setFavorites(e.target.checked)}
          />
        </div>
      </div>
      {cat.error ? (
        <ErrorState
          title="Couldn’t load the catalog"
          description={cat.error}
          onRetry={cat.reload}
        />
      ) : !cat.data ? (
        <Skeleton className="h-48" />
      ) : !cat.data.refresh.configured && cat.data.items.length === 0 ? (
        <EmptyState
          title="No voice provider key"
          description={`${cat.data.refresh.reason} Add it to the server .env (never paste keys into chat), then reload.`}
        />
      ) : cat.data.items.length === 0 ? (
        <EmptyState
          compact
          title="No voices match"
          description={
            cat.data.total ? "Try fewer filters." : "The provider returned no premade voices."
          }
        />
      ) : (
        <>
          {Object.entries(cat.data.providers ?? {})
            .filter(([, st]) => !st.configured)
            .map(([key, st]) => (
              <p key={key} className="mb-2 text-xs text-panel-muted">
                {key === "elevenlabs" ? "ElevenLabs" : key}: {st.reason} Its voices are not listed.
              </p>
            ))}
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label="Voices">
            {cat.data.items.map((v) => (
              <VoiceCard
                key={v.voice_id}
                v={v}
                onFavorite={async () => {
                  await vs!.favorite(v.voice_id, !v.favorite);
                  setTick((x) => x + 1);
                }}
                onUse={can.manage ? () => setCreating(v) : undefined}
              />
            ))}
          </ul>
        </>
      )}
      <p className="mt-3 text-xs text-panel-muted">{cat.data?.policy}</p>
      <CreateProfileDialog
        voice={creating}
        open={creating !== null}
        onClose={() => setCreating(null)}
        onCreated={(id) => router.push(`/voice-studio/profiles/${id}`)}
      />
    </Panel>
  );
}

function VoiceCard({
  v,
  onFavorite,
  onUse,
}: {
  v: CatalogVoice;
  onFavorite: () => Promise<void>;
  onUse?: () => void;
}) {
  const { vs } = useVoiceStudio();
  const labels = Object.entries(v.labels).filter(([k]) => k !== "description");
  return (
    <li className="flex flex-col gap-2 rounded-[var(--radius-md)] border border-panel-border p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{v.name}</p>
          <p className="break-all font-mono text-[11px] text-panel-muted">{v.voice_id}</p>
          {v.provider === "kvl_local" ? (
            <div className="mt-1 flex flex-wrap gap-1">
              <Badge tone="success">Self-hosted · free</Badge>
              <Badge tone={v.commercial ? "success" : "warning"}>
                {v.commercial ? "Commercial use OK" : "Evaluation only"}
              </Badge>
            </div>
          ) : null}
        </div>
        <button
          type="button"
          aria-pressed={v.favorite}
          aria-label={v.favorite ? `Remove ${v.name} from favorites` : `Add ${v.name} to favorites`}
          className="rounded p-1 text-panel-muted hover:text-warning-ink focus-visible:ring-2 focus-visible:ring-primary"
          onClick={() => void onFavorite()}
        >
          <Star size={16} fill={v.favorite ? "currentColor" : "none"} aria-hidden="true" />
        </button>
      </div>
      {v.description || v.labels.description ? (
        <p className="text-xs text-panel-muted">{v.description ?? v.labels.description}</p>
      ) : null}
      <div className="flex flex-wrap gap-1">
        {labels.map(([k, val]) => (
          <Badge key={k}>
            {k.replace("_", " ")}: {val}
          </Badge>
        ))}
        {v.languages.map((l) => (
          <Badge key={`${l.language}-${l.model_id ?? ""}-${l.locale ?? ""}`} tone="info">
            {ISO_LANGUAGE[l.language] ?? l.language}
            {l.locale ? ` (${l.locale})` : ""}
          </Badge>
        ))}
      </div>
      {v.has_sample ? (
        <PreviewPlayer
          label="Play provider sample"
          load={async (signal) => (await vs!.sample(v.voice_id, { signal })).blob()}
          note="Provider’s own sample (studio quality, not phone audio)."
        />
      ) : (
        <p className="text-xs text-panel-muted">
          {v.provider === "kvl_local"
            ? "Self-hosted voice: create a profile and use the free preview to hear it."
            : "The provider has no sample for this voice."}
        </p>
      )}
      {v.licence ? <p className="text-[11px] text-panel-muted">Licence: {v.licence}</p> : null}
      {onUse ? (
        <Button size="sm" variant="secondary" leadingIcon={<Plus size={14} />} onClick={onUse}>
          Create profile with this voice
        </Button>
      ) : null}
    </li>
  );
}

function CreateProfileDialog({
  voice,
  open,
  onClose,
  onCreated,
}: {
  voice: CatalogVoice | null;
  open: boolean;
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const { vs } = useVoiceStudio();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!vs) return;
    setBusy(true);
    setError(null);
    try {
      const p = await vs.create({ name: name.trim() });
      if (voice) {
        const langs = voice.languages.map((l) => l.language);
        await vs.save(p.id, p.draft_revision, {
          ...DEFAULT_PROFILE,
          provider: voice.provider === "kvl_local" ? "kvl_local" : "elevenlabs",
          model:
            voice.provider === "kvl_local"
              ? "piper"
              : String(p.configuration.model ?? DEFAULT_PROFILE.model),
          voice_id: voice.voice_id,
          voice_name: voice.name,
          language:
            langs.includes("hi") && langs.includes("en")
              ? "multi"
              : langs.includes("hi")
                ? "hi"
                : langs.includes("en")
                  ? "en"
                  : "multi",
        });
      }
      onCreated(p.id);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={voice ? `New profile with ${voice.name}` : "New voice profile"}
      description="Starts as a draft. Nothing reaches calls until you validate and publish it."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <Input
          label="Profile name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={80}
          required
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabledReason={name.trim().length < 2 ? "Enter a name (2+ characters)." : undefined}
          >
            Create
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

// ------------------------------------------------------------------ profiles

function Profiles() {
  const { tid, vs, can } = useVoiceStudio();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(false);
  const list = useResource(
    tid ? `${tid}:voice-profiles:${status}` : null,
    useCallback((s: AbortSignal) => vs!.list(status || null, { signal: s }), [vs, status]),
  );
  return (
    <Panel
      title="Voice profiles"
      icon={<UserRound size={16} />}
      actions={
        <div className="flex items-end gap-2">
          <Select
            label="Status"
            hideLabel
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={[
              { value: "", label: "All (not archived)" },
              { value: "draft", label: "Draft" },
              { value: "published", label: "Published" },
              { value: "disabled", label: "Disabled" },
              { value: "archived", label: "Archived" },
            ]}
          />
          <Button
            size="sm"
            leadingIcon={<Plus size={14} />}
            disabledReason={can.manage ? undefined : "Needs the voice studio manage permission."}
            onClick={() => setOpen(true)}
          >
            New profile
          </Button>
        </div>
      }
    >
      {list.error ? (
        <ErrorState title="Couldn’t load profiles" description={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Skeleton className="h-40" />
      ) : (
        <TableShell
          caption="Voice profiles"
          columns={[
            { key: "name", header: "Profile" },
            { key: "voice", header: "Voice", className: "hidden sm:table-cell" },
            { key: "status", header: "Status", width: "w-[7rem]" },
            { key: "live", header: "Live", width: "w-[5rem]", className: "hidden md:table-cell" },
            { key: "updated", header: "Updated", align: "right", width: "w-[7rem]" },
          ]}
          isEmpty={list.data.length === 0}
          empty={
            <EmptyState
              compact
              title="No voice profiles yet"
              description="Pick a voice in the catalog and save its settings as a profile."
            />
          }
        >
          {list.data.map((p) => (
            <tr key={p.id} className="border-b border-panel-border last:border-0">
              <td className="px-2 py-2">
                <Link
                  href={`/voice-studio/profiles/${p.id}`}
                  className="font-medium hover:text-primary-ink"
                >
                  {p.name}
                </Link>
                {p.description ? <p className="text-xs text-panel-muted">{p.description}</p> : null}
              </td>
              <td className="hidden px-2 py-2 text-xs sm:table-cell">
                {p.voice_name || "—"} · {LANGUAGE_LABEL[p.language] ?? p.language}
              </td>
              <td className="px-2 py-2">
                <Badge tone={STATUS_TONE[p.status] ?? "neutral"}>{p.status}</Badge>
              </td>
              <td className="hidden px-2 py-2 tabular md:table-cell">
                {p.published_version_number ? `v${p.published_version_number}` : "—"}
              </td>
              <td className="px-2 py-2 text-right text-xs text-panel-muted">
                {relativeTime(p.updated_at)}
              </td>
            </tr>
          ))}
        </TableShell>
      )}
      <CreateProfileDialog
        voice={null}
        open={open}
        onClose={() => setOpen(false)}
        onCreated={(id) => router.push(`/voice-studio/profiles/${id}`)}
      />
    </Panel>
  );
}

// ------------------------------------------------------------------ provider settings

function ProviderSettings() {
  const { tid, vs, can } = useVoiceStudio();
  const [tick, setTick] = useState(0);
  const list = useResource(
    tid && can.settings ? `${tid}:voice-providers:${tick}` : null,
    useCallback((s: AbortSignal) => vs!.providers({ signal: s }), [vs]),
  );
  if (list.error)
    return (
      <ErrorState title="Couldn’t load providers" description={list.error} onRetry={list.reload} />
    );
  if (!list.data) return <Skeleton className="h-48" />;
  return (
    <div className="flex flex-col gap-4">
      {list.data.map((p) => (
        <ProviderForm key={`${p.key}:${tick}`} p={p} onSaved={() => setTick((x) => x + 1)} />
      ))}
    </div>
  );
}

function ProviderForm({ p, onSaved }: { p: VoiceProvider; onSaved: () => void }) {
  const { vs } = useVoiceStudio();
  const [enabled, setEnabled] = useState(p.enabled);
  const [allowed, setAllowed] = useState<string[]>(p.allowed_models);
  const [def, setDef] = useState(p.default_model ?? "");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const platform = new Set(p.platform_allowed_models);
  async function save() {
    setBusy(true);
    setMsg(null);
    try {
      await vs!.updateProvider(p.key, {
        enabled,
        allowed_models: allowed,
        default_model: def && allowed.includes(def) ? def : (allowed[0] ?? null),
      });
      onSaved();
    } catch (err) {
      setMsg({ tone: "error", text: describeError(err) });
    } finally {
      setBusy(false);
    }
  }
  async function refresh() {
    setMsg(null);
    try {
      const r = await vs!.refreshCatalog();
      setMsg(
        r.ok
          ? { tone: "success", text: `Catalog refreshed: ${r.voice_count} premade voices.` }
          : { tone: "error", text: r.message ?? "Refresh failed." },
      );
    } catch (err) {
      setMsg({ tone: "error", text: describeError(err) });
    }
  }
  return (
    <Panel
      title={`${p.display_name} · workspace settings`}
      icon={<Settings2 size={16} />}
      actions={
        <Button
          size="sm"
          variant="secondary"
          leadingIcon={<RefreshCw size={14} />}
          onClick={() => void refresh()}
          disabledReason={p.configured ? undefined : (p.reason ?? undefined)}
        >
          Refresh catalog
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Toggle label="Enabled for this workspace" checked={enabled} onCheckedChange={setEnabled} />
        <p className="text-xs text-panel-muted">
          Secret: stored on the server as <code>{p.secret_reference}</code> (never shown here).
          {p.configured ? " Set." : " Not set."}
        </p>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">Allowed models</legend>
          {p.models.map((m) => (
            <div key={m.model_key} className="flex flex-col gap-0.5">
              <Checkbox
                label={`${m.display_name} (${m.model_key})`}
                checked={allowed.includes(m.model_key)}
                disabled={!platform.has(m.model_key)}
                onChange={(e) =>
                  setAllowed((xs) =>
                    e.target.checked ? [...xs, m.model_key] : xs.filter((x) => x !== m.model_key),
                  )
                }
              />
              <p className="pl-6 text-xs text-panel-muted">
                Latency: {m.latency_class} · {m.languages.length} languages ·{" "}
                {m.runtime_compatible ? "usable on calls" : "preview only"}
                {platform.has(m.model_key) ? "" : " · not allowed on this platform"}
                {m.notes.length ? ` · ${m.notes.join(" ")}` : ""}
              </p>
            </div>
          ))}
        </fieldset>
        <Select
          label="Default model for new profiles"
          value={def}
          onChange={(e) => setDef(e.target.value)}
          options={allowed.map((k) => ({
            value: k,
            label: p.models.find((m) => m.model_key === k)?.display_name ?? k,
          }))}
        />
        {msg ? <FormAlert tone={msg.tone}>{msg.text}</FormAlert> : null}
        <div>
          <Button loading={busy} onClick={() => void save()}>
            Save settings
          </Button>
        </div>
      </div>
    </Panel>
  );
}
