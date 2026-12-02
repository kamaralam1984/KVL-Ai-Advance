import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProfileBuilder } from "@/features/voice-studio/profile-builder";
import { VoiceStudio } from "@/features/voice-studio/voice-studio";
import { api } from "@/lib/api/client";
import type {
  CatalogVoice,
  VoiceCatalog,
  VoiceProfileDetail,
  VoiceProvider,
} from "@/lib/api/contracts";

import { makeMe, renderWithProviders } from "./helpers";

const ALL = [
  "tenant.read",
  "voice_studio.view",
  "voice_studio.preview",
  "voice_studio.manage",
  "voice_studio.publish",
  "voice_studio.settings",
];
const me = (perms = ALL) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const range = (min: number, max: number, def: number, label: string) => ({
  min,
  max,
  default: def,
  step: 0.01,
  unit: "",
  label,
  help: "",
});
const FLASH = {
  model_key: "eleven_flash_v2_5",
  display_name: "Flash v2.5",
  languages: ["en", "hi"],
  streaming: true,
  runtime_compatible: true,
  latency_class: "lowest",
  settings: {
    speed: range(0.7, 1.2, 1, "Speed"),
    stability: range(0, 1, 0.5, "Stability"),
    similarity_boost: range(0, 1, 0.75, "Similarity"),
    style: range(0, 1, 0, "Style"),
  },
  gain: { ...range(-12, 6, 0, "Volume"), step: 0.5, unit: "dB" },
  output_formats: ["ulaw_8000", "pcm_16000", "mp3_44100_128"],
  pitch: false,
  pronunciation: false,
  notes: [],
  runtime_default: true,
};
const PROVIDER: VoiceProvider = {
  key: "elevenlabs",
  display_name: "ElevenLabs",
  configured: true,
  verified: false,
  secret_reference: "ELEVENLABS_API_KEY",
  reason: null,
  enabled: true,
  allowed_models: ["eleven_flash_v2_5"],
  default_model: "eleven_flash_v2_5",
  platform_allowed_models: ["eleven_flash_v2_5"],
  catalog: {
    refreshed_at: "2026-12-01T09:00:00Z",
    ok: true,
    error_code: null,
    voice_count: 1,
    duration_ms: 120,
  },
  models: [FLASH],
  transports: {
    twilio_media_streams: {
      label: "Twilio Media Streams (phone)",
      formats: ["ulaw_8000"],
      streaming: true,
    },
  },
  output_formats: {
    ulaw_8000: {
      key: "ulaw_8000",
      encoding: "mulaw",
      sample_rate: 8000,
      channels: 1,
      telephony: true,
      preview: true,
    },
    pcm_16000: {
      key: "pcm_16000",
      encoding: "pcm16",
      sample_rate: 16000,
      channels: 1,
      telephony: false,
      preview: true,
    },
    mp3_44100_128: {
      key: "mp3_44100_128",
      encoding: "mp3",
      sample_rate: 44100,
      channels: 1,
      telephony: false,
      preview: true,
    },
  },
};
const ASHA: CatalogVoice = {
  voice_id: "VoiceAsha1",
  name: "Asha",
  category: "premade",
  description: "Warm, clear",
  labels: { gender: "female", accent: "indian" },
  languages: [{ language: "hi", locale: "hi-IN", accent: null, model_id: "eleven_flash_v2_5" }],
  models: [],
  has_sample: true,
  provider: "elevenlabs",
  status: "available",
  verified_at: "2026-12-01T09:00:00Z",
  favorite: false,
};
const CATALOG: VoiceCatalog = {
  items: [ASHA],
  total: 1,
  facets: { languages: ["hi"], genders: ["female"], accents: ["indian"] },
  refresh: {
    configured: true,
    reason: null,
    refreshed_at: "2026-12-01T09:00:00Z",
    ok: true,
    error_code: null,
    duration_ms: 100,
    ttl_s: 3600,
  },
  policy: "Only the provider's premade voices are offered. Voice cloning is not available.",
};
const PROFILE: VoiceProfileDetail = {
  id: "p1",
  name: "Asha formal",
  description: null,
  status: "draft",
  draft_revision: 2,
  published_version_id: null,
  published_version_number: null,
  draft_differs_from_published: true,
  validation_status: null,
  validated_current_draft: false,
  voice_name: "Asha",
  language: "hi",
  model: "eleven_flash_v2_5",
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T09:00:00Z",
  configuration: {
    schema_version: 1,
    provider: "elevenlabs",
    model: "eleven_flash_v2_5",
    voice_id: "VoiceAsha1",
    voice_name: "Asha",
    language: "hi",
    settings: { speed: 1, stability: 0.5, similarity_boost: 0.75, style: 0 },
    gain_db: 0,
    output: { format: "ulaw_8000", transport: "twilio_media_streams", streaming: true },
    preview_text: "",
  },
  validation_report: null,
};

