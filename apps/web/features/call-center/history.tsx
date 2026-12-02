"use client";

import { Check, Play, X } from "lucide-react";
import { useState } from "react";

import { Badge, Button, ErrorState, Skeleton } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type { CcRecording } from "@/lib/api/contracts";

import { CcTable } from "./table";
import { fmtSeconds, useCallCenterApi, useCcResource } from "./use-call-center";

export function CallHistory() {
  const { tid, cc, can } = useCallCenterApi();
  const res = useCcResource(tid ? `cc-history:${tid}` : null, (signal) => cc!.history({ signal }));
  if (res.error) return <ErrorState title="Couldn't load call history" description={res.error} />;
  if (!res.data) return <Skeleton className="h-64" />;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-panel-muted">
        {can.reports ? "All call-center calls in this workspace." : "Your calls."} Wait and talk
        times are measured by the system; recordings are off.
      </p>
      <CcTable
        caption="Call history"
        columns={[
          { key: "when", header: "When", width: "w-40" },
          { key: "who", header: "Caller" },
          { key: "agent", header: "Agent" },
          { key: "queue", header: "Queue / wait" },
          { key: "result", header: "Result" },
        ]}
        rows={res.data.items.map((c) => ({
          id: c.call_id,
          cells: {
            when: new Date(c.created_at).toLocaleString(),
            who: (
              <span>
                {c.lead_name ?? c.number ?? "Unknown"}{" "}
                <span className="text-xs text-panel-muted">
                  {c.direction === "inbound" ? "in" : "out"}
                </span>
              </span>
            ),
            agent: c.agent ?? "—",
            queue: c.queue ? `${c.queue} · ${fmtSeconds(c.wait_s)} (${c.queue_outcome})` : "—",
            result: (
              <span className="flex flex-col">
                <span>
                  {c.status.replace("_", " ")}
                  {c.duration_seconds != null ? ` · ${fmtSeconds(c.duration_seconds)}` : ""}
                </span>
                {c.disposition ? <Badge tone="info">{c.disposition}</Badge> : null}
                {c.notes ? <span className="text-xs text-panel-muted">{c.notes}</span> : null}
                {c.recordings ? <Recordings callId={c.call_id} /> : null}
              </span>
            ),
          },
        }))}
        empty="No call-center calls yet."
      />
    </div>
  );
}

export function FollowUps() {
  const { tid, cc } = useCallCenterApi();
  const res = useCcResource(tid ? `cc-followups:${tid}` : null, (signal) =>
    cc!.followUps({ signal }),
  );
  const [msg, setMsg] = useState<string | null>(null);
  if (res.error) return <ErrorState title="Couldn't load follow-ups" description={res.error} />;
  if (!res.data || !cc) return <Skeleton className="h-48" />;
  const act = (id: string, status: string) =>
    cc
      .setFollowUp(id, status)
      .then(res.reload)
      .catch((e: unknown) => setMsg(describeError(e)));
  return (
    <div className="flex flex-col gap-2">
      {msg ? <FormAlert tone="error">{msg}</FormAlert> : null}
      <CcTable
        caption="My follow-ups"
        columns={[
          { key: "when", header: "Due", width: "w-48" },
          { key: "who", header: "Contact" },
          { key: "note", header: "Note" },
          { key: "act", header: "", width: "w-52" },
        ]}
        rows={res.data.items.map((f) => ({
          id: f.id,
          cells: {
            when: (
              <span className="flex flex-col">
                {new Date(f.follow_up_at).toLocaleString()}
                {f.overdue ? <Badge tone="danger">Overdue</Badge> : null}
              </span>
            ),
            who: f.lead_name ?? "—",
            note: f.note ?? "",
            act: (
              <span className="flex gap-1">
                <Button
                  size="sm"
                  variant="secondary"
                  leadingIcon={<Check size={14} />}
                  onClick={() => act(f.id, "done")}
                >
                  Done
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  leadingIcon={<X size={14} />}
                  onClick={() => act(f.id, "cancelled")}
                >
                  Cancel
                </Button>
              </span>
            ),
          },
        }))}
        empty="No pending follow-ups."
      />
    </div>
  );
}

/** Recording playback through a short-lived signed link (audited on the server). */
function Recordings({ callId }: { callId: string }) {
  const { cc, can } = useCallCenterApi();
  const [items, setItems] = useState<CcRecording[] | null>(null);
  const [src, setSrc] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!cc || !can.recordingView) return null;
  const open = (id: string, download: boolean) =>
    cc
      .recordingLink(id, download)
      .then((l) => {
        if (download) window.location.assign(l.url);
        else setSrc(l.url);
      })
      .catch((e: unknown) => setErr(describeError(e)));
  if (items == null)
    return (
      <Button
        size="sm"
        variant="ghost"
        leadingIcon={<Play size={14} />}
        onClick={() =>
          cc
            .recordings(callId)
            .then((r) => setItems(r.items))
            .catch((e: unknown) => setErr(describeError(e)))
        }
      >
        Recording
      </Button>
    );
  return (
    <span className="mt-1 flex flex-col gap-1">
      {items.map((r) =>
        r.status === "completed" ? (
          <span key={r.id} className="flex flex-wrap items-center gap-1">
            <Button size="sm" variant="secondary" onClick={() => open(r.id, false)}>
              Play ({fmtSeconds(r.duration_s)})
            </Button>
            {r.can_download ? (
              <Button size="sm" variant="ghost" onClick={() => open(r.id, true)}>
                Download
              </Button>
            ) : null}
            {r.expires_at ? (
              <span className="text-xs text-panel-muted">
                deleted after {new Date(r.expires_at).toLocaleDateString()}
              </span>
            ) : null}
          </span>
        ) : (
          <span key={r.id} className="text-xs text-panel-muted">
            Recording {r.status}
          </span>
        ),
      )}
      {src ? (
        <audio
          controls
          autoPlay
          src={src}
          className="w-full max-w-xs"
          aria-label="Call recording"
        />
      ) : null}
      {err ? <span className="text-xs text-red-600">{err}</span> : null}
    </span>
  );
}
