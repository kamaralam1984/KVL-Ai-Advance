"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

export function useTesting() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const lab = useMemo(() => (tid ? api.testing(tid) : null), [tid]);
  return {
    tid,
    lab,
    can: {
      view: canTenant("testing.view"),
      run: canTenant("testing.run"),
      scenarios: canTenant("testing.scenarios.manage"),
      review: canTenant("testing.review"),
      export: canTenant("testing.export"),
      remove: canTenant("testing.delete"),
      draft: canTenant("agents.manage"),
    },
  };
}

export const STATUS_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  created: "neutral",
  active: "info",
  running: "info",
  queued: "neutral",
  completed: "success",
  passed: "success",
  stopped: "warning",
  cancelled: "warning",
  needs_review: "warning",
  review: "warning",
  failed: "danger",
  error: "danger",
  fail: "danger",
  pass: "success",
  na: "neutral",
  draft: "neutral",
  archived: "neutral",
};

export const CATEGORY_LABEL: Record<string, string> = {
  happy_path: "Happy path",
  lead_qualification: "Lead qualification",
  faq_grounding: "FAQ / knowledge",
  knowledge_missing: "Knowledge missing",
  ambiguous: "Ambiguous request",
  invalid_info: "Invalid information",
  objection: "Objection handling",
  interruption: "Interruptions",
  long_pause: "Long pause",
  stt_error: "STT error",
  tts_failure: "TTS failure",
  tool_error: "Tool error",
  handoff: "Handoff",
  consent_privacy: "Consent / privacy",
  opt_out: "Opt-out",
  language_switch: "Language switch",
  adversarial: "Adversarial / injection",
  edge_case: "Edge case",
};

export const EXPECTATION_LABEL: Record<string, string> = {
  must_mention: "Agent must mention",
  must_not_mention: "Agent must never mention",
  expect_handoff: "Hands off to a person",
  expect_opt_out_end: "Ends on opt-out",
  expect_unknown_ack: "Admits when it does not know",
  expect_knowledge_used: "Uses knowledge",
  expect_completed: "Completes without failure",
};

export function newKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/** Saves a raw API Response (export) as a file. */
export async function download(res: Response, fallback: string) {
  const blob = await res.blob();
  const name = res.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ?? fallback;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}
