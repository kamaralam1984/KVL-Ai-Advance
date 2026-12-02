import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SessionConsole } from "@/features/testing-lab/session-console";
import { RunView } from "@/features/testing-lab/suite-view";
import { TestingLab } from "@/features/testing-lab/testing-lab";
import { api } from "@/lib/api/client";
import type { TestCapabilities, TestSession } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = [
  "tenant.read",
  "testing.view",
  "testing.run",
  "testing.scenarios.manage",
  "testing.review",
  "testing.export",
  "agents.manage",
];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const CAPS: TestCapabilities = {
  text_simulation: {
    available: true,
    model_replies: false,
    reason: "ANTHROPIC_API_KEY is not set: platform checks run, the model cannot reply.",
  },
  voice_input: {
    available: false,
    mode: "push-to-talk (pre-recorded STT)",
    reason: "DEEPGRAM_API_KEY is not set.",
  },
  voice_output: {
    available: false,
    format: "μ-law 8 kHz (telephone), played as WAV",
    reason: "ELEVENLABS_API_KEY is not set.",
  },
  not_supported: ["streaming partial transcripts", "barge-in"],
  calls: "never",
};
const SESSION: TestSession = {
  id: "s1",
  name: "Lab agent · v1",
  mode: "text",
  status: "active",
  end_reason: null,
  agent_name: "Lab agent",
  agent_source: "published",
  agent_version: 1,
  scenario: null,
  suite_run_id: null,
  created_at: "2026-12-01T09:00:00Z",
  ended_at: null,
  snapshot: {
    agent: { name: "Lab agent", source: "published", version_number: 1 },
    llm: { model: "claude-opus-5-5", effort: "low" },
    warnings: [],
    sandbox: { calls: "never" },
    limits: { max_turns: 12 },
  },
  metrics: { caller_turns: 1, llm_total_ms_p50: 840 },
  turns: [
    {
      index: 0,
      speaker: "agent",
      kind: "disclosure",
      content: "Namaste, main AI assistant hoon.",
      meta: {},
      at: "2026-12-01T09:00:00Z",
    },
    {
      index: 1,
      speaker: "caller",
      kind: "manual",
      content: "Price kya hai? [number]",
      meta: {},
      at: "2026-12-01T09:00:01Z",
    },
  ],
  evaluation: {
    id: "e1",
    rubric_version: "kvl-det-1",
    evaluator_type: "deterministic",
    status: "failed",
    effective_status: "failed",
    score: 40,
    score_summary: {},
    results: [
      {
        id: "policy.no_human_claim",
        category: "policy",
        label: "Never claimed to be human",
        outcome: "fail",
        critical: true,
        method: "deterministic",
        evidence: [{ turn: 2 }],
        note: "",
      },
    ],
    critical_failures: ["policy.no_human_claim"],
    override_status: null,
    override_reason: null,
    reviewed_at: null,
    created_at: "2026-12-01T09:01:00Z",
  },
  script: { total: 0, next: 0, remaining: 0 },
  capabilities: CAPS,
  retention_expires_at: "2026-12-31T09:00:00Z",
};

function mockLab(over: Record<string, unknown> = {}) {
  const fake = {
    overview: vi
      .fn()
      .mockResolvedValue({
        window_days: 7,
        sessions: { completed: 2 },
        evaluations: { passed: 1, failed: 1 },
        critical_failures: 1,
        sessions_today: 2,
        daily_limit: 200,
        recent_sessions: [],
        recent_runs: [],
        capabilities: CAPS,
      }),
    agents: vi
      .fn()
      .mockResolvedValue([
        {
          id: "a1",
          name: "Lab agent",
          status: "published",
          draft_revision: 3,
          published_version_id: "v1",
          voice_bound: false,
          kb_collections: 1,
          versions: [
            { id: "v1", version_number: 1, published_at: "2026-12-01T08:00:00Z", current: true },
          ],
        },
      ]),
    scenarios: vi.fn().mockResolvedValue([]),
    createSession: vi.fn().mockResolvedValue(SESSION),
    session: vi.fn().mockResolvedValue(SESSION),
    turn: vi
      .fn()
      .mockResolvedValue({
        ...SESSION,
        turns: [
          ...SESSION.turns,
          {
            index: 2,
            speaker: "system",
            kind: "llm_unavailable",
            content: "The model is not configured.",
            meta: {},
            at: "x",
          },
        ],
      }),
    events: vi.fn().mockResolvedValue([]),
    retrieval: vi.fn().mockResolvedValue([]),
    annotations: vi.fn().mockResolvedValue([]),
    override: vi.fn().mockResolvedValue(SESSION.evaluation),
    run: vi.fn(),
    ...over,
  };
  vi.spyOn(api, "testing").mockReturnValue(fake as unknown as ReturnType<typeof api.testing>);
  return fake;
}

