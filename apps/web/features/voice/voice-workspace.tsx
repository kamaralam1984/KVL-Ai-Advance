"use client";

import {
  Activity,
  Bot,
  CheckCircle2,
  CircleAlert,
  Gauge,
  PhoneCall,
  ShieldCheck,
} from "lucide-react";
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
  Select,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { newIdempotencyKey } from "@/features/telephony/labels";
import { useAgents } from "@/features/agents/use-agents";
import { useKnowledge } from "@/features/knowledge/use-knowledge";
import { DEFAULT_VOICE_KNOBS, VoiceDevice } from "@/features/voice/voice-device";
import { useVoiceStudio } from "@/features/voice-studio/use-voice-studio";
import { useTelephony } from "@/features/telephony/use-telephony";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";
import type { VoiceCheck, VoiceEngine } from "@/lib/api/contracts";

import { COMPONENT_LABEL, LATENCY_LABEL, REASON_LABEL, ms, stateLabel } from "./labels";
import { useVoice } from "./use-voice";

const PAGE_SIZE = 25;

export function VoiceWorkspace() {
  const { tid, voice, can } = useVoice();
  const engine = useResource(
    tid && can.view ? `${tid}:voice-engine` : null,
    useCallback((s: AbortSignal) => voice!.engine({ signal: s }), [voice]),
  );
  if (!can.view) {
    return (
      <EmptyState
        title="The AI voice engine isn't available for your role"
        description="Ask a workspace owner or admin for access to AI call sessions."
      />
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <EnginePanel engine={engine.data} error={engine.error} reload={engine.reload} />
        <DiagnosticsPanel />
      </div>
      <SessionList
        engineReady={engine.data?.ready ?? false}
        engineReason={engine.data?.reason ?? null}
      />
    </div>
  );
}

function EnginePanel({
  engine,
  error,
  reload,
}: {
  engine: VoiceEngine | null;
  error: string | null;
  reload: () => void;
}) {
  const { voice, can } = useVoice();
  const [voiceId, setVoiceId] = useState("");
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<VoiceCheck | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  async function runCheck(e: FormEvent) {
    e.preventDefault();
    if (!voice) return;
    setChecking(true);
    setCheckError(null);
    try {
      setResult(await voice.check(voiceId.trim()));
      reload();
    } catch (err) {
      setCheckError(describeError(err));
    } finally {
      setChecking(false);
    }
  }

  return (
    <Panel title="Engine" icon={<Bot size={16} />}>
      {error ? (
        <ErrorState title="Couldn’t load the engine status" description={error} onRetry={reload} />
      ) : !engine ? (
        <Skeleton className="h-40" />
      ) : (
        <div className="flex flex-col gap-3">
          <p className="flex items-center gap-2 text-sm">
            {engine.ready ? (
              <CheckCircle2 size={16} className="text-success-ink" aria-hidden="true" />
            ) : (
              <CircleAlert size={16} className="text-warning-ink" aria-hidden="true" />
            )}
            {engine.ready
              ? "Provider keys are configured. Run a live check to verify them."
              : (engine.reason ?? "The engine is not ready.")}
          </p>
          <ul className="flex flex-col divide-y divide-panel-border rounded-[var(--radius-md)] border border-panel-border">
            {Object.entries(engine.components).map(([key, c]) => (
              <li
                key={key}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium">{COMPONENT_LABEL[key] ?? key}</p>
                  <p className="font-mono text-xs text-panel-muted">
                    {c.provider} · {c.model}
                  </p>
                  {c.reason ? <p className="text-xs text-warning-ink">{c.reason}</p> : null}
                  {result?.[key] && !result[key].ok ? (
                    <p className="text-xs text-danger-ink">{result[key].message}</p>
                  ) : null}
                </div>
                <Badge tone={c.verified ? "success" : c.configured ? "info" : "warning"}>
                  {c.verified
                    ? "Verified"
                    : c.configured
                      ? "Key set · not verified"
                      : "Not configured"}
                </Badge>
              </li>
            ))}
          </ul>
          {can.configure ? (
            <form className="flex flex-wrap items-end gap-2" onSubmit={runCheck}>
              <div className="min-w-[12rem] flex-1">
                <Input
                  label="Voice ID for the check"
                  hint="An ElevenLabs voice from your account. Nothing is spoken or billed."
                  value={voiceId}
                  onChange={(e) => setVoiceId(e.target.value)}
                  maxLength={64}
                />
              </div>
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                loading={checking}
                leadingIcon={<ShieldCheck size={14} />}
                disabledReason={
                  !engine.ready
                    ? "Add the missing provider keys first."
                    : !voiceId.trim()
                      ? "Enter a voice ID."
                      : undefined
                }
              >
                Run live check
              </Button>
            </form>
          ) : null}
          {checkError ? <FormAlert tone="error">{checkError}</FormAlert> : null}
        </div>
      )}
    </Panel>
  );
}

function DiagnosticsPanel() {
  const { tid, voice } = useVoice();
  const [hours, setHours] = useState(24);
  const diag = useResource(
    tid ? `${tid}:voice-diag:${hours}` : null,
    useCallback((s: AbortSignal) => voice!.diagnostics(hours, { signal: s }), [voice, hours]),
  );
  useVisiblePoll(diag.reload, 30_000);
  const rows = diag.data ? Object.keys(LATENCY_LABEL).filter((k) => diag.data!.latency[k]) : [];
  return (
    <Panel
      title="Latency & health"
      icon={<Gauge size={16} />}
      actions={
        <Select
          label="Window"
          hideLabel
          value={String(hours)}
          onChange={(e) => setHours(Number(e.target.value))}
          options={[
            { value: "1", label: "Last hour" },
            { value: "24", label: "Last 24 hours" },
            { value: "168", label: "Last 7 days" },
          ]}
        />
      }
    >
      {diag.error ? (
        <ErrorState
          title="Couldn’t load diagnostics"
          description={diag.error}
          onRetry={diag.reload}
        />
      ) : !diag.data ? (
        <Skeleton className="h-40" />
      ) : diag.data.sessions === 0 ? (
        <EmptyState
          compact
          title="No AI sessions in this window"
          description="Latency appears here only after real calls are measured."
        />
      ) : (
        <div className="flex flex-col gap-3">
          <p className="text-sm text-panel-muted">
            {diag.data.sessions} session{diag.data.sessions === 1 ? "" : "s"} ·{" "}
            {Object.entries(diag.data.by_reason)
              .map(([r, n]) => `${REASON_LABEL[r] ?? r}: ${n}`)
              .join(" · ") || "no endings yet"}
          </p>
          {rows.length ? (
            <TableShell
              caption="Latency percentiles"
              columns={[
                { key: "metric", header: "Measured step" },
                { key: "n", header: "Samples", align: "right", width: "w-[5rem]" },
                { key: "p50", header: "p50", align: "right", width: "w-[5.5rem]" },
                {
                  key: "p90",
                  header: "p90",
                  align: "right",
                  width: "w-[5.5rem]",
                  className: "hidden sm:table-cell",
                },
                { key: "p95", header: "p95", align: "right", width: "w-[5.5rem]" },
              ]}
            >
              {rows.map((k) => {
                const l = diag.data!.latency[k];
                if (!l) return null;
                return (
                  <tr key={k} className="border-b border-panel-border last:border-0">
                    <td className="px-2 py-2 text-sm">{LATENCY_LABEL[k]}</td>
                    <td className="px-2 py-2 text-right tabular text-panel-muted">{l.count}</td>
                    <td className="px-2 py-2 text-right tabular">{ms(l.p50)}</td>
                    <td className="hidden px-2 py-2 text-right tabular sm:table-cell">
                      {ms(l.p90)}
                    </td>
                    <td className="px-2 py-2 text-right tabular">{ms(l.p95)}</td>
                  </tr>
                );
              })}
            </TableShell>
          ) : null}
          <p className="text-xs text-panel-muted">
            Percentiles need at least 5 measured samples; until then they show “—”.
          </p>
          {Object.keys(diag.data.errors).length ? (
            <p className="text-xs text-warning-ink">
              Errors:{" "}
              {Object.entries(diag.data.errors)
                .map(([k, n]) => `${k.replaceAll("_", " ")} ${n}`)
                .join(" · ")}
            </p>
          ) : null}
        </div>
      )}
    </Panel>
  );
}

function SessionList({
  engineReady,
  engineReason,
}: {
  engineReady: boolean;
  engineReason: string | null;
}) {
  const { tid, voice, can } = useVoice();
  const [state, setState] = useState("");
  const [page, setPage] = useState(1);
  const [dialOpen, setDialOpen] = useState(false);
  const query = useMemo(() => {
    const q = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (state) q.set("state", state);
    return q;
  }, [state, page]);
  const sessions = useResource(
    tid ? `${tid}:voice-sessions:${query.toString()}` : null,
    useCallback((s: AbortSignal) => voice!.sessions(query, { signal: s }), [voice, query]),
  );
  const anyActive = sessions.data?.items.some((x) => x.active) ?? false;
  useVisiblePoll(sessions.reload, anyActive ? 3_000 : 30_000);
  const pages = sessions.data ? Math.max(1, Math.ceil(sessions.data.total / PAGE_SIZE)) : 1;
  const callReason = !can.configure
    ? "AI test calls need the voice configuration permission."
    : !can.placeCalls
      ? "Placing calls requires the call permission."
      : !engineReady
        ? (engineReason ?? "The AI voice engine is not ready.")
        : undefined;

  return (
    <Panel
      title="AI call sessions"
      icon={<Activity size={16} />}
      actions={
        <div className="flex items-end gap-2">
          <Select
            label="State"
            hideLabel
            value={state}
            onChange={(e) => {
              setState(e.target.value);
              setPage(1);
            }}
            options={[
              { value: "", label: "All sessions" },
              { value: "active", label: "Live" },
              { value: "completed", label: "Completed" },
              { value: "failed", label: "Failed" },
            ]}
          />
          <Button
            size="sm"
            leadingIcon={<PhoneCall size={14} />}
            disabledReason={callReason}
            onClick={() => setDialOpen(true)}
          >
            AI test call
          </Button>
        </div>
      }
    >
      {sessions.error ? (
        <ErrorState
          title="Couldn’t load sessions"
          description={sessions.error}
          onRetry={sessions.reload}
        />
      ) : !sessions.data ? (
        <Skeleton className="h-48" />
      ) : (
        <>
          <TableShell
            caption="AI call sessions"
            columns={[
              { key: "state", header: "State", width: "w-[9.5rem]" },
              { key: "reason", header: "Ended because", className: "hidden md:table-cell" },
              { key: "models", header: "Model", className: "hidden lg:table-cell" },
              { key: "dur", header: "Duration", align: "right", width: "w-[5.5rem]" },
              {
                key: "p50",
                header: "Response p50",
                align: "right",
                width: "w-[7rem]",
                className: "hidden sm:table-cell",
              },
              { key: "when", header: "Created", align: "right", width: "w-[7rem]" },
            ]}
            isEmpty={sessions.data.items.length === 0}
            empty={
              <EmptyState
                compact
                title={state ? "No sessions match this filter" : "No AI calls yet"}
                description="Sessions appear here when an AI call is placed."
              />
            }
          >
            {sessions.data.items.map((x) => {
              const st = stateLabel(x.state);
              return (
                <tr key={x.id} className="border-b border-panel-border last:border-0">
                  <td className="px-2 py-2">
                    <Link href={`/voice/sessions/${x.id}`} className="hover:text-primary-ink">
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </Link>
                  </td>
                  <td className="hidden px-2 py-2 text-sm md:table-cell">
                    {x.termination_reason
                      ? (REASON_LABEL[x.termination_reason] ?? x.termination_reason)
                      : "—"}
                  </td>
                  <td className="hidden px-2 py-2 font-mono text-xs text-panel-muted lg:table-cell">
                    {x.llm.split("/")[1]}
                  </td>
                  <td className="px-2 py-2 text-right tabular">
                    {x.duration_s == null
                      ? "—"
                      : `${Math.floor(x.duration_s / 60)}:${String(x.duration_s % 60).padStart(2, "0")}`}
                  </td>
                  <td className="hidden px-2 py-2 text-right tabular sm:table-cell">
                    {ms(x.response_ms_p50)}
                  </td>
                  <td className="px-2 py-2 text-right text-xs text-panel-muted">
                    <Link href={`/voice/sessions/${x.id}`} className="hover:text-primary-ink">
                      {relativeTime(x.created_at)}
                    </Link>
                  </td>
                </tr>
              );
            })}
          </TableShell>
          {pages > 1 ? (
            <div className="mt-3 flex items-center justify-end gap-2 text-sm">
              <Button
                size="sm"
                variant="secondary"
                disabledReason={page <= 1 ? "Already on the first page." : undefined}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </Button>
              <span className="tabular text-panel-muted">
                Page {page} of {pages}
              </span>
              <Button
                size="sm"
                variant="secondary"
                disabledReason={page >= pages ? "Already on the last page." : undefined}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          ) : null}
        </>
      )}
      <TestCallDialog open={dialOpen} onClose={() => setDialOpen(false)} />
    </Panel>
  );
}

function TestCallDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const { voice } = useVoice();
  const { tid, tel } = useTelephony();
  const providers = useResource(
    open && tid ? `${tid}:tel-providers` : null,
    useCallback((s: AbortSignal) => tel!.providers({ signal: s }), [tel]),
  );
  const { tid: kbTid, kb, can: kbCan } = useKnowledge();
  const kbCollections = useResource(
    open && kbTid && kbCan.view ? `${kbTid}:kb-collections:active` : null,
    useCallback((s: AbortSignal) => kb!.collections("active", { signal: s }), [kb]),
  );
  const { tid: agTid, agents, can: agCan } = useAgents();
  const liveAgents = useResource(
    open && agTid && agCan.view ? `${agTid}:agents:published` : null,
    useCallback((s: AbortSignal) => agents!.list("published", { signal: s }), [agents]),
  );
  const { tid: vsTid, vs, can: vsCan } = useVoiceStudio();
  const voiceProfiles = useResource(
    open && vsTid && vsCan.view ? `${vsTid}:voice-bindable` : null,
    useCallback((s: AbortSignal) => vs!.bindable({ signal: s }), [vs]),
  );
  const numbers = useResource(
    open && tid ? `${tid}:tel-numbers` : null,
    useCallback((s: AbortSignal) => tel!.numbers({ signal: s }), [tel]),
  );
  const [form, setForm] = useState({
    providerId: "",
    fromId: "",
    to: "",
    voiceId: "",
    language: "multi" as "multi" | "hi" | "en",
    model: "claude-opus-5-5" as "claude-opus-5-5" | "claude-haiku-5-5",
    disclosure: "Namaste, main ek AI assistant hoon. Is call par aap ek AI se baat kar rahe hain.",
    instructions: "",
    persist: false,
    kbIds: [] as string[],
    agentId: "",
    voiceProfileId: "",
    knobs: DEFAULT_VOICE_KNOBS,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [idemKey, setIdemKey] = useState(newIdempotencyKey);
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) =>
    setForm((f) => ({ ...f, [k]: v }));

  const active = (providers.data ?? []).filter((p) => p.enabled);
  const provider = form.providerId || active[0]?.id || "";
  const usable = (numbers.data ?? []).filter(
    (n) =>
      n.provider_id === provider && n.enabled && n.status === "active" && n.capabilities.outbound,
  );
  const from =
    form.fromId && usable.some((n) => n.id === form.fromId) ? form.fromId : (usable[0]?.id ?? "");
  const reason = !provider
    ? "Connect and activate a telephony provider first."
    : !from
      ? "This provider has no active outbound number."
      : !form.to.trim()
        ? "Enter the number to call."
        : !form.voiceId.trim() && !form.voiceProfileId && !form.agentId
          ? "Choose a voice profile or enter a voice ID."
          : !form.agentId && form.disclosure.trim().length < 10
            ? "The AI disclosure is required."
            : undefined;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!voice || reason) return;
    setBusy(true);
    setError(null);
    try {
      const res = await voice.testCall({
        provider_id: provider,
        from_number_id: from,
        to: form.to.trim(),
        idempotency_key: idemKey,
        voice_id: form.voiceId.trim(),
        language: form.language,
        llm_model: form.model,
        persist_transcripts: form.persist,
        ...(form.voiceProfileId ? { voice_profile_id: form.voiceProfileId } : form.knobs),
        ...(form.agentId
          ? { agent_id: form.agentId }
          : {
              instructions: form.instructions,
              disclosure_text: form.disclosure.trim(),
              kb_collection_ids: form.kbIds,
            }),
      });
      setIdemKey(newIdempotencyKey());
      onClose();
      router.push(
        res.session_id ? `/voice/sessions/${res.session_id}` : `/telephony/calls/${res.call.id}`,
      );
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
      title="AI test call"
      description="Calls a real number through your provider. Consent, do-not-contact and rate limits are checked first."
    >
      <form className="flex flex-col gap-3" onSubmit={submit}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Select
            label="Provider"
            value={provider}
            onChange={(e) => set("providerId", e.target.value)}
            options={
              active.length
                ? active.map((p) => ({ value: p.id, label: p.display_name }))
                : [{ value: "", label: "No active provider" }]
            }
          />
          <Select
            label="Call from"
            value={from}
            onChange={(e) => set("fromId", e.target.value)}
            options={
              usable.length
                ? usable.map((n) => ({ value: n.id, label: n.number ?? n.id }))
                : [{ value: "", label: "No usable number" }]
            }
          />
          <Input
            label="Number to call"
            value={form.to}
            onChange={(e) => set("to", e.target.value)}
            inputMode="tel"
            maxLength={40}
          />
          <Select
            label="Voice profile"
            hint="A published Voice Studio profile. An agent's own pinned voice always wins."
            value={form.voiceProfileId}
            onChange={(e) => set("voiceProfileId", e.target.value)}
            options={[
              { value: "", label: "None (voice ID + knobs)" },
              ...(voiceProfiles.data ?? []).map((b) => ({
                value: b.profile_id,
                label: `${b.name} (v${b.version_number})`,
              })),
            ]}
          />
          {form.voiceProfileId ? null : (
            <Input
              label="Voice ID"
              hint="An ElevenLabs voice. Not needed when the agent has a voice profile."
              value={form.voiceId}
              onChange={(e) => set("voiceId", e.target.value)}
              maxLength={64}
            />
          )}
          <Select
            label="Language"
            value={form.language}
            onChange={(e) => set("language", e.target.value as typeof form.language)}
            options={[
              { value: "multi", label: "Hindi + English (auto)" },
              { value: "hi", label: "Hindi" },
              { value: "en", label: "English" },
            ]}
          />
          <Select
            label="Model"
            value={form.model}
            onChange={(e) => set("model", e.target.value as typeof form.model)}
            options={[
              { value: "claude-opus-5-5", label: "Claude Opus 5.5 (most capable)" },
              { value: "claude-haiku-5-5", label: "Claude Haiku 5.5 (fastest)" },
            ]}
          />
        </div>
        <Select
          label="AI agent"
          hint="A published agent supplies the disclosure, instructions, language and knowledge."
          value={form.agentId}
          onChange={(e) => set("agentId", e.target.value)}
          options={[
            { value: "", label: "None (one-off instructions below)" },
            ...(liveAgents.data ?? []).map((a) => ({
              value: a.id,
              label: `${a.name} (v${a.published_version_number})`,
            })),
          ]}
        />
        {form.agentId ? null : (
          <>
            <Input
              label="AI disclosure (spoken first)"
              value={form.disclosure}
              onChange={(e) => set("disclosure", e.target.value)}
              maxLength={300}
            />
            <div className="flex flex-col gap-1.5">
              <label htmlFor="voice-instructions" className="text-[13px] font-medium">
                Instructions for this call
              </label>
              <textarea
                id="voice-instructions"
                value={form.instructions}
                onChange={(e) => set("instructions", e.target.value)}
                maxLength={4000}
                rows={4}
                placeholder="Who you are calling for, the purpose of the call, facts the AI may use."
                className="w-full rounded-[var(--radius-sm)] border border-panel-border bg-panel-surface p-2.5 text-sm"
              />
            </div>
            {kbCollections.data?.length ? (
              <fieldset className="flex flex-col gap-1.5">
                <legend className="text-[13px] font-medium">Knowledge the AI may cite</legend>
                {kbCollections.data.map((c) => (
                  <Checkbox
                    key={c.id}
                    label={`${c.name} (${c.chunks} passages)`}
                    checked={form.kbIds.includes(c.id)}
                    onChange={(e) =>
                      set(
                        "kbIds",
                        e.target.checked
                          ? [...form.kbIds, c.id]
                          : form.kbIds.filter((x) => x !== c.id),
                      )
                    }
                  />
                ))}
              </fieldset>
            ) : null}
          </>
        )}
        {form.voiceProfileId ? (
          <p className="text-xs text-panel-muted">
            The voice profile supplies speed, stability, similarity, style and volume.
          </p>
        ) : (
          <VoiceDevice value={form.knobs} onChange={(k) => set("knobs", k)} />
        )}
        <Checkbox
          label="Store the transcript (numbers are masked)"
          checked={form.persist}
          onChange={(e) => set("persist", e.target.checked)}
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            loading={busy}
            disabledReason={reason}
            leadingIcon={<PhoneCall size={14} />}
          >
            Place AI call
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
