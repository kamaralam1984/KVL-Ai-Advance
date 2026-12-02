"use client";

import { Device, Lamp, LedMeter, Readout } from "@/components/device/device";
import { Knob } from "@/components/device/knob";

import { EDGES, type Softphone } from "./use-softphone";

/**
 * Softphone "network + audio" device. Readouts come from the Twilio Voice SDK's live
 * WebRTC stats (`sample`, once per second) and levels (`volume`); with no call they show
 * "—". The Edge knob picks Twilio's network entry point (applied from the next call);
 * Mic/Speaker knobs are real gain stages inserted into the call audio.
 */

const WARNING_TEXT: Record<string, string> = {
  "high-rtt": "High round-trip time",
  "high-jitter": "High jitter",
  "high-packet-loss": "Packet loss",
  "high-packets-lost-fraction": "Packet loss",
  "low-mos": "Low call quality (MOS)",
  "constant-audio-input-level": "Microphone looks silent",
  "constant-audio-output-level": "No audio from the other side",
  "ice-connectivity-lost": "Network connection lost",
};

const tone = (v: number | null, warn: number, bad: number, higherIsBetter = false) => {
  if (v === null) return undefined;
  if (higherIsBetter) return v >= warn ? "ok" : v >= bad ? "warn" : "bad";
  return v <= warn ? "ok" : v <= bad ? "warn" : "bad";
};

export function NetworkDevice({ softphone }: { softphone: Softphone }) {
  const s = softphone.stats;
  const inCall = softphone.inCall;
  const edgeIndex = Math.max(
    0,
    EDGES.findIndex((e) => e.id === softphone.edge),
  );
  const quality = s?.mos ?? null;
  return (
    <Device
      title="Network"
      subtitle="Live softphone call quality and audio levels"
      status={
        <Lamp
          on={softphone.state === "connected"}
          label={
            softphone.state === "connected"
              ? `Live · ${softphone.connectedEdge ?? "edge ?"}`
              : "No call"
          }
          tone={quality !== null && quality < 3.5 ? "warn" : "ok"}
        />
      }
    >
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Readout
          label="RTT"
          value={s?.rttMs != null ? String(s.rttMs) : null}
          unit="ms"
          tone={tone(s?.rttMs ?? null, 200, 400)}
        />
        <Readout
          label="Jitter"
          value={s?.jitterMs != null ? String(s.jitterMs) : null}
          unit="ms"
          tone={tone(s?.jitterMs ?? null, 30, 60)}
        />
        <Readout
          label="Loss"
          value={s?.lossPct != null ? s.lossPct.toFixed(1) : null}
          unit="%"
          tone={tone(s?.lossPct ?? null, 1, 3)}
        />
        <Readout
          label="MOS"
          value={quality !== null ? quality.toFixed(2) : null}
          tone={tone(quality, 4, 3.5, true)}
        />
      </div>
      <div className="mt-3 grid grid-cols-1 gap-2">
        <LedMeter label="Your mic" level={softphone.levels ? softphone.levels.input : null} />
        <LedMeter label="Caller" level={softphone.levels ? softphone.levels.output : null} />
      </div>
      {softphone.warnings.length ? (
        <ul
          className="mt-3 flex flex-col gap-1 text-[11px] text-[var(--dev-warn)]"
          aria-label="Network warnings"
        >
          {softphone.warnings.map((w) => (
            <li key={w}>⚠ {WARNING_TEXT[w] ?? w}</li>
          ))}
        </ul>
      ) : null}
      <div className="mt-4 grid grid-cols-3 justify-items-center gap-2">
        <Knob
          label="Edge"
          size={64}
          value={edgeIndex}
          min={0}
          max={EDGES.length - 1}
          step={1}
          defaultValue={0}
          onChange={(i) => softphone.setEdge(EDGES[i]!.id)}
          format={(i) => EDGES[i]?.label ?? ""}
          disabled={inCall}
          hint={inCall ? "Change after this call." : "Applies from the next call."}
        />
        <Knob
          label="Mic"
          size={64}
          value={softphone.micGainDb}
          min={-20}
          max={12}
          step={1}
          defaultValue={0}
          bipolar
          onChange={softphone.setMicGainDb}
          format={(v) => `${v > 0 ? "+" : ""}${v} dB`}
          minLabel="−20"
          maxLabel="+12"
        />
        <Knob
          label="Speaker"
          size={64}
          value={softphone.speakerGainDb}
          min={-40}
          max={12}
          step={1}
          defaultValue={0}
          onChange={softphone.setSpeakerGainDb}
          format={(v) => (v <= -40 ? "Off" : `${v > 0 ? "+" : ""}${v} dB`)}
          minLabel="Off"
          maxLabel="+12"
        />
      </div>
    </Device>
  );
}