function mockStudio(over: Record<string, unknown> = {}) {
  const fake = {
    overview: vi.fn().mockResolvedValue({
      catalog_voices: 1,
      profiles: { draft: 1 },
      profiles_needing_attention: 0,
      providers: [PROVIDER],
      preview: {
        enabled: true,
        used_24h: 3,
        failed_24h: 0,
        limit_24h: 100,
        remaining: 97,
        max_text_length: 300,
        retention_s: 0,
      },
      recent: [],
    }),
    providers: vi.fn().mockResolvedValue([PROVIDER]),
    catalog: vi.fn().mockResolvedValue(CATALOG),
    favorite: vi.fn().mockResolvedValue(undefined),
    sample: vi.fn(),
    usage: vi.fn().mockResolvedValue({
      enabled: true,
      used_24h: 0,
      failed_24h: 0,
      limit_24h: 100,
      remaining: 100,
      max_text_length: 300,
      retention_s: 0,
    }),
    preview: vi
      .fn()
      .mockResolvedValue(
        new Response(new Blob(["RIFF"]), { headers: { "content-type": "audio/wav" } }),
      ),
    list: vi.fn().mockResolvedValue([PROFILE]),
    get: vi.fn().mockResolvedValue(PROFILE),
    create: vi.fn().mockResolvedValue(PROFILE),
    save: vi.fn().mockResolvedValue({ ...PROFILE, draft_revision: 3 }),
    validate: vi.fn().mockResolvedValue(PROFILE),
    versions: vi.fn().mockResolvedValue([]),
    publish: vi.fn(),
    bindable: vi.fn().mockResolvedValue([]),
    ...over,
  };
  vi.spyOn(api, "voiceStudio").mockReturnValue(
    fake as unknown as ReturnType<typeof api.voiceStudio>,
  );
  return fake;
}

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

