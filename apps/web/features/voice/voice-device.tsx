"use client";

import Link from "next/link";

import { Device } from "@/components/device/device";
import { Knob } from "@/components/device/knob";

/** Values sent with an AI call; the API validates the same ranges. */
export interface VoiceKnobs {
  voice_speed: number;
  voice_stability: number;
  voice_similarity: number;
  voice_style: number;
  output_gain_db: number;
}

export const DEFAULT_VOICE_KNOBS: VoiceKnobs = {
  voice_speed: 1,
  voice_stability: 0.5,
  voice_similarity: 0.75,
  voice_style: 0,
  output_gain_db: 0,
};

const pct = (v: number) => `${Math.round(v * 100)}%`;

/**
 * AI voice "device": every knob maps to a real per-call setting. Speed, stability,
 * similarity and style go to ElevenLabs `voice_settings`; Volume is gain the engine
 * applies to the call audio. There is no pitch knob: the provider has no pitch control.
 */
export function VoiceDevice({
  value,
  onChange,
  disabled,
}: {
  value: VoiceKnobs;
  onChange: (next: VoiceKnobs) => void;
  disabled?: boolean;
}) {
  const set = (k: keyof VoiceKnobs) => (v: number) => onChange({ ...value, [k]: v });
  return (
    <Device
      title="AI Voice"
      subtitle="Applied to this call: speed, character and volume of the AI voice."
    >
      <div className="grid grid-cols-2 justify-items-center gap-x-2 gap-y-4 sm:grid-cols-5">
        <Knob
          label="Speed"
          size={68}
          value={value.voice_speed}
          min={0.7}
          max={1.2}
          step={0.05}
          defaultValue={1}
          onChange={set("voice_speed")}
          format={(v) => `${v.toFixed(2)}×`}
          minLabel="Slow"
          maxLabel="Fast"
          disabled={disabled}
        />
        <Knob
          label="Stability"
          size={68}
          value={value.voice_stability}
          min={0}
          max={1}
          step={0.05}
          defaultValue={0.5}
          onChange={set("voice_stability")}
          format={pct}
          minLabel="Lively"
          maxLabel="Steady"
          disabled={disabled}
        />
        <Knob
          label="Similarity"
          size={68}
          value={value.voice_similarity}
          min={0}
          max={1}
          step={0.05}
          defaultValue={0.75}
          onChange={set("voice_similarity")}
          format={pct}
          minLabel="Loose"
          maxLabel="Close"
          disabled={disabled}
        />
        <Knob
          label="Style"
          size={68}
          value={value.voice_style}
          min={0}
          max={1}
          step={0.05}
          defaultValue={0}
          onChange={set("voice_style")}
          format={pct}
          minLabel="Plain"
          maxLabel="Bold"
          disabled={disabled}
        />
        <Knob
          label="Volume"
          size={68}
          value={value.output_gain_db}
          min={-12}
          max={6}
          step={1}
          defaultValue={0}
          bipolar
          onChange={set("output_gain_db")}
          format={(v) => `${v > 0 ? "+" : ""}${v} dB`}
          minLabel="−12"
          maxLabel="+6"
          disabled={disabled}
        />
      </div>
      <p className="mt-4 text-[11px] text-[var(--dev-muted)]">
        Style above 0 can add latency. Pitch is not adjustable for live calls (the voice provider
        has no pitch control); try pitch in the{" "}
        <Link href="/voice/lab" className="text-[var(--dev-readout)] underline">
          Voice Lab
        </Link>
        .
      </p>
    </Device>
  );
}
