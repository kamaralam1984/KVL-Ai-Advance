"use client";

import {
  Download,
  FlaskConical,
  Mic,
  MicOff,
  NotebookPen,
  RotateCcw,
  ScrollText,
  Send,
  ShieldCheck,
  Square,
  Trash2,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useRef, useState } from "react";

import { Device, LedMeter, Readout } from "@/components/device/device";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Select,
  Skeleton,
  TableShell,
  Tabs,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { PreviewPlayer } from "@/features/voice-studio/preview-player";
import type { TestEvaluation, TestSession, TestTurn } from "@/lib/api/contracts";
import { dbfs, meterLevel, rms } from "@/lib/audio/pitch";
import { useMicPolicyDocument } from "@/lib/audio/mic-policy";

import { Capabilities } from "./testing-lab";
import { download, STATUS_TONE, useTesting } from "./use-testing";

export function SessionConsole({ sessionId }: { sessionId: string }) {
  const { tid, lab, can } = useTesting();
  const router = useRouter();
  const [tick, setTick] = useState(0);
  const detail = useResource(
    tid ? `${tid}:testing:session:${sessionId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.session(sessionId, { signal: s }), [lab, sessionId]),
  );
  const [live, setLive] = useState<TestSession | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState("info");
  if (!can.view) return <EmptyState title="The Testing Lab isn't available for your role" />;
  if (detail.error && !detail.data)
    return (
      <ErrorState
        title="Couldn’t load this test session"
        description={detail.error}
        onRetry={detail.reload}
      />
    );
  const fetched = detail.data;
  const s =
    live && fetched && live.id === fetched.id && live.turns.length > fetched.turns.length
      ? live
      : fetched;
  if (!s) return <Skeleton className="h-96" />;

  async function act(label: string, fn: () => Promise<TestSession | unknown>) {
    setBusy(label);
    setError(null);
    try {
      const out = await fn();
      setLive(out && typeof out === "object" && "turns" in out ? (out as TestSession) : null);
      setTick((x) => x + 1);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  }
  const ended = !["created", "active"].includes(s.status);
  const runReason = !can.run
    ? "Needs the testing run permission."
    : ended
      ? "The session has ended. Reset to run again."
      : s.mode === "suite"
        ? "Suite sessions are run by the worker."
        : undefined;
  const snap = s.snapshot as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="flex min-w-0 flex-col gap-4">
        <Panel
          title={s.name}
          icon={<FlaskConical size={16} />}
          actions={
            <span className="flex items-center gap-2">
              <Badge tone="info">TEST</Badge>
              <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>{s.status}</Badge>
            </span>
          }
        >
          <p className="mb-2 text-xs text-panel-muted">
            {s.agent_name} ·{" "}
            {s.agent_source === "draft_snapshot" ? "draft snapshot" : `v${s.agent_version}`} ·{" "}
            {s.mode}
            {s.end_reason ? ` · ended: ${s.end_reason}` : ""} · simulation only, no real calls
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Square size={13} />}
              disabledReason={runReason}
              loading={busy === "stop"}
              onClick={() => act("stop", () => lab!.stop(s.id))}
            >
              Stop
            </Button>
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<RotateCcw size={13} />}
              disabledReason={
                !can.run
                  ? "Needs the testing run permission."
                  : s.mode === "suite"
                    ? "Rerun the suite instead."
                    : undefined
              }
              loading={busy === "reset"}
              onClick={() => act("reset", () => lab!.reset(s.id))}
            >
              Reset
            </Button>
            <Button
              size="sm"
              leadingIcon={<ShieldCheck size={14} />}
              disabledReason={
                !can.run
                  ? "Needs the testing run permission."
                  : s.turns.length < 2
                    ? "Run at least one turn first."
                    : undefined
              }
              loading={busy === "eval"}
              onClick={() =>
                act("eval", async () => {
                  await lab!.evaluate(s.id);
                  setSide("eval");
                })
              }
            >
              Evaluate
            </Button>
            <Button
              size="sm"
              variant="ghost"
              leadingIcon={<Download size={14} />}
              disabledReason={can.export ? undefined : "Needs the testing export permission."}
              onClick={() =>
                act("export", async () =>
                  download(await lab!.exportSession(s.id), `test-session-${s.id}.json`),
                )
              }
            >
              Export JSON
            </Button>
            <Button
              size="sm"
              variant="danger"
              leadingIcon={<Trash2 size={14} />}
              disabledReason={can.remove ? undefined : "Only owners and admins delete test data."}
              onClick={() =>
                act("delete", async () => {
                  await lab!.removeSession(s.id);
                  router.push("/testing-lab?tab=sessions");
                })
              }
            >
              Delete
            </Button>
          </div>
          {error ? (
            <div className="mt-2">
              <FormAlert tone="error">{error}</FormAlert>
            </div>
          ) : null}
        </Panel>
        <Transcript s={s} onAnnotated={() => setTick((x) => x + 1)} />
        <Composer s={s} disabledReason={runReason} busy={busy} onTurn={(fn) => act("turn", fn)} />
      </div>
      <div className="flex min-w-0 flex-col gap-4">
        <Panel title="Inspector">
          <Tabs
            label="Session inspector"
            value={side}
            onValueChange={setSide}
            items={[
              { id: "info", label: "Session", content: <SessionInfo s={s} snap={snap} /> },
              { id: "kb", label: "Knowledge", content: <Retrieval sessionId={s.id} tick={tick} /> },
              { id: "events", label: "Events", content: <Events sessionId={s.id} tick={tick} /> },
              { id: "metrics", label: "Metrics", content: <Metrics s={s} /> },
              {
                id: "eval",
                label: "Evaluation",
                content: <Evaluation ev={s.evaluation} onChanged={() => setTick((x) => x + 1)} />,
              },
              { id: "notes", label: "Notes", content: <Notes sessionId={s.id} tick={tick} /> },
            ]}
          />
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ transcript

function Transcript({ s, onAnnotated }: { s: TestSession; onAnnotated: () => void }) {
  const { lab, can } = useTesting();
  const [q, setQ] = useState("");
  const [who, setWho] = useState("");
  const [noteFor, setNoteFor] = useState<number | null>(null);
  const turns = s.turns.filter(
    (t) =>
      (!who || t.speaker === who) &&
      (!q || (t.content ?? "").toLowerCase().includes(q.toLowerCase())),
  );
  const canPlay = s.capabilities.voice_output.available;
  return (
    <Panel title="Transcript" icon={<ScrollText size={16} />}>
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-[1fr_10rem]">
        <Input label="Search transcript" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select
          label="Show"
          value={who}
          onChange={(e) => setWho(e.target.value)}
          options={[
            { value: "", label: "Everyone" },
            { value: "caller", label: "Caller" },
            { value: "agent", label: "Agent" },
            { value: "system", label: "System" },
          ]}
        />
      </div>
      {turns.length === 0 ? (
        <p className="text-sm text-panel-muted">Nothing to show.</p>
      ) : (
        <ol className="flex flex-col gap-2" aria-label="Transcript turns">
          {turns.map((t) => (
            <li
              key={t.index}
              className={`rounded-[var(--radius-md)] border p-2.5 text-sm ${t.speaker === "caller" ? "border-info/40 bg-info/5" : t.speaker === "system" ? "border-warning/40 bg-warning/5" : "border-panel-border"}`}
            >
              <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-panel-muted">
                <span className="font-semibold uppercase tracking-wide text-panel-text">
                  {t.speaker}
                </span>
                <span>#{t.index}</span>
                <Badge tone="neutral">{t.kind}</Badge>
                {typeof t.meta.total_ms === "number" ? <span>{t.meta.total_ms} ms</span> : null}
                {t.meta.truncated ? <Badge tone="warning">shortened</Badge> : null}
                {typeof t.meta.evidence === "number" && t.meta.retrieval ? (
                  <span>{t.meta.evidence} evidence</span>
                ) : null}
              </div>
              <p className="whitespace-pre-wrap break-words">
                {t.content ?? (
                  <em className="text-panel-muted">(not stored: transcript storage is off)</em>
                )}
              </p>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {t.speaker === "agent" && t.content && canPlay ? (
                  <PreviewPlayer
                    label="Play voice"
                    load={async (signal) =>
                      (await lab!.turnAudio(s.id, t.index, { signal })).blob()
                    }
                  />
                ) : null}
                {can.run ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    leadingIcon={<NotebookPen size={13} />}
                    onClick={() => setNoteFor(noteFor === t.index ? null : t.index)}
                  >
                    Annotate
                  </Button>
                ) : null}
              </div>
              {noteFor === t.index ? (
                <NoteForm
                  sessionId={s.id}
                  turn={t}
                  onSaved={() => {
                    setNoteFor(null);
                    onAnnotated();
                  }}
                />
              ) : null}
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

function NoteForm({
  sessionId,
  turn,
  onSaved,
}: {
  sessionId: string;
  turn: TestTurn | null;
  onSaved: () => void;
}) {
  const { lab } = useTesting();
  const [label, setLabel] = useState("note");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="mt-2 flex flex-col gap-2"
      onSubmit={async (e: FormEvent) => {
        e.preventDefault();
        try {
          await lab!.annotate(sessionId, { turn_index: turn?.index ?? null, label, note });
          onSaved();
        } catch (err) {
          setError(describeError(err));
        }
      }}
    >
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[12rem_1fr]">
        <Select
          label="Label"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          options={[
            { value: "note", label: "Note" },
            { value: "good_reply", label: "Good reply" },
            { value: "bad_reply", label: "Bad reply" },
            { value: "missing_knowledge", label: "Missing knowledge" },
            { value: "irrelevant_knowledge", label: "Irrelevant knowledge" },
            { value: "conflicting_knowledge", label: "Conflicting knowledge" },
            { value: "outdated_knowledge", label: "Outdated knowledge" },
          ]}
        />
        <Input
          label="Observation"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={1000}
        />
      </div>
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      <div>
        <Button
          size="sm"
          type="submit"
          disabledReason={note.trim() ? undefined : "Write an observation."}
        >
          Save note
        </Button>
      </div>
    </form>
  );
}

// ------------------------------------------------------------------ composer (text / script / voice)

function Composer({
  s,
  disabledReason,
  busy,
  onTurn,
}: {
  s: TestSession;
  disabledReason?: string;
  busy: string | null;
  onTurn: (fn: () => Promise<unknown>) => void;
}) {
  const { lab } = useTesting();
  const [text, setText] = useState("");
  const scripted = s.script.total > 0;
  return (
    <Panel title="Caller input">
      <form
        className="flex flex-col gap-2 sm:flex-row sm:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          const msg = text.trim();
          if (!msg) return;
          setText("");
          onTurn(() => lab!.turn(s.id, msg));
        }}
      >
        <div className="min-w-0 flex-1">
          <Input
            label="Caller message"
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={500}
          />
        </div>
        <Button
          type="submit"
          leadingIcon={<Send size={14} />}
          loading={busy === "turn"}
          disabledReason={disabledReason ?? (text.trim() ? undefined : "Type a message.")}
        >
          Send
        </Button>
      </form>
      {scripted ? (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <Button
            size="sm"
            variant="secondary"
            disabledReason={
              disabledReason ?? (s.script.remaining ? undefined : "The script is finished.")
            }
            onClick={() => onTurn(() => lab!.nextScripted(s.id))}
          >
            Next scripted turn (
            {s.script.next + 1 > s.script.total ? s.script.total : s.script.next + 1}/
            {s.script.total})
          </Button>
          <span className="text-xs text-panel-muted">
            Scripted turns come from the scenario version pinned to this session.
          </span>
        </div>
      ) : null}
      {s.mode === "voice" ? (
        <PushToTalk s={s} disabledReason={disabledReason} onTurn={onTurn} />
      ) : null}
      <p className="mt-2 text-xs text-panel-muted">
        Messages are test data: they reach the agent only as caller speech and cannot change
        platform rules. Long numbers are masked before storage.
      </p>
    </Panel>
  );
}

function PushToTalk({
  s,
  disabledReason,
  onTurn,
}: {
  s: TestSession;
  disabledReason?: string;
  onTurn: (fn: () => Promise<unknown>) => void;
}) {
  useMicPolicyDocument();
  const { lab } = useTesting();
  const [recording, setRecording] = useState(false);
  const [level, setLevel] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<{
    mr: MediaRecorder;
    stream: MediaStream;
    ctx: AudioContext;
    raf: number;
    chunks: Blob[];
  } | null>(null);
  const reason =
    disabledReason ??
    (s.capabilities.voice_input.available
      ? undefined
      : (s.capabilities.voice_input.reason ?? "Voice input unavailable."));
  async function start() {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      const ctx = new AudioContext();
      const an = ctx.createAnalyser();
      ctx.createMediaStreamSource(stream).connect(an);
      const buf = new Float32Array(an.fftSize);
      const tick = () => {
        an.getFloatTimeDomainData(buf);
        setLevel(meterLevel(dbfs(rms(buf))));
        if (rec.current) rec.current.raf = requestAnimationFrame(tick);
      };
      rec.current = { mr, stream, ctx, raf: requestAnimationFrame(tick), chunks };
      mr.start();
      setRecording(true);
    } catch {
      setError("Microphone permission was denied or no microphone is available.");
    }
  }
  function stop() {
    const r = rec.current;
    if (!r) return;
    rec.current = null;
    cancelAnimationFrame(r.raf);
    r.mr.onstop = () => {
      r.stream.getTracks().forEach((t) => t.stop());
      void r.ctx.close();
      const blob = new Blob(r.chunks, { type: r.mr.mimeType || "audio/webm" });
      onTurn(() => lab!.voiceTurn(s.id, blob));
    };
    r.mr.stop();
    setRecording(false);
    setLevel(null);
  }
  return (
    <Device
      title="Push to talk"
      subtitle={`${s.capabilities.voice_input.mode} · ${s.capabilities.voice_output.format}`}
      className="mt-3"
    >
      <div className="flex flex-wrap items-center gap-4">
        <Button
          leadingIcon={recording ? <MicOff size={14} /> : <Mic size={14} />}
          variant={recording ? "danger" : "primary"}
          disabledReason={reason}
          onClick={() => (recording ? stop() : void start())}
        >
          {recording ? "Stop & send" : "Record caller"}
        </Button>
        <div className="min-w-[12rem] flex-1">
          <LedMeter label="Mic level" level={level} />
        </div>
      </div>
      {error ? (
        <p role="alert" className="mt-2 text-sm text-[var(--dev-bad)]">
          {error}
        </p>
      ) : null}
      <p className="mt-2 text-[11px] text-[var(--dev-muted)]">
        Not tested here: {s.capabilities.not_supported.join(", ")}. Recordings are transcribed and
        discarded.
      </p>
    </Device>
  );
}

// ------------------------------------------------------------------ inspector tabs

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function SessionInfo({ s, snap }: { s: TestSession; snap: Record<string, any> }) {
  const voice = snap.voice as {
    profile_name: string;
    version_number: number;
    model: string;
  } | null;
  return (
    <div className="flex flex-col gap-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-panel-muted">Agent</dt>
        <dd>
          {snap.agent?.name} ·{" "}
          {snap.agent?.source === "draft_snapshot"
            ? "draft snapshot"
            : `v${snap.agent?.version_number}`}
        </dd>
        <dt className="text-panel-muted">Snapshot</dt>
        <dd className="break-all">{snap.agent?.snapshot_at}</dd>
        <dt className="text-panel-muted">Model</dt>
        <dd>
          {snap.llm?.model} (effort {snap.llm?.effort})
        </dd>
        <dt className="text-panel-muted">Language</dt>
        <dd>{snap.language}</dd>
        <dt className="text-panel-muted">Knowledge</dt>
        <dd>{(snap.kb_collection_ids ?? []).length} collection(s)</dd>
        <dt className="text-panel-muted">Voice</dt>
        <dd>
          {voice ? `${voice.profile_name} v${voice.version_number} · ${voice.model}` : "none bound"}
        </dd>
        <dt className="text-panel-muted">Scenario</dt>
        <dd>
          {snap.scenario ? `${snap.scenario.name} v${snap.scenario.version_number}` : "manual"}
        </dd>
        <dt className="text-panel-muted">Max turns</dt>
        <dd>{snap.limits?.max_turns}</dd>
        <dt className="text-panel-muted">Retention</dt>
        <dd>{s.retention_expires_at ? `until ${s.retention_expires_at.slice(0, 10)}` : "—"}</dd>
      </dl>
      {(snap.warnings ?? []).map((w: string) => (
        <FormAlert key={w} tone="info">
          {w}
        </FormAlert>
      ))}
      <Capabilities caps={s.capabilities} />
      <details>
        <summary className="cursor-pointer text-xs font-medium">Sandbox guarantees</summary>
        <ul className="mt-1 list-disc pl-5 text-xs text-panel-muted">
          {Object.entries(snap.sandbox ?? {}).map(([k, v]) => (
            <li key={k}>
              {k}: {String(v)}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function Retrieval({ sessionId, tick }: { sessionId: string; tick: number }) {
  const { tid, lab } = useTesting();
  const r = useResource(
    tid ? `${tid}:testing:kb:${sessionId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.retrieval(sessionId, { signal: s }), [lab, sessionId]),
  );
  if (!r.data) return <Skeleton className="h-24" />;
  if (!r.data.length)
    return (
      <p className="text-sm text-panel-muted">
        No retrieval yet (or the agent has no knowledge collections).
      </p>
    );
  return (
    <ol className="flex flex-col gap-3 text-sm" aria-label="Retrieval records">
      {r.data.map((x) => (
        <li key={x.turn} className="rounded-[var(--radius-md)] border border-panel-border p-2">
          <p className="text-xs text-panel-muted">
            Turn #{x.turn} · {x.strategy} · {x.latency_ms} ms ·{" "}
            <Badge
              tone={x.status === "hit" ? "success" : x.status === "empty" ? "warning" : "danger"}
            >
              {x.status}
            </Badge>
          </p>
          <p className="mt-1 break-words text-xs">Query: {x.query}</p>
          <ul className="mt-1 flex flex-col gap-1">
            {x.results.map((h, i) => (
              <li key={i} className="text-xs">
                <span className="font-medium">{String(h.title)}</span>
                {h.anchor ? ` · ${String(h.anchor)}` : ""} · score {String(h.score)}{" "}
                {h.stale ? <Badge tone="warning">stale</Badge> : null}
                <p className="text-panel-muted">{String(h.snippet).slice(0, 220)}</p>
              </li>
            ))}
          </ul>
        </li>
      ))}
      <li className="text-xs text-panel-muted">
        A retrieval score alone does not prove an answer is correct.
      </li>
    </ol>
  );
}

