import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import { BUILT_IN_TEMPLATES, loadCustom } from "@/features/voice-lab/templates";
import { VoiceLab } from "@/features/voice-lab/voice-lab";
import { characterSettings, effectSettings } from "@/lib/audio/voice-chain";

afterEach(() => window.localStorage.clear());

/** Runs the real pitch-shifter worklet source with a minimal AudioWorklet global scope. */
function loadShifter(rate = 48000) {
  const src = readFileSync(join(process.cwd(), "public/worklets/kvl-pitch-shifter.js"), "utf8");
  // The worklet source is a trusted file from this repo, evaluated as it would be in a worklet.
  let Proc: (new () => { process: (...a: unknown[]) => boolean }) | null = null;
  new Function("AudioWorkletProcessor", "registerProcessor", "sampleRate", src)(
    class {},
    (_name: string, cls: typeof Proc) => {
      Proc = cls;
    },
    rate,
  );
  return new Proc!();
}

describe("pitch shifter (regression: voice cut in and out)", () => {
  it("keeps a constant level while shifting pitch: no pulsing between windows", () => {
    const shifter = loadShifter();
    const block = 128;
    const levels: number[] = [];
    // A steady input: any change in output level is the shifter's own pulsing.
    for (let b = 0; b < 400; b++) {
      const input = new Float32Array(block).fill(0.5);
      const out = [new Float32Array(block)];
      shifter.process([[input]], [out], {
        ratio: new Float32Array([0.8]), // ~4 semitones down
        gain: new Float32Array([1]),
      });
      if (b > 40) levels.push(...out[0]!); // after the 100 ms buffer has filled
    }
    const min = Math.min(...levels);
    const max = Math.max(...levels);
    // sin² windows sum to 1 → flat. The old sin windows swung between 0.5 and ~0.71.
    expect(min).toBeCloseTo(0.5, 3);
    expect(max).toBeCloseTo(0.5, 3);
  });

  it("passes the voice through at unity level when pitch is unchanged", () => {
    const shifter = loadShifter();
    let last = 0;
    for (let b = 0; b < 100; b++) {
      const out = [new Float32Array(128)];
      shifter.process([[new Float32Array(128).fill(0.25)]], [out], {
        ratio: new Float32Array([1]),
        gain: new Float32Array([1]),
      });
      last = out[0]![127]!;
    }
    expect(last).toBeCloseTo(0.25, 5);
  });
});

describe("voice character and effects mapping", () => {
  it("maps soft ↔ hard to a real tilt and top roll-off", () => {
    const neutral = characterSettings({ tone: 0, body: 0, deess: 0, phone: false });
    expect(neutral).toEqual({
      bodyDb: 0,
      tiltDb: 0,
      rolloffHz: 20000,
      deessDb: -0,
      phoneLowHz: 20,
      phoneHighHz: 20000,
    });
    const soft = characterSettings({ tone: -100, body: 0, deess: 0, phone: false });
    expect(soft.tiltDb).toBe(-8);
    expect(soft.rolloffHz).toBeLessThan(6000);
    const hard = characterSettings({ tone: 100, body: 100, deess: 100, phone: true });
    expect(hard).toMatchObject({
      tiltDb: 8,
      rolloffHz: 20000,
      bodyDb: 6,
      deessDb: -10,
      phoneLowHz: 300,
      phoneHighHz: 3400,
    });
    // Out-of-range values are clamped, never passed to the audio graph.
    expect(characterSettings({ tone: 500, body: -500, deess: 900, phone: false })).toMatchObject({
      tiltDb: 8,
      bodyDb: -6,
      deessDb: -10,
    });
  });

  it("keeps echo feedback below 1 so echoes always fade out", () => {
    expect(effectSettings({ double: 0, echo: 0, echoMs: 280 })).toMatchObject({
      doubleMix: 0,
      echoMix: 0,
      echoSeconds: 0.28,
    });
    const max = effectSettings({ double: 100, echo: 100, echoMs: 5000 });
    expect(max.echoFeedback).toBeLessThan(1);
    expect(max.echoSeconds).toBe(0.9);
    expect(max.doubleMix).toBeCloseTo(0.8);
  });
});

describe("voice design templates", () => {
  it("offers soft, hard, call-center, multi-voice and echo designs", () => {
    const byId = Object.fromEntries(BUILT_IN_TEMPLATES.map((t) => [t.id, t.settings]));
    expect(byId.soft!.character.tone).toBeLessThan(0);
    expect(byId.hard!.character.tone).toBeGreaterThan(0);
    expect(byId["call-agent"]!.character.phone).toBe(true);
    expect(byId.multi!.effects.double).toBeGreaterThan(0);
    expect(byId.announcer!.effects.echo).toBeGreaterThan(0);
    // Older templates stay neutral for the new sections.
    expect(byId.natural!.character).toEqual({ tone: 0, body: 0, deess: 0, phone: false });
  });

  it("loads templates saved before character/effects existed with neutral values", () => {
    window.localStorage.setItem(
      "kvl.voiceLab.templates.v1",
      JSON.stringify([
        {
          id: "custom-1",
          name: "Old one",
          description: "",
          builtIn: false,
          settings: { pitch: 2, eq: {}, warmth: 0, compression: 10, room: 0 },
        },
      ]),
    );
    const [old] = loadCustom();
    expect(old!.settings.pitch).toBe(2);
    expect(old!.settings.character).toEqual({ tone: 0, body: 0, deess: 0, phone: false });
    expect(old!.settings.effects).toEqual({ double: 0, echo: 0, echoMs: 280 });
  });

  it("applies a template to the new knobs and the phone-line switch", async () => {
    const user = userEvent.setup();
    render(<VoiceLab />);
    const lab = screen.getByRole("region", { name: "Voice Lab" });
    await user.selectOptions(within(lab).getByLabelText("Template"), "soft");
    expect(within(lab).getByRole("slider", { name: "Soft / Hard" })).toHaveAttribute(
      "aria-valuenow",
      "-60",
    );
    await user.selectOptions(within(lab).getByLabelText("Template"), "call-agent");
    expect(within(lab).getByRole("button", { name: /Phone line on/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.selectOptions(within(lab).getByLabelText("Template"), "multi");
    expect(within(lab).getByRole("slider", { name: "Double" })).toHaveAttribute(
      "aria-valuenow",
      "75",
    );
    await user.click(within(lab).getByRole("button", { name: "Phone line off" }));
    expect(within(lab).getByText(/modified/)).toBeInTheDocument();
  });
});
