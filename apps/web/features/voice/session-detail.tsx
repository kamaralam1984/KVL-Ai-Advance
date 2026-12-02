"use client";

import { Gauge, History, MessageSquareText, PhoneOff } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Panel,
  Skeleton,
  TableShell,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";
import { formatDateTime } from "@/lib/utilities/format";

import { LATENCY_LABEL, REASON_LABEL, ms, stateLabel } from "./labels";
import { useVoice } from "./use-voice";

const EVENT_LABEL: Record<string, string> = {
  "session.created": "Session created",
  "stream.connected": "Provider connected",
  "stream.started": "Audio stream started",
  "stream.ended": "Audio stream ended",
  "policy.opt_out": "Caller opted out",
  "session.ended": "Session ended",
};

export function SessionDetail({ sessionId }: { sessionId: string }) {
  const { tid, voice, can } = useVoice();
  const detail = useResource(
    tid && can.view ? `${tid}:voice-session:${sessionId}` : null,
    useCallback((s: AbortSignal) => voice!.session(sessionId, { signal: s }), [voice, sessionId]),
  );
  const live = detail.data?.session.active ?? false;
  useVisiblePoll(detail.reload, live ? 2_000 : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!can.view) {
    return (
      <EmptyState
        title="You can’t view AI sessions"
        description="Ask a workspace admin for access."
      />
    );
  }
  if (detail.error && !detail.data) {
    return (
      <ErrorState
        title="Couldn’t load this session"
        description={detail.error}
        onRetry={detail.reload}
      />
    );
  }
  if (!detail.data) return <Skeleton className="h-96" />;
  const { session: s, events, latency, counters, transcript, transcript_stored } = detail.data;
  const st = stateLabel(s.state);

  async function terminate() {
    if (!voice) return;
    setBusy(true);
    setError(null);
    try {
      await voice.terminate(s.id);
      detail.reload();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  const latencyKeys = Object.keys(LATENCY_LABEL).filter((k) => latency[k]);
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <div className="flex flex-col gap-4">
        <Panel
          title="Session"
          icon={<History size={16} />}
          actions={
            live ? (
              <Button
                size="sm"
                variant="danger"
                leadingIcon={<PhoneOff size={14} />}
                loading={busy}
                disabledReason={
                  can.manage ? undefined : "Ending AI calls needs the manage permission."
                }
                onClick={terminate}
              >
                End call
              </Button>
            ) : null
          }
        >
          <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-panel-muted">State</dt>
              <dd>
                <Badge tone={st.tone}>{st.label}</Badge>
                {live ? (
                  <span className="ml-2 text-xs text-panel-muted">Live · updates every 2 s</span>
                ) : null}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Ended because</dt>
              <dd>
                {s.termination_reason
                  ? (REASON_LABEL[s.termination_reason] ?? s.termination_reason)
                  : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Started</dt>
              <dd>{s.started_at ? formatDateTime(s.started_at) : "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-panel-muted">Duration</dt>
              <dd className="tabular">{s.duration_s == null ? "—" : `${s.duration_s} s`}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-xs text-panel-muted">Providers</dt>
              <dd className="font-mono text-xs">
                {s.stt} · {s.llm} · {s.tts}
              </dd>
            </div>
            {s.call_id ? (
              <div className="sm:col-span-2">
                <dt className="text-xs text-panel-muted">Call</dt>
                <dd>
                  <Link
                    href={`/telephony/calls/${s.call_id}`}
                    className="underline hover:text-primary-ink"
                  >
                    View the telephony call
                  </Link>
                </dd>
              </div>
            ) : null}
          </dl>
          {s.error ? <FormAlert tone="error">{s.error}</FormAlert> : null}
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        </Panel>

        <Panel title="Timeline" icon={<History size={16} />}>
          {events.length === 0 ? (
            <EmptyState compact title="No events yet" />
          ) : (
            <ol
              className="flex flex-col gap-1.5 border-l border-panel-border pl-3"
              aria-label="Session timeline"
            >
              {events.map((e) => (
                <li key={e.seq} className="text-sm">
                  <span className="font-mono text-xs tabular text-panel-muted">
                    {new Date(e.at).toLocaleTimeString()}
                  </span>{" "}
                  {EVENT_LABEL[e.event_type] ?? e.event_type}
                  {typeof e.details.reason === "string" ? (
                    <span className="text-panel-muted">
                      {" "}
                      · {REASON_LABEL[e.details.reason] ?? e.details.reason}
                    </span>
                  ) : null}
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>

      <div className="flex flex-col gap-4">
        <Panel title="Measured latency" icon={<Gauge size={16} />}>
          {latencyKeys.length === 0 ? (
            <EmptyState
              compact
              title="No measurements"
              description="Latency is recorded when the call has turns."
            />
          ) : (
            <TableShell
              caption="Session latency"
              columns={[
                { key: "m", header: "Step" },
                { key: "n", header: "n", align: "right", width: "w-[3rem]" },
                { key: "p50", header: "p50", align: "right", width: "w-[5.5rem]" },
                { key: "max", header: "Max", align: "right", width: "w-[5.5rem]" },
              ]}
            >
              {latencyKeys.map((k) => {
                const l = latency[k];
                if (!l) return null;
                return (
                  <tr key={k} className="border-b border-panel-border last:border-0">
                    <td className="px-2 py-2 text-sm">{LATENCY_LABEL[k]}</td>
                    <td className="px-2 py-2 text-right tabular text-panel-muted">{l.count}</td>
                    <td className="px-2 py-2 text-right tabular">{ms(l.p50)}</td>
                    <td className="px-2 py-2 text-right tabular">{ms(l.max)}</td>
                  </tr>
                );
              })}
            </TableShell>
          )}
          {Object.keys(counters).length ? (
            <p className="mt-3 text-xs text-panel-muted">
              {Object.entries(counters)
                .filter(([, v]) => typeof v === "number" && v > 0)
                .map(([k, v]) => `${k.replaceAll("_", " ")}: ${String(v)}`)
                .join(" · ")}
            </p>
          ) : null}
        </Panel>

        <Panel title="Transcript" icon={<MessageSquareText size={16} />}>
          {transcript === null ? (
            <EmptyState
              compact
              title="Transcript hidden"
              description="Reading transcripts needs the transcript permission."
            />
          ) : !transcript_stored ? (
            <EmptyState
              compact
              title="Not stored"
              description="This call’s policy did not keep a transcript."
            />
          ) : transcript.length === 0 ? (
            <EmptyState compact title="No turns stored" />
          ) : (
            <ol className="flex flex-col gap-2" aria-label="Transcript">
              {transcript.map((t) => (
                <li key={t.seq} className="text-sm">
                  <span className="text-xs font-medium uppercase text-panel-muted">
                    {t.speaker === "ai" ? "AI" : "Caller"}
                  </span>
                  <p>
                    {t.text}
                    {t.interrupted ? (
                      <span className="text-xs text-panel-muted"> (interrupted)</span>
                    ) : null}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>
    </div>
  );
}
