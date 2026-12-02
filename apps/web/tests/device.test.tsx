import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { LedMeter } from "@/components/device/device";
import { NetworkDevice } from "@/features/dialer/network-device";
import type { Softphone } from "@/features/dialer/use-softphone";
import { Knob } from "@/components/device/knob";
import { DEFAULT_VOICE_KNOBS, type VoiceKnobs, VoiceDevice } from "@/features/voice/voice-device";
import { dbfs, detectPitch, meterLevel, noteFromHz, ratioFromSemitones } from "@/lib/audio/pitch";

const SR = 48_000;
function tone(hz: number, amp = 0.3, n = 2048, harmonics = false) {
  const b = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const t = i / SR;
    b[i] = amp * Math.sin(2 * Math.PI * hz * t);
    if (harmonics)
      b[i]! +=
        amp * 0.5 * Math.sin(4 * Math.PI * hz * t) + amp * 0.3 * Math.sin(6 * Math.PI * hz * t);
  }
  return b;
}

describe("pitch detection (real signal maths)", () => {
  it.each([82.41, 110, 196, 220, 261.63, 440])("finds %s Hz within 1%%", (hz) => {
    const p = detectPitch(tone(hz), SR)!;
    expect(Math.abs(p.hz - hz) / hz).toBeLessThan(0.01);
    expect(p.clarity).toBeGreaterThan(0.9);
  });

  it("does not jump an octave on a voice-like harmonic signal", () => {
    const p = detectPitch(tone(150, 0.3, 2048, true), SR)!;
    expect(Math.abs(p.hz - 150)).toBeLessThan(2);
  });

  it("reports nothing for silence or noise", () => {
    expect(detectPitch(new Float32Array(2048), SR)).toBeNull();
    const noise = new Float32Array(2048).map(() => Math.random() * 0.6 - 0.3);
    expect(detectPitch(noise, SR)).toBeNull();
  });

  it("names notes and cents", () => {
    expect(noteFromHz(440)).toMatchObject({ name: "A", octave: 4, cents: 0 });
    expect(noteFromHz(261.63)).toMatchObject({ name: "C", octave: 4 });
    expect(noteFromHz(370)).toMatchObject({ name: "F#", octave: 4 });
    expect(noteFromHz(446).cents).toBe(23);
  });

  it("converts levels and semitones", () => {
    expect(dbfs(1)).toBe(0);
    expect(dbfs(0)).toBe(-Infinity);
    expect(meterLevel(-30)).toBeCloseTo(0.5);
    expect(meterLevel(-Infinity)).toBe(0);
    expect(ratioFromSemitones(12)).toBeCloseTo(2);
    expect(ratioFromSemitones(-12)).toBeCloseTo(0.5);
  });
});

function Harness({ initial = 0 }: { initial?: number }) {
  const [v, setV] = useState(initial);
  return (
    <Knob
      label="Pitch"
      value={v}
      min={-12}
      max={12}
      step={1}
      defaultValue={0}
      bipolar
      onChange={setV}
      format={(x) => `${x} st`}
    />
  );
}

describe("Knob", () => {
  it("is an accessible slider driven by the keyboard", () => {
    render(<Harness />);
    const k = screen.getByRole("slider", { name: "Pitch" });
    expect(k).toHaveAttribute("aria-valuenow", "0");
    fireEvent.keyDown(k, { key: "ArrowUp" });
    fireEvent.keyDown(k, { key: "ArrowUp" });
    expect(k).toHaveAttribute("aria-valuenow", "2");
    expect(k).toHaveAttribute("aria-valuetext", "2 st");
    fireEvent.keyDown(k, { key: "End" });
    expect(k).toHaveAttribute("aria-valuenow", "12");
    fireEvent.keyDown(k, { key: "ArrowUp" }); // clamped
    expect(k).toHaveAttribute("aria-valuenow", "12");
    fireEvent.keyDown(k, { key: "Home" });
    expect(k).toHaveAttribute("aria-valuenow", "-12");
    fireEvent.doubleClick(k); // reset to default
    expect(k).toHaveAttribute("aria-valuenow", "0");
  });

  it("turns when dragged upward", () => {
    render(<Harness />);
    const k = screen.getByRole("slider", { name: "Pitch" });
    k.setPointerCapture = () => undefined;
    fireEvent.pointerDown(k, { clientX: 0, clientY: 100, pointerId: 1 });
    fireEvent.pointerMove(k, { clientX: 0, clientY: 50, pointerId: 1 }); // 50 px up
    fireEvent.pointerUp(k, { pointerId: 1 });
    expect(Number(k.getAttribute("aria-valuenow"))).toBe(6); // 24 range / 200 px × 50 px
  });
});