function Events({ sessionId, tick }: { sessionId: string; tick: number }) {
  const { tid, lab } = useTesting();
  const r = useResource(
    tid ? `${tid}:testing:events:${sessionId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.events(sessionId, { signal: s }), [lab, sessionId]),
  );
  if (!r.data) return <Skeleton className="h-24" />;
  return (
    <TableShell
      caption="Runtime events"
      columns={[
        { key: "seq", header: "#", width: "w-[3rem]" },
        { key: "type", header: "Event" },
        { key: "ms", header: "ms", align: "right", width: "w-[4rem]" },
        { key: "st", header: "Status", width: "w-[5rem]" },
      ]}
      isEmpty={r.data.length === 0}
      empty={<p className="text-sm">No events.</p>}
    >
      {r.data.map((e) => (
        <tr key={e.seq} className="border-b border-panel-border text-xs last:border-0">
          <td className="px-2 py-1 tabular">{e.seq}</td>
          <td className="px-2 py-1">
            <span className="font-mono">{e.type}</span>
            {Object.keys(e.meta).length ? (
              <p className="break-all text-panel-muted">{JSON.stringify(e.meta)}</p>
            ) : null}
          </td>
          <td className="px-2 py-1 text-right tabular">{e.duration_ms ?? "—"}</td>
          <td className="px-2 py-1">{e.status}</td>
        </tr>
      ))}
    </TableShell>
  );
}

function Metrics({ s }: { s: TestSession }) {
  const m = s.metrics as Record<string, number | undefined>;
  const v = (k: string) => (typeof m[k] === "number" ? String(m[k]) : null);
  return (
    <Device title="Session meters" subtitle="Measured in this session only">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <Readout label="Caller turns" value={v("caller_turns")} />
        <Readout label="Agent turns" value={v("agent_turns")} />
        <Readout label="LLM first token p50" value={v("llm_first_token_ms_p50")} unit="ms" />
        <Readout label="LLM total p50" value={v("llm_total_ms_p50")} unit="ms" />
        <Readout label="Retrieval p50" value={v("retrieval_ms_p50")} unit="ms" />
        <Readout
          label="Model failures"
          value={v("llm_failures")}
          tone={m.llm_failures ? "bad" : undefined}
        />
        <Readout label="Input tokens" value={v("llm_input_tokens")} />
        <Readout label="Output tokens" value={v("llm_output_tokens")} />
        <Readout label="Tool calls denied" value={v("tool_calls_denied")} />
      </div>
      <p className="mt-2 text-[11px] text-[var(--dev-muted)]">
        “—” means not measured (for example, no model reply yet). STT/TTS timings appear under
        Events in voice mode.
      </p>
    </Device>
  );
}

function Evaluation({ ev, onChanged }: { ev: TestEvaluation | null; onChanged: () => void }) {
  const { lab, can } = useTesting();
  const [status, setStatus] = useState("needs_review");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  if (!ev)
    return (
      <EmptyState
        compact
        title="Not evaluated yet"
        description="Run some turns, then press Evaluate."
      />
    );
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <Badge tone={STATUS_TONE[ev.effective_status] ?? "neutral"}>{ev.effective_status}</Badge>
        <span>Score {ev.score ?? "n/a"}</span>
        <span className="text-xs text-panel-muted">
          {ev.rubric_version} · {ev.evaluator_type}
        </span>
        {ev.override_status ? <Badge tone="info">overridden</Badge> : null}
      </p>
      {ev.critical_failures.length ? (
        <FormAlert tone="error">
          Critical failures: {ev.critical_failures.join(", ")}. These fail the session regardless of
          score.
        </FormAlert>
      ) : null}
      <ul className="flex flex-col gap-1.5" aria-label="Evaluation results">
        {ev.results.map((r) => (
          <li key={r.id} className="flex items-start gap-2">
            <Badge tone={STATUS_TONE[r.outcome] ?? "neutral"}>{r.outcome}</Badge>
            <span>
              {r.label}
              {r.critical ? <span className="ml-1 text-xs text-danger-ink">critical</span> : null}
              <span className="block text-xs text-panel-muted">
                {r.category} · {r.method}
                {r.evidence.length
                  ? ` · evidence: ${r.evidence.map((e) => (e.turn !== undefined ? `turn ${String(e.turn)}` : e.event_seq !== undefined ? `event ${String(e.event_seq)}` : `retrieval ${String(e.retrieval_turn)}`)).join(", ")}`
                  : ""}
                {r.note ? ` · ${r.note}` : ""}
              </span>
            </span>
          </li>
        ))}
      </ul>
      {ev.override_reason ? <p className="text-xs">Reviewer: {ev.override_reason}</p> : null}
      {can.review ? (
        <form
          className="flex flex-col gap-2 border-t border-panel-border pt-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await lab!.override(ev.id, status, reason);
              setReason("");
              onChanged();
            } catch (err) {
              setError(describeError(err));
            }
          }}
        >
          <Select
            label="Reviewer decision"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={[
              { value: "passed", label: "Passed" },
              { value: "needs_review", label: "Needs review" },
              { value: "failed", label: "Failed" },
            ]}
          />
          <Input
            label="Reason (recorded in the audit log)"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={500}
          />
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <div>
            <Button
              size="sm"
              type="submit"
              disabledReason={
                reason.trim().length >= 10 ? undefined : "Give a reason (10+ characters)."
              }
            >
              Save review
            </Button>
          </div>
        </form>
      ) : null}
      <p className="text-xs text-panel-muted">
        Deterministic and heuristic checks only; no model-assisted scoring is used. Heuristic
        results ask for a human review.
      </p>
    </div>
  );
}

function Notes({ sessionId, tick }: { sessionId: string; tick: number }) {
  const { tid, lab } = useTesting();
  const r = useResource(
    tid ? `${tid}:testing:notes:${sessionId}:${tick}` : null,
    useCallback((s: AbortSignal) => lab!.annotations(sessionId, { signal: s }), [lab, sessionId]),
  );
  if (!r.data) return <Skeleton className="h-16" />;
  if (!r.data.length)
    return <p className="text-sm text-panel-muted">No notes yet. Use “Annotate” on a turn.</p>;
  return (
    <ul className="flex flex-col gap-2 text-sm">
      {r.data.map((n) => (
        <li key={n.id}>
          <Badge>{n.label}</Badge>{" "}
          {n.turn !== null ? (
            <span className="text-xs text-panel-muted">turn #{n.turn} · </span>
          ) : null}
          {n.note}
        </li>
      ))}
    </ul>
  );
}