describe("Voice Studio", () => {
  it("is hidden without voice studio access", () => {
    mockStudio();
    renderWithProviders(<VoiceStudio />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText("Voice Studio isn't available for your role")).toBeInTheDocument();
  });

  it("overview shows measured counts and the provider state only", async () => {
    mockStudio();
    renderWithProviders(<VoiceStudio />, "online", { me: me() });
    expect(await screen.findByText("3 / 100")).toBeInTheDocument();
    expect(screen.getByText("Not verified")).toBeInTheDocument();
    expect(screen.getByText(/Pitch control is not offered/)).toBeInTheDocument();
  });

  it("catalog filters by real facets and toggles favourites", async () => {
    window.history.replaceState(null, "", "/voice-studio?tab=catalog");
    const fake = mockStudio();
    const user = userEvent.setup();
    renderWithProviders(<VoiceStudio />, "online", { me: me() });
    const card = (await screen.findByText("Asha")).closest("li")!;
    expect(within(card).getByText("Hindi (hi-IN)")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Language"), "hi");
    await waitFor(() =>
      expect(String(fake.catalog.mock.calls.at(-1)![0])).toContain("language=hi"),
    );
    const fresh = (await screen.findByText("Asha")).closest("li")!;
    await user.click(within(fresh).getByRole("button", { name: "Add Asha to favorites" }));
    expect(fake.favorite).toHaveBeenCalledWith("VoiceAsha1", true);
  });

  it("explains a missing provider key instead of showing voices", async () => {
    window.history.replaceState(null, "", "/voice-studio?tab=catalog");
    mockStudio({
      catalog: vi.fn().mockResolvedValue({
        ...CATALOG,
        items: [],
        total: 0,
        refresh: {
          ...CATALOG.refresh,
          configured: false,
          reason: "ELEVENLABS_API_KEY is not set on the server.",
        },
      }),
    });
    renderWithProviders(<VoiceStudio />, "online", { me: me() });
    expect(await screen.findByText("No voice provider key")).toBeInTheDocument();
  });
});

describe("Voice profile builder", () => {
  it("offers only declared controls (no pitch) and saves knob changes with the revision", async () => {
    const fake = mockStudio();
    renderWithProviders(<ProfileBuilder profileId="p1" />, "online", { me: me() });
    const speed = await screen.findByRole("slider", { name: "Speed" });
    expect(screen.queryByRole("slider", { name: /pitch/i })).toBeNull();
    expect(screen.getByRole("slider", { name: "Volume" })).toBeInTheDocument();
    expect(screen.getByText(/No pitch knob/)).toBeInTheDocument();
    fireEvent.keyDown(speed, { key: "ArrowUp" });
    expect(speed).toHaveAttribute("aria-valuenow", "1.01");
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(fake.save).toHaveBeenCalled());
    const [id, rev, cfg] = fake.save.mock.calls[0]!;
    expect(id).toBe("p1");
    expect(rev).toBe(2);
    expect((cfg as { settings: { speed: number } }).settings.speed).toBe(1.01);
  });

  it("flags formats that phone calls cannot use", async () => {
    mockStudio();
    const user = userEvent.setup();
    renderWithProviders(<ProfileBuilder profileId="p1" />, "online", { me: me() });
    expect(await screen.findByText(/Compatible with phone calls/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Output format"), "mp3_44100_128");
    expect(screen.getByText(/Not compatible with phone calls/)).toBeInTheDocument();
  });

  it("generates a telephone preview with the current (unsaved) settings and can stop it", async () => {
    const fake = mockStudio();
    const created = vi.fn(() => "blob:preview");
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }),
    );
    class FakeAudio {
      currentTime = 0;
      duration = 1.5;
      paused = false;
      onended: (() => void) | null = null;
      play = vi.fn().mockResolvedValue(undefined);
      pause = vi.fn();
    }
    vi.stubGlobal("Audio", FakeAudio);
    const user = userEvent.setup();
    renderWithProviders(<ProfileBuilder profileId="p1" />, "online", { me: me() });
    await user.click(await screen.findByRole("button", { name: "Generate & play" }));
    await screen.findByRole("button", { name: "Stop" });
    const body = fake.preview.mock.calls[0]![0] as Record<string, unknown>;
    expect(body).toMatchObject({ output: "telephone", voice_id: "VoiceAsha1", language: "hi" });
    expect(created).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(screen.getByRole("button", { name: "Generate & play" })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("explains why preview and publish are unavailable", async () => {
    mockStudio();
    renderWithProviders(<ProfileBuilder profileId="p1" />, "online", {
      me: me(["tenant.read", "voice_studio.view", "voice_studio.manage"]),
    });
    expect(await screen.findByRole("button", { name: "Generate & play" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });
});

describe("Self-hosted voices (KVL Local)", () => {
  const LOCAL: VoiceProvider = {
    ...PROVIDER,
    key: "kvl_local",
    display_name: "KVL Local (self-hosted)",
    secret_reference: "KVL_TTS_TOKEN",
    allowed_models: ["piper"],
    default_model: "piper",
    platform_allowed_models: ["piper"],
    models: [
      {
        ...FLASH,
        model_key: "piper",
        display_name: "Piper (CPU, self-hosted)",
        languages: ["hi", "en"],
        settings: {
          speed: {
            min: 0.7,
            max: 1.3,
            default: 1,
            step: 0.01,
            unit: "x",
            label: "Speed",
            help: "",
          },
          stability: {
            min: 0,
            max: 1,
            default: 0.5,
            step: 0.01,
            unit: "",
            label: "Steadiness",
            help: "",
          },
        },
        output_formats: ["ulaw_8000", "pcm_16000"],
        notes: ["Runs on this server's CPU: no per-character cost."],
      },
    ],
  };
  const ROHAN: CatalogVoice = {
    ...ASHA,
    voice_id: "piperhirohan",
    name: "Rohan (Hindi)",
    category: "self_hosted",
    provider: "kvl_local",
    has_sample: false,
    licence: "Dataset: CC BY-NC-SA 4.0 (non-commercial)",
    commercial: false,
    source: "builtin",
  };

  it("switches the voice engine, filters voices by engine and warns about evaluation-only licences", async () => {
    const fake = mockStudio({
      providers: vi.fn().mockResolvedValue([PROVIDER, LOCAL]),
      catalog: vi.fn().mockResolvedValue({ ...CATALOG, items: [ASHA, ROHAN] }),
    });
    const user = userEvent.setup();
    renderWithProviders(<ProfileBuilder profileId="p1" />, "online", { me: me() });
    const voice = await screen.findByLabelText("Voice (provider catalog)");
    expect(within(voice).queryByRole("option", { name: "Rohan (Hindi)" })).toBeNull();
    await user.selectOptions(screen.getByLabelText("Voice engine"), "kvl_local");
    expect(screen.getByText("Runs on your own server: no per-character cost.")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Voice (provider catalog)"), "piperhirohan");
    expect(screen.getByText(/Evaluation only — Dataset: CC BY-NC-SA/)).toBeInTheDocument();
    expect(screen.getByRole("slider", { name: "Steadiness" })).toBeInTheDocument();
    expect(screen.queryByRole("slider", { name: "Similarity" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(fake.save).toHaveBeenCalled());
    const cfg = fake.save.mock.calls[0]![2] as {
      provider: string;
      model: string;
      voice_id: string;
    };
    expect(cfg).toMatchObject({ provider: "kvl_local", model: "piper", voice_id: "piperhirohan" });
  });
});