describe("LedMeter", () => {
  it("shows no signal honestly", () => {
    render(<LedMeter label="Input level" level={null} />);
    expect(screen.getByRole("meter", { name: "Input level" })).toHaveAttribute(
      "aria-valuetext",
      "No signal",
    );
  });
});

describe("AI Voice device", () => {
  function VoiceHarness({ onValue }: { onValue: (v: VoiceKnobs) => void }) {
    const [v, setV] = useState(DEFAULT_VOICE_KNOBS);
    return (
      <VoiceDevice
        value={v}
        onChange={(n) => {
          setV(n);
          onValue(n);
        }}
      />
    );
  }

  it("maps each knob to a real per-call setting and offers no pitch", () => {
    let last = DEFAULT_VOICE_KNOBS;
    render(<VoiceHarness onValue={(v) => (last = v)} />);
    const speed = screen.getByRole("slider", { name: "Speed" });
    fireEvent.keyDown(speed, { key: "ArrowUp" });
    expect(speed).toHaveAttribute("aria-valuetext", "1.05×");
    const vol = screen.getByRole("slider", { name: "Volume" });
    fireEvent.keyDown(vol, { key: "Home" });
    expect(last).toMatchObject({ voice_speed: 1.05, output_gain_db: -12, voice_stability: 0.5 });
    fireEvent.keyDown(screen.getByRole("slider", { name: "Stability" }), { key: "End" });
    expect(last.voice_stability).toBe(1);
    expect(screen.queryByRole("slider", { name: /pitch/i })).toBeNull();
    expect(screen.getByRole("link", { name: "Voice Lab" })).toHaveAttribute("href", "/voice/lab");
  });
});

describe("Network device", () => {
  const phone = (over: Partial<Softphone> = {}) =>
    ({
      state: "ready",
      inCall: false,
      edge: "roaming",
      connectedEdge: null,
      stats: null,
      levels: null,
      warnings: [],
      micGainDb: 0,
      speakerGainDb: 0,
      setEdge: vi.fn(),
      setMicGainDb: vi.fn(),
      setSpeakerGainDb: vi.fn(),
      ...over,
    }) as unknown as Softphone;

  it("shows no numbers without a call, and the edge knob picks a real Twilio edge", () => {
    const p = phone();
    render(<NetworkDevice softphone={p} />);
    expect(screen.getByText("No call")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(4);
    const edge = screen.getByRole("slider", { name: "Edge" });
    expect(edge).toHaveAttribute("aria-valuetext", "Auto (nearest)");
    fireEvent.keyDown(edge, { key: "ArrowUp" });
    expect(p.setEdge).toHaveBeenCalledWith("singapore");
  });

  it("shows live SDK stats, levels and warnings during a call; edge is locked", () => {
    const p = phone({
      state: "connected",
      inCall: true,
      connectedEdge: "singapore",
      stats: { rttMs: 412, jitterMs: 12, mos: 4.3, lossPct: 0.4 },
      levels: { input: 0.5, output: 0.25 },
      warnings: ["high-rtt"],
    });
    render(<NetworkDevice softphone={p} />);
    expect(screen.getByText("Live · singapore")).toBeInTheDocument();
    expect(screen.getByText("412")).toBeInTheDocument();
    expect(screen.getByText("4.30")).toBeInTheDocument();
    expect(screen.getByText(/High round-trip time/)).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Your mic" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByRole("slider", { name: "Edge" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.keyDown(screen.getByRole("slider", { name: "Speaker" }), { key: "ArrowDown" });
    expect(p.setSpeakerGainDb).toHaveBeenCalledWith(-1);
  });
});
