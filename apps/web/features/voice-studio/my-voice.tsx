"use client";

import {
  ArrowLeft,
  ArrowRight,
  Circle,
  Download,
  Mic,
  MicOff,
  Play,
  Plus,
  Save,
  ShieldCheck,
  Square,
  Trash2,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Device, DeviceWell, Lamp, LedMeter, Readout } from "@/components/device/device";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Skeleton,
} from "@/components/ui";
import { useAuth } from "@/features/auth/auth-provider";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import { download } from "@/features/testing-lab/use-testing";
import { api } from "@/lib/api/client";
import type { VoiceCloneProject, VoiceCloneRecording } from "@/lib/api/contracts";
import { useMicPolicyDocument } from "@/lib/audio/mic-policy";
import { type MicSession, openMic } from "@/lib/audio/wav-recorder";

/**
 * Own-voice studio (ADR-1103): record YOUR voice to train a self-hosted voice.
 * Consent first (a live statement with a one-time code), then line-by-line recording.
 * Every quality number shown is measured by the server from the uploaded WAV.
 */

export function useMyVoice() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const mv = useMemo(() => (tid ? api.myVoice(tid) : null), [tid]);
  return { tid, mv, can: { view: canTenant("voice_studio.view") } };
}

const ATTESTATION = [
  ["own_voice", "This is my own voice. I am not recording anyone else."],
  ["voluntary", "I am recording voluntarily."],
  [
    "understands_use",
    "I understand a synthetic copy of my voice will be made and used for AI calls by this workspace, which always tell callers they are speaking to an AI.",
  ],
  ["can_revoke", "I can revoke at any time; my recordings are then deleted."],
] as const;

const VERDICT_TONE = { pass: "success", warn: "warning", fail: "danger" } as const;

// ------------------------------------------------------------------ home (list)