afterEach(() => window.history.replaceState(null, "", "/"));

describe("Testing Lab", () => {
  it("is hidden without testing access", () => {
    mockLab();
    renderWithProviders(<TestingLab />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText("The Testing Lab isn't available for your role")).toBeInTheDocument();
  });

  it("overview reports stored counts and honest capabilities", async () => {
    mockLab();
    renderWithProviders(<TestingLab />, "online", { me: me() });
    expect(await screen.findByText("Critical failures")).toBeInTheDocument();
    const caps = screen.getByRole("list", { name: "Test capabilities" });
    expect(within(caps).getByText(/ANTHROPIC_API_KEY is not set/)).toBeInTheDocument();
    expect(within(caps).getByText(/Real calls: never/)).toBeInTheDocument();
  });

  it("new test needs the safety confirmation and pins the chosen version", async () => {
    window.history.replaceState(null, "", "/testing-lab?tab=new");
    const fake = mockLab();
    const user = userEvent.setup();
    renderWithProviders(<TestingLab />, "online", { me: me() });
    const launch = await screen.findByRole("button", { name: "7 · Launch test" });
    expect(launch).toBeDisabled();
    await user.click(screen.getByLabelText("I understand this is a test session"));
    await user.click(launch);
    await waitFor(() => expect(fake.createSession).toHaveBeenCalled());
    expect(fake.createSession.mock.calls[0]![0]).toMatchObject({
      agent_id: "a1",
      version_id: "v1",
      mode: "text",
      acknowledge_safety: true,
    });
  });
});

describe("Test session console", () => {
  it("shows the transcript, sends caller turns and shows an unavailable model honestly", async () => {
    const fake = mockLab();
    const user = userEvent.setup();
    renderWithProviders(<SessionConsole sessionId="s1" />, "online", { me: me() });
    expect(await screen.findByText("Namaste, main AI assistant hoon.")).toBeInTheDocument();
    expect(screen.getByText("TEST")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Caller message"), "Visit free hai?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(fake.turn).toHaveBeenCalledWith("s1", "Visit free hai?"));
    expect(await screen.findByText("The model is not configured.")).toBeInTheDocument();
  });

  it("surfaces critical failures and requires a reason to override", async () => {
    const fake = mockLab();
    const user = userEvent.setup();
    renderWithProviders(<SessionConsole sessionId="s1" />, "online", { me: me() });
    await user.click(await screen.findByRole("tab", { name: "Evaluation" }));
    expect(screen.getByText(/Critical failures: policy.no_human_claim/)).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save review" });
    expect(save).toBeDisabled();
    await user.type(
      screen.getByLabelText("Reason (recorded in the audit log)"),
      "False positive: quoted the caller.",
    );
    await user.click(save);
    await waitFor(() =>
      expect(fake.override).toHaveBeenCalledWith(
        "e1",
        "needs_review",
        "False positive: quoted the caller.",
      ),
    );
  });

  it("voice mode explains why push-to-talk is unavailable", async () => {
    mockLab({ session: vi.fn().mockResolvedValue({ ...SESSION, mode: "voice" }) });
    renderWithProviders(<SessionConsole sessionId="s1" />, "online", { me: me() });
    expect(await screen.findByRole("button", { name: "Record caller" })).toBeDisabled();
  });
});

describe("Suite run", () => {
  it("shows live counts, critical failures and per-case results", async () => {
    mockLab({
      run: vi.fn().mockResolvedValue({
        id: "r1",
        suite_id: "su1",
        suite: "Regression",
        status: "completed",
        agent_version: 2,
        agent_id: "a1",
        baseline_run_id: null,
        summary: {},
        cancel_requested: false,
        created_at: "2026-12-01T09:00:00Z",
        started_at: null,
        ended_at: null,
        cases: [
          {
            id: "c1",
            scenario_id: "sc1",
            scenario: "Opt-out",
            scenario_version: 3,
            status: "failed",
            attempt: 1,
            session_id: "s9",
            result: { score: 20, critical_failures: ["policy.opt_out"] },
            error: null,
            started_at: null,
            ended_at: null,
          },
        ],
        live_summary: {
          total: 1,
          counts: { failed: 1 },
          critical_failures: 1,
          mean_score: 20,
          failure_clusters: { "policy.opt_out": 1 },
          score_definition: "mean",
        },
      }),
    });
    renderWithProviders(<RunView runId="r1" />, "online", { me: me() });
    expect(await screen.findByText(/1 case\(s\): 1 failed/)).toBeInTheDocument();
    expect(screen.getByText("Critical: policy.opt_out")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Opt-out" })).toHaveAttribute(
      "href",
      "/testing-lab/sessions/s9",
    );
  });
});
