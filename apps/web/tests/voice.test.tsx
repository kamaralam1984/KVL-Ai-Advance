import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SessionDetail } from "@/features/voice/session-detail";
import { VoiceWorkspace } from "@/features/voice/voice-workspace";
import { api } from "@/lib/api/client";
import type { VoiceEngine, VoiceSession, VoiceSessionDetail } from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = [
  "tenant.read",
  "voice.sessions.view",
  "voice.sessions.manage",
  "voice.transcripts.view",
  "voice.config.manage",
  "telephony.calls.initiate",
];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const NOT_READY: VoiceEngine = {
  ready: false,
  reason: "Add the missing provider keys to enable AI calls.",
  components: {
    stt: {
      provider: "deepgram",
      model: "nova-3",
      configured: false,
      verified: false,
      reason: "DEEPGRAM_API_KEY is not set on the server.",
    },
    llm: {
      provider: "anthropic",
      model: "claude-opus-5-5",
      configured: true,
      verified: true,
      reason: null,
    },
    tts: {
      provider: "elevenlabs",
      model: "eleven_flash_v2_5",
      configured: true,
      verified: false,
      reason: null,
    },
  },
};

const SESSION: VoiceSession = {
  id: "s1",
  call_id: "c1",
  state: "completed",
  active: false,
  environment: "test",
  stt: "deepgram/nova-3",
  llm: "anthropic/claude-opus-5-5",
  tts: "elevenlabs/eleven_flash_v2_5",
  started_at: "2026-11-30T10:00:00Z",
  ended_at: "2026-11-30T10:01:05Z",
  duration_s: 65,
  termination_reason: "opt_out",
  error: null,
  response_ms_p50: 812,
  created_at: "2026-11-30T10:00:00Z",
};

function mockVoice(over: Record<string, unknown> = {}) {
  const fake = {
    engine: vi.fn().mockResolvedValue(NOT_READY),
    diagnostics: vi.fn().mockResolvedValue({
      window_hours: 24,
      sessions: 2,
      by_state: { completed: 2 },
      by_reason: { opt_out: 1, stream_stopped: 1 },
      latency: { response_ms: { count: 3, p50: null, p90: null, p95: null, max: 950 } },
      errors: {},
    }),
    sessions: vi.fn().mockResolvedValue({ items: [SESSION], total: 1, page: 1, page_size: 25 }),
    session: vi.fn(),
    terminate: vi.fn().mockResolvedValue({ ...SESSION, state: "ending" }),
    check: vi.fn(),
    testCall: vi.fn(),
    ...over,
  };
  vi.spyOn(api, "voice").mockReturnValue(fake as unknown as ReturnType<typeof api.voice>);
  return fake;
}

describe("AI Call Machine workspace", () => {
  it("is hidden from roles without voice access", () => {
    mockVoice();
    renderWithProviders(<VoiceWorkspace />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText(/isn't available for your role/)).toBeInTheDocument();
  });

  it("shows truthful engine readiness and blocks AI calls until it is ready", async () => {
    mockVoice();
    renderWithProviders(<VoiceWorkspace />, "online", { me: me() });
    expect(
      await screen.findByText("DEEPGRAM_API_KEY is not set on the server."),
    ).toBeInTheDocument();
    expect(screen.getByText("Not configured")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Key set · not verified")).toBeInTheDocument();
    const call = screen.getByRole("button", { name: /AI test call/ });
    expect(call).toBeDisabled();
    expect(call).toHaveAccessibleDescription(/Add the missing provider keys/);
  });

  it("lists sessions and never invents percentiles", async () => {
    mockVoice();
    renderWithProviders(<VoiceWorkspace />, "online", { me: me() });
    const table = await screen.findByRole("table", { name: "AI call sessions" });
    expect(within(table).getByText("Completed")).toBeInTheDocument();
    expect(within(table).getByText("Caller opted out")).toBeInTheDocument();
    expect(within(table).getByText("812 ms")).toBeInTheDocument();
    expect(within(table).getByText("1:05")).toBeInTheDocument();
    const lat = await screen.findByRole("table", { name: "Latency percentiles" });
    const row = within(lat)
      .getByText(/Response/)
      .closest("tr")!;
    expect(within(row).getAllByText("—").length).toBeGreaterThanOrEqual(2); // 3 samples: no p50
    expect(within(row).getByText("3")).toBeInTheDocument();
  });
});

function detail(over: Partial<VoiceSessionDetail> = {}): VoiceSessionDetail {
  return {
    session: SESSION,
    events: [
      { seq: 1, event_type: "session.created", at: "2026-11-30T10:00:00Z", details: {} },
      {
        seq: 2,
        event_type: "session.ended",
        at: "2026-11-30T10:01:05Z",
        details: { reason: "opt_out" },
      },
    ],
    latency: { response_ms: { count: 6, p50: 800, p90: 900, p95: 950, max: 990 } },
    counters: { caller_turns: 3, opt_out: 1 },
    transcript_stored: true,
    transcript: [
      { seq: 1, speaker: "ai", text: "Namaste, main AI assistant hoon.", interrupted: false },
      { seq: 2, speaker: "caller", text: "mera number [number] hai", interrupted: false },
    ],
    ...over,
  };
}

describe("AI call session detail", () => {
  it("shows the timeline, measured latency and the permitted transcript", async () => {
    mockVoice({ session: vi.fn().mockResolvedValue(detail()) });
    renderWithProviders(<SessionDetail sessionId="s1" />, "online", { me: me() });
    const timeline = await screen.findByRole("list", { name: "Session timeline" });
    expect(within(timeline).getByText(/Session ended/)).toBeInTheDocument();
    expect(screen.getByText("800 ms")).toBeInTheDocument();
    const transcript = screen.getByRole("list", { name: "Transcript" });
    expect(within(transcript).getByText("mera number [number] hai")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /End call/ })).not.toBeInTheDocument(); // ended
  });

  it("hides the transcript without permission and ends a live call", async () => {
    const fake = mockVoice({
      session: vi
        .fn()
        .mockResolvedValue(
          detail({ session: { ...SESSION, state: "speaking", active: true }, transcript: null }),
        ),
    });
    const user = userEvent.setup();
    renderWithProviders(<SessionDetail sessionId="s1" />, "online", {
      me: me(["tenant.read", "voice.sessions.view", "voice.sessions.manage"]),
    });
    expect(await screen.findByText("Transcript hidden")).toBeInTheDocument();
    expect(screen.getByText("AI speaking")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /End call/ }));
    await waitFor(() => expect(fake.terminate).toHaveBeenCalledWith("s1"));
  });
});