export function MyVoiceHome() {
  const { tid, mv, can } = useMyVoice();
  const [tick, setTick] = useState(0);
  const list = useResource(
    tid ? `${tid}:my-voice:${tick}` : null,
    useCallback((s: AbortSignal) => mv!.list({ signal: s }), [mv]),
  );
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!can.view) return <EmptyState title="Voice Studio isn't available for your role" />;
  return (
    <Panel
      title="My voice (self-hosted, free)"
      icon={<Mic size={16} />}
      actions={
        <Button size="sm" leadingIcon={<Plus size={14} />} onClick={() => setOpen(true)}>
          New voice project
        </Button>
      }
    >
      <p className="mb-3 text-sm text-panel-muted">
        Record your own voice (consent first, then the script line by line), download the training
        dataset, and train your voice for free on a cloud GPU. Only you can record or download your
        voice.
      </p>
      {list.error ? (
        <ErrorState description={list.error} onRetry={list.reload} />
      ) : !list.data ? (
        <Skeleton className="h-24" />
      ) : list.data.items.length === 0 ? (
        <EmptyState
          compact
          title="No voice projects yet"
          description="Create one to start recording your voice."
        />
      ) : (
        <ul className="flex flex-col gap-2" aria-label="Voice projects">
          {list.data.items.map((p) => (
            <li
              key={p.id}
              className="flex flex-wrap items-center gap-3 rounded-[var(--radius-md)] border border-panel-border p-3"
            >
              {/* Full page load: the studio page is served with microphone permission. */}
              <a className="font-medium underline" href={`/voice-studio/my-voice/${p.id}`}>
                {p.name}
              </a>
              <Badge
                tone={
                  p.status === "recording" ? "info" : p.status === "revoked" ? "neutral" : "warning"
                }
              >
                {p.status.replace("_", " ")}
              </Badge>
              <span className="text-xs text-panel-muted">
                {p.progress.usable}/{p.progress.total_lines} usable lines ·{" "}
                {p.progress.usable_minutes} min
                {p.is_speaker ? "" : ` · speaker: ${p.consent?.speaker_name ?? "consent pending"}`}
              </span>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="New voice project"
        description="Your own voice only. You will record a consent statement first."
      >
        <div className="flex flex-col gap-3">
          <Input
            label="Project name"
            value={name}
            maxLength={80}
            onChange={(e) => setName(e.target.value)}
          />
          {err ? <FormAlert tone="error">{err}</FormAlert> : null}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              loading={busy}
              disabledReason={name.trim().length >= 2 ? undefined : "Enter a name."}
              onClick={async () => {
                setBusy(true);
                setErr(null);
                try {
                  const p = await mv!.create(name.trim());
                  // Full page load on purpose: the studio document is served with
                  // microphone permission (Permissions-Policy is fixed per document).
                  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
                  window.location.assign(`/voice-studio/my-voice/${p.id}`);
                } catch (e) {
                  setErr(describeError(e));
                  setTick((x) => x + 1);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Create
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

// ------------------------------------------------------------------ mic hook

function useMic() {
  const mic = useRef<MicSession | null>(null);
  const [on, setOn] = useState(false);
  const [level, setLevel] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const raf = useRef<number | null>(null);
  const close = useCallback(() => {
    if (raf.current !== null) cancelAnimationFrame(raf.current);
    mic.current?.close();
    mic.current = null;
    setOn(false);
    setLevel(0);
  }, []);
  useEffect(() => close, [close]);
  async function open() {
    setErr(null);
    try {
      mic.current = await openMic();
      setOn(true);
      const tick = () => {
        if (!mic.current) return;
        setLevel(mic.current.level());
        raf.current = requestAnimationFrame(tick);
      };
      tick();
    } catch (e) {
      setErr(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Microphone permission was denied. Allow it in the browser's site settings."
          : "Could not open the microphone.",
      );
    }
  }
  return { mic, on, level, err, open, close };
}

function useTake(mic: React.RefObject<MicSession | null>) {
  const [rec, setRec] = useState(false);
  const [started, setStarted] = useState(0);
  const [now, setNow] = useState(0);
  const [take, setTake] = useState<{ wav: Blob; url: string; seconds: number } | null>(null);
  useEffect(() => {
    if (!rec) return;
    const id = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(id);
  }, [rec]);
  useEffect(
    () => () => {
      if (take) URL.revokeObjectURL(take.url);
    },
    [take],
  );
  return {
    rec,
    elapsed: rec ? (now - started) / 1000 : 0,
    take,
    clear: () => setTake(null),
    start() {
      if (!mic.current) return;
      setTake(null);
      mic.current.start();
      setStarted(Date.now());
      setNow(Date.now());
      setRec(true);
    },
    async stop() {
      if (!mic.current) return;
      setRec(false);
      const r = await mic.current.stop();
      setTake({ ...r, url: URL.createObjectURL(r.wav) });
    },
  };
}

// ------------------------------------------------------------------ studio page

export function MyVoiceStudio({ projectId }: { projectId: string }) {
  useMicPolicyDocument();
  const { tid, mv } = useMyVoice();
  const [tick, setTick] = useState(0);
  const proj = useResource(
    tid ? `${tid}:my-voice:${projectId}:${tick}` : null,
    useCallback((s: AbortSignal) => mv!.get(projectId, { signal: s }), [mv, projectId]),
  );
  if (proj.error && !proj.data)
    return <ErrorState description={proj.error} onRetry={proj.reload} />;
  if (!proj.data) return <Skeleton className="h-96" />;
  const p = proj.data;
  if (!p.is_speaker)
    return (
      <Panel title={p.name}>
        <p className="text-sm">
          This is {p.consent?.speaker_name ?? "another person"}&apos;s voice. Only they can record
          or download it. Progress: {p.progress.usable} usable lines ({p.progress.usable_minutes}{" "}
          min).
        </p>
        <RevokeButton project={p} onDone={() => setTick((x) => x + 1)} />
      </Panel>
    );
  if (p.status === "revoked")
    return (
      <EmptyState
        title="This voice project was revoked"
        description={`Revoked ${p.revoked_at ? relativeTime(p.revoked_at) : ""}. All recordings were deleted.`}
      />
    );
  return p.status === "consent_pending" ? (
    <ConsentStep project={p} onDone={() => setTick((x) => x + 1)} />
  ) : (
    <RecordingStudio
      project={p}
      onChanged={(next) => proj.setData(next)}
      reload={() => setTick((x) => x + 1)}
    />
  );
}

function MicBar({ m }: { m: ReturnType<typeof useMic> }) {
  return (
    <div className="flex flex-wrap items-end gap-3">
      {m.on ? (
        <Button size="sm" variant="secondary" leadingIcon={<MicOff size={14} />} onClick={m.close}>
          Close microphone
        </Button>
      ) : (
        <Button size="sm" leadingIcon={<Mic size={14} />} onClick={() => void m.open()}>
          Open microphone
        </Button>
      )}
      <div className="min-w-48 flex-1">
        <LedMeter
          label="Input"
          level={m.on ? m.level : null}
          valueText={
            m.on
              ? `${m.level > 0 ? (20 * Math.log10(m.level)).toFixed(0) : "-∞"} dBFS peak`
              : undefined
          }
        />
      </div>
      {m.err ? <p className="text-[11px] text-[var(--dev-bad)]">{m.err}</p> : null}
    </div>
  );
}

function ConsentStep({ project, onDone }: { project: VoiceCloneProject; onDone: () => void }) {
  const { mv } = useMyVoice();
  const m = useMic();
  const take = useTake(m.mic);
  const [name, setName] = useState("");
  const [statement, setStatement] = useState<string | null>(null);
  const [attest, setAttest] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const allAttested = ATTESTATION.every(([k]) => attest[k]);
  return (
    <Device
      title="Consent"
      subtitle={`${project.name} · step 1 of 2 · recorded once, kept as an immutable record`}
      status={<Lamp on={take.rec} label="Rec" tone="bad" />}
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-[10px] font-semibold tracking-[0.16em] uppercase">
            Your full name
            <input
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
              className="h-8 w-64 rounded-[6px] border border-[var(--dev-border)] bg-[var(--dev-face)] px-2 text-sm tracking-normal text-[var(--dev-text)] normal-case"
            />
          </label>
          <Button
            size="sm"
            variant="secondary"
            disabledReason={name.trim().length >= 2 ? undefined : "Enter your name."}
            onClick={async () => {
              try {
                setStatement((await mv!.statement(project.id, name.trim())).statement);
              } catch (e) {
                setErr(describeError(e));
              }
            }}
          >
            Show my consent statement
          </Button>
        </div>
        {statement ? (
          <DeviceWell className="p-4">
            <p className="text-[10px] font-semibold tracking-[0.16em] text-[var(--dev-muted)] uppercase">
              Read this aloud, clearly
            </p>
            <p lang="hi" className="mt-2 text-lg leading-relaxed text-[var(--dev-text)]">
              {statement}
            </p>
          </DeviceWell>
        ) : null}
        <MicBar m={m} />
        <div className="flex flex-wrap items-center gap-2">
          {take.rec ? (
            <Button
              size="sm"
              variant="danger"
              leadingIcon={<Square size={14} />}
              onClick={() => void take.stop()}
            >
              Stop ({take.elapsed.toFixed(1)} s)
            </Button>
          ) : (
            <Button
              size="sm"
              variant="secondary"
              leadingIcon={<Circle size={14} className="fill-current text-red-500" />}
              disabledReason={
                !m.on
                  ? "Open the microphone first."
                  : !statement
                    ? "Show your consent statement first."
                    : undefined
              }
              onClick={take.start}
            >
              Record consent
            </Button>
          )}
          {take.take ? (
            <>
              <audio
                controls
                src={take.take.url}
                className="h-8"
                aria-label="Play your consent recording"
              />
              <span className="text-xs text-[var(--dev-muted)]">
                {take.take.seconds.toFixed(1)} s
              </span>
            </>
          ) : null}
        </div>
        <fieldset className="flex flex-col gap-2 text-sm">
          <legend className="mb-1 text-[10px] font-semibold tracking-[0.16em] uppercase">
            I confirm
          </legend>
          {ATTESTATION.map(([k, label]) => (
            // Device-skinned checkbox: the shared Checkbox uses panel colours, which are
            // unreadable on the dark device face.
            <label
              key={k}
              className="flex cursor-pointer items-start gap-2 text-sm text-[var(--dev-text)]"
            >
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--dev-gold)]"
                checked={!!attest[k]}
                onChange={(e) => setAttest((a) => ({ ...a, [k]: e.target.checked }))}
              />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
        {err ? <FormAlert tone="error">{err}</FormAlert> : null}
        <div>
          <Button
            leadingIcon={<ShieldCheck size={14} />}
            loading={busy}
            disabledReason={
              !take.take
                ? "Record the statement first."
                : !allAttested
                  ? "Confirm every statement."
                  : undefined
            }
            onClick={async () => {
              if (!take.take) return;
              setBusy(true);
              setErr(null);
              try {
                await mv!.consent(project.id, take.take.wav, name.trim(), attest);
                m.close();
                onDone();
              } catch (e) {
                setErr(describeError(e));
              } finally {
                setBusy(false);
              }
            }}
          >
            Save consent and continue
          </Button>
        </div>
      </div>
    </Device>
  );
}

function Metrics({ r }: { r: VoiceCloneRecording }) {
  const t = (bad: boolean, warn: boolean) =>
    (bad ? "bad" : warn ? "warn" : "ok") as "ok" | "warn" | "bad";
  return (
    <div className="flex flex-col gap-2">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Readout label="Length" value={(r.duration_ms / 1000).toFixed(1)} unit="s" />
        <Readout
          label="Peak"
          value={r.peak_dbfs.toFixed(1)}
          unit="dBFS"
          tone={t(r.peak_dbfs > -0.3, r.peak_dbfs > -3)}
        />
        <Readout
          label="Level"
          value={r.rms_dbfs.toFixed(0)}
          unit="dBFS"
          tone={t(r.rms_dbfs < -40, r.rms_dbfs < -30 || r.rms_dbfs > -10)}
        />
        <Readout
          label="Noise"
          value={r.noise_dbfs.toFixed(0)}
          unit="dBFS"
          tone={t(r.noise_dbfs > -45, r.noise_dbfs > -55)}
        />
        <Readout
          label="SNR"
          value={r.snr_db.toFixed(0)}
          unit="dB"
          tone={t(r.snr_db < 20, r.snr_db < 30)}
        />
      </div>
      <p className="text-xs" role="status">
        <Badge tone={VERDICT_TONE[r.verdict]}>{r.verdict}</Badge>{" "}
        {r.issues.length ? r.issues.join(" ") : "Clean take."}{" "}
        {r.attempts > 1 ? `(take ${r.attempts})` : ""}
      </p>
    </div>
  );
}

function RecordingStudio({
  project,
  onChanged,
  reload,
}: {
  project: VoiceCloneProject;
  onChanged: (p: VoiceCloneProject) => void;
  reload: () => void;
}) {
  const { mv } = useMyVoice();
  const m = useMic();
  const take = useTake(m.mic);
  const lines = project.lines ?? [];
  const firstOpen = Math.max(
    0,
    lines.findIndex((l) => !l.recording || l.recording.verdict === "fail"),
  );
  const [idx, setIdx] = useState(firstOpen);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [savedUrl, setSavedUrl] = useState<string | null>(null);
  const line = lines[idx];
  const pr = project.progress;

  const go = useCallback(
    (to: number) => {
      take.clear();
      setErr(null);
      setSavedUrl((u) => {
        if (u) URL.revokeObjectURL(u);
        return null;
      });
      setIdx(Math.min(lines.length - 1, Math.max(0, to)));
    },
    [lines.length, take],
  );
  const nextOpen = () => {
    const n = lines.findIndex(
      (l, i) => i > idx && (!l.recording || l.recording.verdict === "fail"),
    );
    go(n === -1 ? idx + 1 : n);
  };

  async function save() {
    if (!take.take || !line) return;
    setBusy("save");
    setErr(null);
    try {
      const res = await mv!.saveLine(project.id, line.id, take.take.wav);
      onChanged({
        ...project,
        progress: res.progress,
        lines: lines.map((l) => (l.id === line.id ? { ...l, recording: res.recording } : l)),
      });
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  // Keyboard: R = record/stop, Enter = save, arrows = previous/next line.
  const keys = useRef({ take, save, go, idx, on: m.on });
  useEffect(() => {
    keys.current = { take, save, go, idx, on: m.on };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable))
        return;
      const k = keys.current;
      if (e.key === "r" || e.key === "R") {
        if (!k.on) return;
        e.preventDefault();
        if (k.take.rec) void k.take.stop();
        else k.take.start();
      } else if (e.key === "Enter" && k.take.take && !k.take.rec) {
        e.preventDefault();
        void k.save();
      } else if (e.key === "ArrowRight") k.go(k.idx + 1);
      else if (e.key === "ArrowLeft") k.go(k.idx - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (!line) return null;
  const rec = line.recording;
  return (
    <div className="flex flex-col gap-4">
      <Device
        title="Recording studio"
        subtitle={`${project.name} · line ${idx + 1} of ${lines.length} · 22.05 kHz lossless WAV`}
        status={
          <div className="flex gap-3">
            <Lamp on={m.on} label="Mic" />
            <Lamp on={take.rec} label="Rec" tone="bad" />
          </div>
        }
      >
        <MicBar m={m} />
        <DeviceWell className="mt-4 p-5">
          <p className="text-[10px] font-semibold tracking-[0.16em] text-[var(--dev-muted)] uppercase">
            {line.id} · read naturally, like on a call
          </p>
          <p lang="hi" className="mt-2 text-2xl leading-relaxed text-[var(--dev-text)]">
            {line.text}
          </p>
        </DeviceWell>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="ghost"
            tone="shell"
            leadingIcon={<ArrowLeft size={14} />}
            onClick={() => go(idx - 1)}
            disabledReason={idx === 0 ? "First line." : undefined}
          >
            Previous
          </Button>
          {take.rec ? (
            <Button
              size="sm"
              variant="danger"
              leadingIcon={<Square size={14} />}
              onClick={() => void take.stop()}
            >
              Stop ({take.elapsed.toFixed(1)} s)
            </Button>
          ) : (
            <Button
              size="sm"
              leadingIcon={<Circle size={14} className="fill-current" />}
              disabledReason={m.on ? undefined : "Open the microphone first."}
              onClick={take.start}
            >
              {rec ? "Retake" : "Record"}
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            leadingIcon={<Save size={14} />}
            loading={busy === "save"}
            disabledReason={take.take ? undefined : "Record a take first."}
            onClick={() => void save()}
          >
            Save take
          </Button>
          <Button
            size="sm"
            variant="ghost"
            tone="shell"
            leadingIcon={<ArrowRight size={14} />}
            onClick={nextOpen}
          >
            Next unrecorded
          </Button>
          <span className="text-[11px] text-[var(--dev-muted)]">
            Keys: R record/stop · Enter save · ← → move
          </span>
        </div>
        {take.take ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <audio controls src={take.take.url} className="h-8" aria-label="Play this take" />
            <span className="text-xs text-[var(--dev-muted)]">
              {take.take.seconds.toFixed(1)} s · not saved yet
            </span>
          </div>
        ) : null}
        {rec ? (
          <div className="mt-4">
            <Metrics r={rec} />
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="ghost"
                tone="shell"
                leadingIcon={<Play size={14} />}
                onClick={async () => {
                  const res = await mv!.lineAudio(project.id, line.id);
                  setSavedUrl(URL.createObjectURL(await res.blob()));
                }}
              >
                Load saved take
              </Button>
              {savedUrl ? (
                <audio
                  controls
                  autoPlay
                  src={savedUrl}
                  className="h-8"
                  aria-label="Play saved take"
                />
              ) : null}
              <Button
                size="sm"
                variant="ghost"
                tone="shell"
                leadingIcon={<Trash2 size={14} />}
                onClick={async () => {
                  await mv!.deleteLine(project.id, line.id);
                  reload();
                }}
              >
                Delete take
              </Button>
            </div>
          </div>
        ) : null}
        {err ? (
          <div className="mt-3">
            <FormAlert tone="error">{err}</FormAlert>
          </div>
        ) : null}
      </Device>

      <Panel title="Progress & dataset">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Usable lines" value={`${pr.usable} / ${pr.total_lines}`} />
          <Stat label="Usable audio" value={`${pr.usable_minutes} min`} />
          <Stat label="Need retake" value={String(pr.failed)} />
          <Stat
            label="Ready to train"
            value={pr.ready_for_training ? "Yes" : `${pr.min_lines_for_training} lines needed`}
          />
        </div>
        <div className="mt-3">
          <LedMeter
            label="Toward training minimum"
            level={Math.min(1, pr.usable / pr.min_lines_for_training)}
            valueText={`${pr.usable} / ${pr.min_lines_for_training}`}
          />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button
            leadingIcon={<Download size={14} />}
            loading={busy === "export"}
            disabledReason={pr.usable >= 20 ? undefined : "Record at least 20 usable lines."}
            onClick={async () => {
              setBusy("export");
              setErr(null);
              try {
                const res = await mv!.dataset(project.id);
                await download(res, `kvl-voice-dataset-${project.id.slice(0, 8)}.zip`);
              } catch (e) {
                setErr(describeError(e));
              } finally {
                setBusy(null);
              }
            }}
          >
            Download training dataset
          </Button>
          <span className="text-xs text-panel-muted">
            Piper/LJSpeech format (wavs + metadata.csv + consent.json).{" "}
            {pr.ready_for_training ? "" : "More lines = a more natural voice."}
          </span>
        </div>
        <details className="mt-4">
          <summary className="cursor-pointer text-sm font-medium">All lines</summary>
          <ol
            className="mt-2 flex max-h-72 flex-col gap-1 overflow-auto text-sm"
            aria-label="Script lines"
          >
            {lines.map((l, i) => (
              <li key={l.id}>
                <button
                  type="button"
                  className="flex w-full items-center gap-2 text-left hover:underline"
                  onClick={() => go(i)}
                >
                  <Badge tone={l.recording ? VERDICT_TONE[l.recording.verdict] : "neutral"}>
                    {l.recording ? l.recording.verdict : "—"}
                  </Badge>
                  <span lang="hi" className="truncate">
                    {l.text}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </details>
      </Panel>

      <TrainPanel project={project} onChanged={onChanged} />

      <Panel title="Recording tips">
        <ul className="list-disc pl-5 text-sm text-panel-muted">
          <li>
            Quiet room, no fan or AC noise; soft furnishings help. Keep the same room and mic for
            every line.
          </li>
          <li>15–20 cm from the mic, slightly off-axis. Keep the peak below the red LEDs.</li>
          <li>
            Speak naturally, the way you talk on a call; steady pace and tone across sessions.
          </li>
          <li>Short pause before and after each line. Retake anything with a stumble or noise.</li>
        </ul>
        <div className="mt-3">
          <RevokeButton project={project} onDone={reload} />
        </div>
      </Panel>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[var(--radius-sm)] border border-panel-border px-3 py-2">
      <div className="text-xs text-panel-muted">{label}</div>
      <div className="text-lg font-semibold tabular-nums">{value}</div>
    </div>
  );
}

function RevokeButton({ project, onDone }: { project: VoiceCloneProject; onDone: () => void }) {
  const { mv } = useMyVoice();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <>
      <Button
        size="sm"
        variant="danger"
        leadingIcon={<Trash2 size={14} />}
        onClick={() => setOpen(true)}
      >
        Revoke & delete recordings
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Revoke this voice?"
        description="All recordings are deleted now. The consent record stays as an audit entry (its audio is deleted). This cannot be undone."
      >
        {err ? <FormAlert tone="error">{err}</FormAlert> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Keep
          </Button>
          <Button
            variant="danger"
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await mv!.revoke(project.id, null);
                setOpen(false);
                onDone();
              } catch (e) {
                setErr(describeError(e));
              } finally {
                setBusy(false);
              }
            }}
          >
            Revoke
          </Button>
        </div>
      </Dialog>
    </>
  );
}

// ------------------------------------------------------------------ step 3: train + install

function TrainPanel({
  project,
  onChanged,
}: {
  project: VoiceCloneProject;
  onChanged: (p: VoiceCloneProject) => void;
}) {
  const { mv, tid } = useMyVoice();
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const m = project.model;
  return (
    <Panel title="3 · Train & install your voice (free GPU)">
      <ol className="list-decimal pl-5 text-sm">
        <li>
          Download the training dataset above, and the{" "}
          <a className="underline" href="/training/kvl_piper_train.ipynb" download>
            KVL training notebook
          </a>{" "}
          (or the{" "}
          <a className="underline" href="/training/kvl_train.py" download>
            trainer script
          </a>{" "}
          for your own GPU).
        </li>
        <li>
          On <span className="font-medium">Kaggle</span> (free GPU, ~30 h/week) or Google Colab:
          import the notebook, enable a GPU, upload the dataset zip, and run all. It fine-tunes
          Piper and stops before the 12 h session limit.
        </li>
        <li>
          Upload the resulting <code>kvl-voice-model-*.zip</code> here. It is installed on your own
          server and only this workspace can use it.
        </li>
      </ol>
      <p className="mt-2 text-xs text-panel-muted">
        Default base: LJSpeech (public-domain data) — your voice may be used for real calls.
        Training from the Hindi &quot;rohan&quot; base sounds more Hindi from the start but stays
        evaluation-only (non-commercial base). The model must come from this project&apos;s
        consented dataset: other models are refused.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium">Trained voice model (.zip)</span>
          <input
            type="file"
            accept=".zip,application/zip"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm"
          />
        </label>
        <Button
          loading={busy === "upload"}
          disabledReason={file ? undefined : "Choose the model zip first."}
          onClick={async () => {
            if (!file) return;
            setBusy("upload");
            setErr(null);
            try {
              onChanged(await mv!.uploadModel(project.id, file));
            } catch (e) {
              setErr(describeError(e));
            } finally {
              setBusy(null);
            }
          }}
        >
          Install my voice
        </Button>
      </div>
      {err ? (
        <div className="mt-3">
          <FormAlert tone="error">{err}</FormAlert>
        </div>
      ) : null}
      {m ? (
        <div
          className="mt-4 rounded-[var(--radius-md)] border border-panel-border p-3"
          role="status"
        >
          <p className="text-sm font-medium">
            Your voice is installed{" "}
            <Badge tone={m.commercial ? "success" : "warning"}>
              {m.commercial ? "Real calls OK" : "Evaluation only"}
            </Badge>
          </p>
          <p className="mt-1 text-xs text-panel-muted">
            Voice id <code>{m.voice_id}</code> · base {m.base ?? "—"} · trained to epoch{" "}
            {m.epoch ?? "—"} on {m.audio_minutes ?? "—"} min · {m.licence}
          </p>
          <div className="mt-2">
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "profile"}
              onClick={async () => {
                if (!tid) return;
                setBusy("profile");
                setErr(null);
                try {
                  const vs = api.voiceStudio(tid);
                  const prof = await vs.create({ name: `${project.name} (my voice)`.slice(0, 80) });
                  await vs.save(prof.id, prof.draft_revision, {
                    schema_version: 1,
                    provider: "kvl_local",
                    model: "piper",
                    voice_id: m.voice_id,
                    voice_name: `${project.name} (my voice)`.slice(0, 120),
                    language: "hi",
                    settings: { speed: 1, stability: 0.5, similarity_boost: 0.75, style: 0 },
                    gain_db: 0,
                    output: {
                      format: "ulaw_8000",
                      transport: "twilio_media_streams",
                      streaming: true,
                    },
                    preview_text: "",
                  });
                  router.push(`/voice-studio/profiles/${prof.id}`);
                } catch (e) {
                  setErr(describeError(e));
                } finally {
                  setBusy(null);
                }
              }}
            >
              Create a voice profile with my voice
            </Button>
          </div>
        </div>
      ) : null}
    </Panel>
  );
}
