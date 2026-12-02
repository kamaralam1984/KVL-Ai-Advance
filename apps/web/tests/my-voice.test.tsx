import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MyVoiceHome, MyVoiceStudio } from "@/features/voice-studio/my-voice";
import { api } from "@/lib/api/client";
import type { VoiceCloneProject } from "@/lib/api/contracts";
import { encodeWav } from "@/lib/audio/wav-recorder";

import { makeMe, renderWithProviders } from "./helpers";

const me = () =>
  makeMe({
    active_tenant: {
      ...makeMe().active_tenant!,
      permissions: ["tenant.read", "voice_studio.view"],
    },
  });

const PROGRESS = {
  total_lines: 140,
  recorded: 2,
  usable: 1,
  failed: 1,
  usable_minutes: 0.1,
  min_lines_for_training: 120,
  ready_for_training: false,
};
const BASE: VoiceCloneProject = {
  id: "p1",
  name: "My call voice",
  language: "hi",
  status: "recording",
  script_version: "hi1",
  is_speaker: true,
  created_at: "2026-12-01T10:00:00Z",
  revoked_at: null,
  consent: {
    speaker_name: "Asha Verma",
    recorded_at: "2026-12-01T10:01:00Z",
    verification: "self_attested",
    duration_ms: 6000,
  },
  progress: PROGRESS,
  consent_code: null,
  lines: [
    {
      id: "hi1-001",
      text: "नमस्ते, मैं आपकी सहायक बोल रही हूँ।",
      recording: {
        line_id: "hi1-001",
        duration_ms: 3100,
        peak_dbfs: -6.2,
        rms_dbfs: -21,
        noise_dbfs: -68,
        snr_db: 47,
        clipped_pct: 0,
        verdict: "pass",
        issues: [],
        attempts: 1,
        updated_at: "2026-12-01T10:02:00Z",
      },
    },
    {
      id: "hi1-002",
      text: "नमस्कार! क्या मेरी बात श्रीमान शर्मा जी से हो रही है?",
      recording: {
        line_id: "hi1-002",
        duration_ms: 2500,
        peak_dbfs: 0,
        rms_dbfs: -8,
        noise_dbfs: -60,
        snr_db: 52,
        clipped_pct: 2.1,
        verdict: "fail",
        issues: ["Clipping: the voice is too loud for the mic. Move back or lower the input gain."],
        attempts: 2,
        updated_at: "2026-12-01T10:03:00Z",
      },
    },
    { id: "hi1-003", text: "शुभ प्रभात, आपका दिन मंगलमय हो।", recording: null },
  ],
};

function mock(project: VoiceCloneProject) {
  const fake = {
    list: vi.fn().mockResolvedValue({ items: [project], script_lines: 140 }),
    get: vi.fn().mockResolvedValue(project),
    statement: vi.fn().mockResolvedValue({
      statement: "मैं Asha Verma, … मेरा पुष्टि कोड है 1 2 3 4 5 6।",
      code: "123456",
    }),
    consent: vi.fn(),
    saveLine: vi.fn(),
    dataset: vi.fn(),
    revoke: vi.fn(),
  };
  vi.spyOn(api, "myVoice").mockReturnValue(fake as unknown as ReturnType<typeof api.myVoice>);
  return fake;
}

afterEach(() => vi.restoreAllMocks());

