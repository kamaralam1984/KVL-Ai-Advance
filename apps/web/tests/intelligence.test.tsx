import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CallDetail } from "@/features/intelligence/call-detail";
import { Overview } from "@/features/intelligence/overview";
import { splitHighlight } from "@/features/intelligence/use-intelligence";
import { api } from "@/lib/api/client";
import type { IntelDetail } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const PERMS = [
  "tenant.read",
  "intelligence.view",
  "intelligence.transcript.view",
  "intelligence.review",
  "intelligence.process",
];
const me = () => makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: PERMS } });

const DETAIL: IntelDetail = {
  call: {
    id: "c1",
    direction: "outbound",
    channel: "ai_voice",
    status: "completed",
    ended_at: "2026-12-02T10:00:00Z",
    duration_seconds: 125,
    agent: "AI agent",
    number: "+1415…0123",
    queue: null,
    campaign: { id: "k1", name: "Demo invites" },
    disposition: "callback_requested",
    wrap_up_notes: null,
    recordings: 0,
  },
  contact: null,
  job: {
    id: "j1",
    status: "review_required",
    stage: "done",
    job_type: "process",
    attempts: 1,
    max_attempts: 3,
    error_code: null,
    error: null,
    stage_log: {
      transcript: "voice_session v1, 3 segments",
      analysis: "done (1 unverified claims, 0 invalid references dropped)",
    },
    created_at: "2026-12-02T10:01:00Z",
    completed_at: "2026-12-02T10:01:20Z",
    processing_version: "v1-r1-p1-q1",
    call_id: "c1",
  },
  transcript: {
    id: "t1",
    source: "voice_session",
    version: 1,
    language: null,
    status: "completed",
    provider: "kvl-voice-runtime",
    metadata: { speaker_attribution: "known (AI call)", redactions: { PHONE: 1 } },
    redaction_version: "r1",
    available: true,
  },
  summary: {
    id: "r1",
    version: 1,
    status: "partial",
    model: "claude-opus-5-5",
    configuration_version: "p1/v1",
    created_at: "2026-12-02T10:01:10Z",
    data: {
      summary: "Customer asked about pricing.",
      call_purpose: "Pricing inquiry",
      next_steps: ["Callback Monday"],
      follow_up_required: true,
    },
    evidence: [
      { claim: "Asked the price", segment_ids: ["s0"], verified: true },
      { claim: "Agreed to buy", segment_ids: [], verified: false },
    ],
  },
  summary_correction: null,
  signals: {
    id: "r2",
    version: 1,
    status: "completed",
    model: "claude-opus-5-5",
    configuration_version: "p1/v1",
    created_at: "2026-12-02T10:01:10Z",
    data: {
      overall: "mixed",
      trend: "improving",
      notes: [{ signal: "Said it is too expensive", segment_ids: ["s1"] }],
      disclaimer: "AI-estimated conversational signals, not facts about anyone's feelings.",
    },
    evidence: [],
  },
  labels: [
    {
      id: "l1",
      category_id: "k",
      type: "topic",
      code: "pricing",
      label: "Pricing",
      source: "ai",
      evidence: ["s0"],
      confidence: { stated_certainty: "high" },
      review_status: "unreviewed",
    },
    {
      id: "l2",
      category_id: "k",
      type: "topic",
      code: "pricing",
      label: "Pricing",
      source: "rule",
      evidence: ["s0"],
      confidence: { basis: "keyword match" },
      review_status: "unreviewed",
    },
  ],
  reviews: [],
  feedback: [],
  permissions: { process: true, review: true, transcript: true, unredacted: false },
};

function mock() {
  const fake = {
    call: vi.fn().mockResolvedValue(DETAIL),
    transcript: vi.fn().mockResolvedValue({
      id: "t1",
      version: 1,
      source: "voice_session",
      unredacted: false,
      segments: [
        {
          id: "s0",
          index: 0,
          speaker: "customer",
          start_ms: 0,
          end_ms: 4000,
          text: "What is the price? Call [PHONE].",
        },
        {
          id: "s1",
          index: 1,
          speaker: "customer",
          start_ms: 5000,
          end_ms: 8000,
          text: "Too expensive.",
        },
      ],
    }),
    categories: vi.fn().mockResolvedValue({ items: [] }),
    scorecards: vi.fn().mockResolvedValue({ items: [] }),
    feedback: vi.fn().mockResolvedValue({ id: "f1" }),
    process: vi.fn().mockResolvedValue({ job: DETAIL.job, created: true }),
    overview: vi.fn(),
  };
  vi.spyOn(api, "intelligence").mockReturnValue(
    fake as unknown as ReturnType<typeof api.intelligence>,
  );
  return fake;
}

afterEach(() => vi.restoreAllMocks());

describe("Call intelligence", () => {
  it("labels AI output, links evidence and marks unverified claims", async () => {
    const fake = mock();
    const user = userEvent.setup();
    renderWithProviders(<CallDetail callId="c1" />, "online", { me: me() });
    expect(await screen.findByText("Customer asked about pricing.")).toBeInTheDocument();
    expect(screen.getByText(/AI-generated · claude-opus-5-5/)).toBeInTheDocument();
    expect(screen.getByText(/unverified — no matching transcript line/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Agreed to buy" })).toBeDisabled();
    expect(screen.getByText(/not facts about anyone's feelings/)).toBeInTheDocument();
    expect(screen.getByText("AI · high")).toBeInTheDocument();
    expect(screen.getByText("keyword")).toBeInTheDocument();
    const lines = await screen.findByRole("list", { name: "Transcript lines" });
    expect(within(lines).getByText(/Call \[PHONE\]/)).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Reject Pricing" })[0]!);
    expect(fake.feedback).toHaveBeenCalledWith("c1", {
      feedback_type: "label_correction",
      label_id: "l1",
      verdict: "rejected",
    });
    await user.click(screen.getByRole("button", { name: "Re-analyse" }));
    expect(fake.process).toHaveBeenCalledWith("c1", true);
  });

  it("overview states its definitions and keeps AI drafts apart from human scores", async () => {
    const fake = mock();
    fake.overview.mockResolvedValue({
      window_days: 30,
      since: "2026-11-02T00:00:00Z",
      eligible_calls: 10,
      processed_calls: 6,
      backlog: 1,
      failed: 0,
      transcription_pending: 2,
      not_started: 1,
      status_counts: { completed: 6 },
      summary_rate: 83.3,
      latency_s: { p50: 20, p90: 45, jobs: 6 },
      quality_human: { reviews: 2, mean: 80, distribution: [{ range: "70-85", calls: 2 }] },
      quality_ai_drafts: { drafts: 5, distribution: [{ range: "70-85", calls: 5 }] },
      review_required: 3,
      dispositions: [],
      topics: [{ label: "Pricing", calls: 4 }],
      intents: [],
      objections: [],
      definitions: {
        quality_human:
          "Submitted human reviews only. AI drafts are shown separately and never mixed in.",
      },
    });
    renderWithProviders(<Overview />, "online", { me: me() });
    const dev = await screen.findByRole("region", { name: "Processing" });
    expect(within(dev).getByText("10")).toBeInTheDocument();
    expect(screen.getByText(/never mixed in/)).toBeInTheDocument();
    expect(screen.getByText(/Quality — AI drafts \(5, not final\)/)).toBeInTheDocument();
  });

  it("renders search highlights as marks without HTML injection", () => {
    expect(splitHighlight("the <<price>> is <b>x</b>")).toEqual([
      { text: "the ", hit: false },
      { text: "price", hit: true },
      { text: " is <b>x</b>", hit: false },
    ]);
  });
});
