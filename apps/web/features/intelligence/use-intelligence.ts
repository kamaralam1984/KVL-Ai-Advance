"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

export { useCcResource as useStableResource } from "@/features/call-center/use-call-center";

export function useIntelligence() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const intel = useMemo(() => (tid ? api.intelligence(tid) : null), [tid]);
  return {
    tid,
    intel,
    can: {
      view: canTenant("intelligence.view"),
      all: canTenant("intelligence.view_all"),
      transcript: canTenant("intelligence.transcript.view"),
      unredacted: canTenant("intelligence.transcript.unredacted"),
      process: canTenant("intelligence.process"),
      review: canTenant("intelligence.review"),
      scorecards: canTenant("intelligence.scorecards.manage"),
      taxonomy: canTenant("intelligence.taxonomy.manage"),
      coaching: canTenant("intelligence.coaching.view"),
      export: canTenant("intelligence.export"),
      settings: canTenant("intelligence.settings.manage"),
    },
  };
}

export const JOB_LABEL: Record<string, string> = {
  pending: "Pending",
  queued: "Queued",
  processing: "Processing",
  transcription_pending: "Needs a transcript",
  transcribing: "Transcribing",
  analysis_pending: "Analysis pending",
  analyzing: "Analysing",
  review_required: "Awaiting review",
  completed: "Completed",
  partial: "Partial",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const JOB_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  completed: "success",
  review_required: "info",
  partial: "warning",
  transcription_pending: "warning",
  failed: "danger",
  cancelled: "neutral",
};

export function fmtDur(s: number | null | undefined): string {
  if (s == null) return "—";
  const v = Math.round(s);
  return v < 60 ? `${v}s` : `${Math.floor(v / 60)}m ${String(v % 60).padStart(2, "0")}s`;
}

/** Highlight markers from the server (<<word>>) as <mark>, everything else as plain text. */
export function splitHighlight(snippet: string): { text: string; hit: boolean }[] {
  return snippet
    .split(/(<<[^>]*>>)/g)
    .filter(Boolean)
    .map((p) =>
      p.startsWith("<<") ? { text: p.slice(2, -2), hit: true } : { text: p, hit: false },
    );
}
