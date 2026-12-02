import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { litLeds, octaveLevels, VoiceLab } from "@/features/voice-lab/voice-lab";
import { BUILT_IN_TEMPLATES, loadCustom } from "@/features/voice-lab/templates";
import { midiFromHz, nextCorrection, retuneAlpha, snapToScale } from "@/lib/audio/autotune";
import { compressorSettings, warmthCurve } from "@/lib/audio/voice-chain";

afterEach(() => window.localStorage.clear());

describe("auto-tune maths", () => {
  it("snaps to the nearest note of the key and scale", () => {
    expect(snapToScale(60.4, 0, "chromatic")).toBe(60);
    expect(snapToScale(60.9, 0, "major")).toBe(60); // C# is not in C major → nearest C
    expect(snapToScale(61.6, 0, "major")).toBe(62);
    expect(snapToScale(63.2, 9, "minor")).toBe(64); // A minor: D#→E
  });
  it("corrects toward the target at the retune speed; instant = full jump", () => {
    const hz = 440 * Math.pow(2, 0.3 / 12); // A4 + 30 cents
    const fast = nextCorrection({
      inHz: hz,
      manual: 0,
      key: 0,
      scale: "chromatic",
      speed: 0,
      previous: 0,
    });
    expect(fast).toBeCloseTo(-0.3, 1);
    const slow = nextCorrection({
      inHz: hz,
      manual: 0,
      key: 0,
      scale: "chromatic",
      speed: 100,
      previous: 0,
    });
    expect(slow).toBeLessThan(0);
    expect(slow).toBeGreaterThan(-0.05);
    expect(
      nextCorrection({ inHz: null, manual: 0, key: 0, scale: "major", speed: 50, previous: 1 }),
    ).toBeCloseTo(0.9);
    expect(retuneAlpha(0)).toBeGreaterThan(0.99);
    expect(midiFromHz(440)).toBeCloseTo(69);
  });
});

describe("voice chain helpers", () => {
  it("warmth 0 is linear (bypass) and >0 saturates", () => {
    const flat = warmthCurve(0, 5);
    expect([...flat]).toEqual([-1, -0.5, 0, 0.5, 1]);
    const hot = warmthCurve(1, 5);
    expect(hot[3]!).toBeGreaterThan(0.9); // 0.5 in → near full scale out
  });
  it("compression maps to bounded, real compressor settings", () => {
    expect(compressorSettings(0)).toMatchObject({ threshold: -6, ratio: 1, makeupDb: 0 });
    expect(compressorSettings(1)).toMatchObject({ threshold: -40, ratio: 10, makeupDb: 10 });
  });
  it("lights LEDs from measured band power", () => {
    expect(litLeds(0)).toBe(0);
    expect(litLeds(1)).toBe(16);
    expect(litLeds(0.5, 10)).toBe(5);
    const bins = new Float32Array(1024).fill(-Infinity);
    expect(octaveLevels(bins, 48000, 2048).every((v) => v === 0)).toBe(true); // silence → unlit
    bins.fill(-25);
    expect(octaveLevels(bins, 48000, 2048)[4]).toBeCloseTo(1);
  });
});

describe("Voice Lab templates", () => {
  it("has original built-in templates including auto-tune ones", () => {
    const names = BUILT_IN_TEMPLATES.map((t) => t.name);
    expect(names).toEqual(
      expect.arrayContaining(["Natural", "Phone clear", "Pop auto-tune", "Hard tune (robotic)"]),
    );
    expect(BUILT_IN_TEMPLATES.find((t) => t.id === "hard-tune")!.settings.autotune).toMatchObject({
      on: true,
      speed: 0,
    });
  });

  it("applying a template moves the real knobs; custom templates save in this browser", async () => {
    const user = userEvent.setup();
    render(<VoiceLab />);
    const device = screen.getByRole("region", { name: "Voice Lab" });
    await user.selectOptions(within(device).getByLabelText("Template"), "phone-clear");
    expect(within(device).getByRole("slider", { name: "Low" })).toHaveAttribute(
      "aria-valuenow",
      "-8",
    );
    expect(within(device).getByRole("slider", { name: "Compression" })).toHaveAttribute(
      "aria-valuenow",
      "45",
    );
    await user.selectOptions(within(device).getByLabelText("Template"), "pop-tune");
    expect(within(device).getByRole("button", { name: "Auto-tune on" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    const pitch = within(device).getByRole("slider", { name: "Pitch" });
    pitch.focus();
    await user.keyboard("{ArrowUp}");
    expect(within(device).getByText(/modified/)).toBeInTheDocument();
    await user.type(within(device).getByLabelText("New template name"), "My call voice");
    await user.click(within(device).getByRole("button", { name: "Save as template" }));
    expect(within(device).getByRole("status")).toHaveTextContent(
      "Saved “My call voice” in this browser.",
    );
    const saved = loadCustom();
    expect(saved).toHaveLength(1);
    expect(saved[0]!.settings.pitch).toBe(1);
    expect(saved[0]!.settings.autotune.on).toBe(true);
  });

  it("recording and monitoring need a live microphone (nothing fake)", () => {
    render(<VoiceLab />);
    const device = screen.getByRole("region", { name: "Voice Lab" });
    expect(within(device).getByRole("button", { name: "Record" })).toBeDisabled();
    expect(within(device).getByText("No recordings yet.")).toBeInTheDocument();
    expect(
      within(device).getByRole("img", { name: "Output equalizer: No signal" }),
    ).toBeInTheDocument();
    expect(within(device).getByRole("meter", { name: "Gain reduction" })).toHaveAttribute(
      "aria-valuetext",
      "—",
    );
  });
});