describe("WAV encoding for training data", () => {
  it("writes a valid 22.05 kHz mono 16-bit PCM header and clamps samples", async () => {
    const blob = encodeWav(new Float32Array([0, 0.5, -1, 2]), 22050);
    const v = new DataView(await blob.arrayBuffer());
    const tag = (o: number) => String.fromCharCode(...[0, 1, 2, 3].map((i) => v.getUint8(o + i)));
    expect([tag(0), tag(8), tag(12), tag(36)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
    expect(v.getUint16(22, true)).toBe(1);
    expect(v.getUint32(24, true)).toBe(22050);
    expect(v.getUint16(34, true)).toBe(16);
    expect(v.getUint32(40, true)).toBe(8);
    expect([v.getInt16(44, true), v.getInt16(48, true), v.getInt16(50, true)]).toEqual([
      0, -32768, 32767,
    ]);
  });
});

describe("My voice studio", () => {
  it("consent comes first: recording and saving are gated, every statement must be confirmed", async () => {
    mock({ ...BASE, status: "consent_pending", consent: null, consent_code: "123456", lines: [] });
    const user = userEvent.setup();
    renderWithProviders(<MyVoiceStudio projectId="p1" />, "online", { me: me() });
    const device = await screen.findByRole("region", { name: "Consent" });
    expect(within(device).getByRole("button", { name: "Record consent" })).toBeDisabled();
    expect(
      within(device).getByRole("button", { name: "Save consent and continue" }),
    ).toBeDisabled();
    await user.type(within(device).getByLabelText("Your full name"), "Asha Verma");
    await user.click(within(device).getByRole("button", { name: "Show my consent statement" }));
    expect(await within(device).findByText(/पुष्टि कोड है 1 2 3 4 5 6/)).toBeInTheDocument();
    expect(within(device).getAllByRole("checkbox")).toHaveLength(4);
    expect(within(device).getByRole("button", { name: "Record consent" })).toBeDisabled(); // mic not open
  });

  it("shows the line, measured quality and progress; export needs 20 usable lines", async () => {
    mock(BASE);
    renderWithProviders(<MyVoiceStudio projectId="p1" />, "online", { me: me() });
    // Opens on the first line needing work (the clipped one).
    const studio = await screen.findByRole("region", { name: "Recording studio" });
    expect(
      within(studio).getByText("नमस्कार! क्या मेरी बात श्रीमान शर्मा जी से हो रही है?"),
    ).toBeInTheDocument();
    expect(screen.getByText(/Clipping: the voice is too loud/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retake" })).toBeDisabled(); // microphone closed
    expect(screen.getByRole("button", { name: "Save take" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download training dataset" })).toBeDisabled();
    expect(screen.getByRole("meter", { name: "Toward training minimum" })).toHaveAttribute(
      "aria-valuetext",
      "1 / 120",
    );
    const list = screen.getByRole("list", { name: "Script lines" });
    expect(within(list).getAllByRole("button")).toHaveLength(3);
  });

  it("step 3: offers the free training kit, needs a file to install, and shows the installed voice", async () => {
    mock({
      ...BASE,
      model: {
        voice_id: "kvl0123456789abcdef0123",
        uploaded_at: "2026-12-01T12:00:00Z",
        base: "ljspeech",
        epoch: 2000,
        audio_minutes: 14.2,
        commercial: true,
        licence: "Speaker's own recordings with recorded consent (Asha Verma). Base: ljspeech",
      },
    });
    renderWithProviders(<MyVoiceStudio projectId="p1" />, "online", { me: me() });
    expect(await screen.findByRole("link", { name: "KVL training notebook" })).toHaveAttribute(
      "href",
      "/training/kvl_piper_train.ipynb",
    );
    expect(screen.getByRole("link", { name: "trainer script" })).toHaveAttribute(
      "href",
      "/training/kvl_train.py",
    );
    expect(screen.getByRole("button", { name: "Install my voice" })).toBeDisabled();
    const installed = screen.getByText(/Your voice is installed/).closest("[role=status]")!;
    expect(within(installed as HTMLElement).getByText("Real calls OK")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create a voice profile with my voice" }),
    ).toBeEnabled();
  });

  it("does not let anyone else record or download another person's voice", async () => {
    mock({ ...BASE, is_speaker: false, lines: undefined });
    renderWithProviders(<MyVoiceStudio projectId="p1" />, "online", { me: me() });
    expect(await screen.findByText(/Only they can record or download it/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Record/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Download training dataset" })).toBeNull();
  });

  it("lists projects with a full-page link to the studio", async () => {
    mock(BASE);
    renderWithProviders(<MyVoiceHome />, "online", { me: me() });
    expect(await screen.findByRole("link", { name: "My call voice" })).toHaveAttribute(
      "href",
      "/voice-studio/my-voice/p1",
    );
    expect(screen.getByText(/1\/140 usable lines/)).toBeInTheDocument();
  });
});
