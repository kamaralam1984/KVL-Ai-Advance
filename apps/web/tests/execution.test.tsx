import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DialingLimits } from "@/features/execution/dialing-limits";
import { ExecutionConsole } from "@/features/execution/execution-console";
import { api } from "@/lib/api/client";
import type { ExecConsole, ExecPreview } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = [
  "tenant.read",
  "campaigns.view",
  "campaigns.execution.view",
  "campaigns.execute",
  "campaigns.emergency_stop",
  "campaigns.execution.limits",
];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const LIMITS = {
  max_concurrent_calls: 2,
  provider_max_concurrency: 2,
  dispatch_per_minute: 6,
  sandbox_destinations: [],
  emergency_stop: false,
  emergency_reason: null,
  emergency_at: null,
  version: 3,
  platform: { enabled: true, stopped: false, max_concurrency: 20 },
  live_runs: [],
};
const ROUTE = {
  id: "p1",
  name: "Twilio Prod",
  provider_key: "twilio",
  environment: "production",
  status: "connected",
  enabled: true,
  circuit: "closed",
  capabilities: { outbound_calls: true, media_streams: true, status_callbacks: true, hangup: true },
  usable: true,
  problems: [],
  numbers: [{ id: "n1", number: "+14155550100", label: "Main" }],
};
const IDLE: ExecConsole = {
  campaign: { id: "c1", name: "Demo", status: "approved", type: "ai_outbound", approved: true },
  server_time: "2026-12-01T10:00:00Z",
  runtime: { ready: true, reason: null },
  limits: LIMITS,
  runs: [],
};
const RUN = {
  id: "r1",
  campaign_id: "c1",
  status: "running",
  mode: "parallel",
  mode_label: "Limited parallel",
  campaign_version: 2,
  agent: { id: "a1", name: "Asha", version: 3 },
  provider: ROUTE,
  caller_id: "+14155550100",
  max_concurrency: 2,
  active_call_policy: "let_finish",
  deadline_at: "2026-12-01T18:00:00Z",
  started_at: "2026-12-01T09:00:00Z",
  paused_at: null,
  pause_reason: null,
  ended_at: null,
  end_reason: null,
  waiting_reason: "OUTSIDE_CONTACT_WINDOW",
  waiting_text: "Outside the contact window",
  waiting_detail: null,
  last_tick_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  controls: { pause: true, resume: false, drain: true, cancel: true, emergency_stop: true },
};
const SUMMARY = {
  contacts: {
    total: 3,
    queued: 1,
    active: 1,
    excluded: 1,
    completed: 0,
    failed: 0,
    retry_pending: 0,
    cancelled: 0,
    expired: 0,
  },
  attempts: {
    created: 1,
    dispatched: 1,
    active: 1,
    unknown: 0,
    provider_confirmed: 0,
    opt_outs: 0,
    provider_errors: 0,
    runtime_errors: 0,
    outcomes: {},
  },
  concurrency: { active: 1, max: 2 },
  limit_events: 0,
  elapsed_s: 3600,
  definitions: { contacts: "People in this run's queue.", attempts: "Calls attempted." },
};
const LIVE: ExecConsole = {
  ...IDLE,
  campaign: { ...IDLE.campaign, status: "active" },
  run: RUN,
  summary: SUMMARY,
  usage: { campaign: [1, 2], workspace: [1, 2], provider: [1, 2], rate_per_minute: [1, 6] },
  runs: [
    { id: "r1", status: "running", mode: "parallel", started_at: RUN.started_at, ended_at: null },
  ],
};
const PREVIEW: ExecPreview = {
  campaign: { id: "c1", name: "Demo", status: "approved", type: "ai_outbound" },
  checks: [
    { key: "campaign.approved", status: "ok", message: "Approved version v2." },
    {
      key: "evidence.tests.missing",
      status: "warning",
      message: "No passing Testing Lab evidence.",
    },
  ],
  blocked: false,
  modes: {
    sequential: "Controlled sequential",
    parallel: "Limited parallel",
    sandbox: "Test sandbox",
  },
  dry_run: true,
  calls_placed: 0,
  audience: {
    version: 1,
    total: 5,
    eligible: 3,
    excluded: 2,
    review: 0,
    eligible_now: 2,
    excluded_now: { DNC_SUPPRESSED: 1 },
    excluded_now_text: { DNC_SUPPRESSED: "Do-not-contact" },
    by_timezone: {},
  },
  agent: { name: "Asha", version: 3, voice: "Asha formal", voice_version: 1 },
  runtime: { ready: true, reason: null },
  estimate: null,
  estimate_note: "No duration or cost estimate: answer rates are unknown.",
};

function mock(console_: ExecConsole, over: Record<string, unknown> = {}) {
  const fake = {
    console: vi.fn().mockResolvedValue(console_),
    providers: vi.fn().mockResolvedValue({ items: [ROUTE], modes: PREVIEW.modes }),
    preview: vi.fn().mockResolvedValue(PREVIEW),
    start: vi.fn().mockResolvedValue({ run: RUN, created: true }),
    control: vi.fn().mockResolvedValue({ run: RUN }),
    attempts: vi.fn().mockResolvedValue({ run_id: "r1", items: [], has_more: false }),
    jobs: vi.fn().mockResolvedValue({ run_id: "r1", items: [], has_more: false }),
    events: vi.fn().mockResolvedValue({ run_id: "r1", items: [], next_before: null }),
    limits: vi.fn().mockResolvedValue(LIMITS),
    saveLimits: vi.fn().mockResolvedValue({ ...LIMITS, version: 4 }),
    emergency: vi.fn().mockResolvedValue({ emergency_stop: true, runs_paused: 1 }),
    ...over,
  };
  vi.spyOn(api, "execution").mockReturnValue(fake as unknown as ReturnType<typeof api.execution>);
  return fake;
}

afterEach(() => vi.restoreAllMocks());

describe("Campaign execution console", () => {
  it("is hidden without the execution view permission", () => {
    mock(IDLE);
    renderWithProviders(<ExecutionConsole campaignId="c1" />, "online", {
      me: me(["tenant.read", "campaigns.view"]),
    });
    expect(screen.getByText(/execution isn't available for your role/)).toBeInTheDocument();
  });

  it("requires a dry run before start, then confirmation that real calls are placed", async () => {
    const fake = mock(IDLE);
    const user = userEvent.setup();
    renderWithProviders(<ExecutionConsole campaignId="c1" />, "online", { me: me() });
    const start = await screen.findByRole("button", { name: "5 · Start…" });
    expect(start).toBeDisabled();
    await user.selectOptions(await screen.findByLabelText("1 · Provider route"), "p1");
    await user.selectOptions(screen.getByLabelText("2 · Caller number"), "n1");
    await user.click(screen.getByRole("button", { name: "4 · Dry run (no calls)" }));
    expect(await screen.findByText(/0 calls placed/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(await screen.findByText("1 · Do-not-contact")).toBeInTheDocument();
    expect(fake.preview).toHaveBeenCalledWith(
      "c1",
      expect.objectContaining({
        provider_id: "p1",
        from_number_id: "n1",
        mode: "sequential",
        max_concurrency: 1,
      }),
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "5 · Start…" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "5 · Start…" }));
    const dialog = await screen.findByRole("dialog");
    const go = within(dialog).getByRole("button", { name: "Start execution" });
    expect(go).toBeDisabled();
    await user.click(within(dialog).getByLabelText(/places real phone calls/));
    expect(go).toBeDisabled(); // warnings not yet acknowledged
    await user.click(within(dialog).getByLabelText("I reviewed these warnings"));
    await user.click(go);
    await waitFor(() =>
      expect(fake.start).toHaveBeenCalledWith(
        "c1",
        expect.objectContaining({
          confirm: true,
          acknowledge_warnings: true,
          max_duration_hours: 8,
        }),
      ),
    );
  });

  it("shows the live run with real meters and audited controls", async () => {
    const fake = mock(LIVE);
    const user = userEvent.setup();
    renderWithProviders(<ExecutionConsole campaignId="c1" />, "online", { me: me() });
    expect(await screen.findByText(/Running — dispatching eligible contacts/)).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Campaign concurrency" })).toHaveAttribute(
      "aria-valuetext",
      "1 / 2",
    );
    expect(screen.getByText(/Waiting: Outside the contact window/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resume" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Pause" }));
    const dialog = screen.getByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText("Calls in progress"), "hang_up");
    await user.click(within(dialog).getByRole("button", { name: "Pause" }));
    await waitFor(() =>
      expect(fake.control).toHaveBeenCalledWith("c1", "pause", {
        reason: null,
        active_calls: "hang_up",
      }),
    );
    await user.click(screen.getByRole("button", { name: "Emergency stop" }));
    const stop = screen.getByRole("dialog");
    expect(within(stop).getByRole("button", { name: "Emergency stop" })).toBeDisabled(); // reason required
  });

  it("disables controls without permission and explains why", async () => {
    mock(LIVE);
    renderWithProviders(<ExecutionConsole campaignId="c1" />, "online", {
      me: me(["tenant.read", "campaigns.view", "campaigns.execution.view"]),
    });
    const pause = await screen.findByRole("button", { name: "Pause" });
    expect(pause).toBeDisabled();
    expect(screen.getByRole("button", { name: "Emergency stop" })).toBeDisabled();
  });
});

describe("Dialing limits", () => {
  it("saves real limits and requires a reason to stop all dialing", async () => {
    const fake = mock(IDLE);
    const user = userEvent.setup();
    renderWithProviders(<DialingLimits />, "online", { me: me() });
    const knob = await screen.findByRole("slider", { name: "Workspace calls" });
    knob.focus();
    await user.keyboard("{ArrowUp}");
    await user.click(screen.getByRole("button", { name: "Save limits" }));
    await waitFor(() =>
      expect(fake.saveLimits).toHaveBeenCalledWith(
        expect.objectContaining({ version: 3, max_concurrent_calls: 3 }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Stop all dialing" }));
    const dialog = screen.getByRole("dialog");
    const go = within(dialog).getByRole("button", { name: "Stop all dialing" });
    expect(go).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason/), "Complaint");
    await user.click(go);
    await waitFor(() => expect(fake.emergency).toHaveBeenCalledWith(true, "Complaint"));
  });

  it("is read-only without the limits permission", async () => {
    mock(IDLE);
    renderWithProviders(<DialingLimits />, "online", {
      me: me(["tenant.read", "campaigns.view", "campaigns.execution.view"]),
    });
    expect(await screen.findByRole("button", { name: "Save limits" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stop all dialing" })).toBeDisabled();
  });
});
