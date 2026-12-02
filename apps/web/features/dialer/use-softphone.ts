"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { SoftphoneToken } from "@/lib/api/contracts";
import { GainProcessor } from "@/lib/audio/gain-processor";

/**
 * Browser softphone (Phase 7) on the Twilio Voice SDK. The SDK is loaded only when the
 * agent actually uses the softphone. Every state shown comes from SDK events — mute is
 * only displayed as on once the SDK confirms it.
 *
 * The call itself is authorised by the API first (all policy checks); `connect` only
 * passes that call's id, and the API's signed voice webhook refuses anything else.
 */

type SdkDevice = import("@twilio/voice-sdk").Device;
type SdkCall = import("@twilio/voice-sdk").Call;

export type SoftphoneState = "idle" | "starting" | "ready" | "connecting" | "connected" | "error";

/** Twilio edge locations (network entry points). "roaming" lets Twilio pick the nearest. */
export const EDGES = [
  { id: "roaming", label: "Auto (nearest)" },
  { id: "singapore", label: "Singapore" },
  { id: "tokyo", label: "Tokyo" },
  { id: "sydney", label: "Sydney" },
  { id: "frankfurt", label: "Frankfurt" },
  { id: "dublin", label: "Dublin" },
  { id: "ashburn", label: "Ashburn (US East)" },
  { id: "umatilla", label: "Umatilla (US West)" },
  { id: "sao-paulo", label: "São Paulo" },
] as const;
export type EdgeId = (typeof EDGES)[number]["id"];
const EDGE_KEY = "kvl:softphone-edge";

/** Live call quality from the SDK's per-second `sample` event (WebRTC stats). */
export interface NetworkStats {
  rttMs: number | null;
  jitterMs: number | null;
  mos: number | null;
  lossPct: number | null;
}
/** Live levels from the SDK's `volume` event (0..1). */
export interface CallLevels {
  input: number;
  output: number;
}

function readEdge(): EdgeId {
  try {
    const v = localStorage.getItem(EDGE_KEY);
    return EDGES.some((e) => e.id === v) ? (v as EdgeId) : "roaming";
  } catch {
    return "roaming";
  }
}

export interface AudioDeviceOption {
  id: string;
  label: string;
}

function options(map: Map<string, MediaDeviceInfo> | undefined): AudioDeviceOption[] {
  return [...(map?.values() ?? [])].map((d, i) => ({
    id: d.deviceId,
    label: d.label || (d.deviceId === "default" ? "System default" : `Device ${i + 1}`),
  }));
}

export function useSoftphone(getToken: (providerId: string) => Promise<SoftphoneToken>) {
  const device = useRef<SdkDevice | null>(null);
  const providerRef = useRef<string | null>(null);
  const call = useRef<SdkCall | null>(null);
  const [state, setState] = useState<SoftphoneState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMutedState] = useState(false);
  const [inputs, setInputs] = useState<AudioDeviceOption[]>([]);
  const [outputs, setOutputs] = useState<AudioDeviceOption[]>([]);
  const [outputSupported, setOutputSupported] = useState(false);
  // Read once on mount (the dialer UI that shows it renders client-side after load).
  const [edge, setEdgeState] = useState<EdgeId>(readEdge);
  const [connectedEdge, setConnectedEdge] = useState<string | null>(null);
  const [stats, setStats] = useState<NetworkStats | null>(null);
  const [levels, setLevels] = useState<CallLevels | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [micGainDb, setMicGainDbState] = useState(0);
  const [speakerGainDb, setSpeakerGainDbState] = useState(0);
  const micProc = useRef(new GainProcessor(0));
  const spkProc = useRef(new GainProcessor(0));
  const levelAt = useRef(0);
  const tokenFn = useRef(getToken);
  useEffect(() => {
    tokenFn.current = getToken;
  }, [getToken]);

  const refreshDevices = useCallback(() => {
    const audio = device.current?.audio;
    setInputs(options(audio?.availableInputDevices));
    setOutputs(options(audio?.availableOutputDevices));
    setOutputSupported(Boolean(audio?.isOutputSelectionSupported));
  }, []);

  const teardown = useCallback(() => {
    call.current = null;
    device.current?.destroy();
    device.current = null;
    providerRef.current = null;
  }, []);

  useEffect(() => teardown, [teardown]);

  /** Creates (or reuses) the device for a provider. */
  const start = useCallback(
    async (providerId: string): Promise<SdkDevice> => {
      if (device.current && providerRef.current === providerId) return device.current;
      teardown();
      setState("starting");
      setError(null);
      if (typeof window === "undefined" || !window.RTCPeerConnection) {
        throw new Error("This browser does not support calling (WebRTC).");
      }
      const [{ Device, Call }, token] = await Promise.all([
        import("@twilio/voice-sdk"),
        tokenFn.current(providerId),
      ]);
      const d = new Device(token.token, {
        codecPreferences: [Call.Codec.Opus, Call.Codec.PCMU],
        edge: readEdge(),
        closeProtection: "A call is in progress. Leaving will hang it up.",
        logLevel: "error",
      });
      d.on("tokenWillExpire", () => {
        tokenFn
          .current(providerId)
          .then((t) => d.updateToken(t.token))
          .catch(() => setError("Couldn't refresh the softphone session. Reload the page."));
      });
      d.on("error", (e: { message?: string }) => {
        setError(e?.message ?? "The softphone reported an error.");
      });
      d.audio?.on("deviceChange", refreshDevices);
      // Real gain stages: mic (what the caller hears) and speaker (what you hear).
      await d.audio?.addProcessor(micProc.current).catch(() => undefined);
      await d.audio?.addProcessor(spkProc.current, true).catch(() => undefined);
      device.current = d;
      providerRef.current = providerId;
      refreshDevices();
      setState("ready");
      return d;
    },
    [refreshDevices, teardown],
  );

  const connect = useCallback(
    async (providerId: string, callId: string) => {
      try {
        const d = await start(providerId);
        setState("connecting");
        setMutedState(false);
        const c = await d.connect({ params: { call_id: callId } });
        call.current = c;
        c.on("accept", () => {
          setState("connected");
          setConnectedEdge(d.edge);
        });
        c.on(
          "sample",
          (x: { rtt: number; jitter: number; mos: number | null; packetsLostFraction: number }) =>
            setStats({
              rttMs: Number.isFinite(x.rtt) ? Math.round(x.rtt) : null,
              jitterMs: Number.isFinite(x.jitter) ? Math.round(x.jitter) : null,
              mos: x.mos ?? null,
              lossPct: Number.isFinite(x.packetsLostFraction)
                ? Math.round(x.packetsLostFraction * 10) / 10
                : null,
            }),
        );
        c.on("volume", (input: number, output: number) => {
          const now = performance.now();
          if (now - levelAt.current < 80) return; // ~12 updates/s is plenty for a meter
          levelAt.current = now;
          setLevels({ input, output });
        });
        c.on("warning", (name: string) =>
          setWarnings((w) => (w.includes(name) ? w : [...w, name])),
        );
        c.on("warning-cleared", (name: string) => setWarnings((w) => w.filter((x) => x !== name)));
        c.on("mute", (isMuted: boolean) => setMutedState(isMuted));
        const ended = () => {
          call.current = null;
          setMutedState(false);
          setStats(null);
          setLevels(null);
          setWarnings([]);
          setState("ready");
        };
        c.on("disconnect", ended);
        c.on("cancel", ended);
        c.on("reject", ended);
        c.on("error", (e: { message?: string }) => {
          setError(e?.message ?? "The call reported an error.");
        });
        refreshDevices();
      } catch (e) {
        setState("error");
        const name = (e as { name?: string })?.name;
        setError(
          name === "NotAllowedError"
            ? "Microphone access was blocked. Allow the microphone for this site and try again."
            : e instanceof Error
              ? e.message
              : "The softphone could not connect.",
        );
        throw e;
      }
    },
    [refreshDevices, start],
  );

  const setMuted = useCallback((next: boolean) => call.current?.mute(next), []);
  const sendDigits = useCallback((digits: string) => call.current?.sendDigits(digits), []);
  const disconnect = useCallback(() => call.current?.disconnect(), []);
  const setInput = useCallback(
    (id: string) =>
      device.current?.audio
        ?.setInputDevice(id)
        .catch(() => setError("That microphone could not be selected.")),
    [],
  );
  const setOutput = useCallback(
    (id: string) =>
      device.current?.audio?.speakerDevices
        .set(id)
        .catch(() => setError("That speaker could not be selected.")),
    [],
  );

  const setMicGainDb = useCallback((db: number) => {
    micProc.current.setGainDb(db);
    setMicGainDbState(db);
  }, []);
  const setSpeakerGainDb = useCallback((db: number) => {
    spkProc.current.setGainDb(db);
    setSpeakerGainDbState(db);
  }, []);
  /** Changing the edge rebuilds the device on the next call; refused during a call. */
  const setEdge = useCallback(
    (next: EdgeId) => {
      if (call.current) return;
      try {
        localStorage.setItem(EDGE_KEY, next);
      } catch {
        /* per-browser preference only */
      }
      setEdgeState(next);
      setConnectedEdge(null);
      teardown();
      setState("idle");
    },
    [teardown],
  );

  return {
    state,
    error,
    edge,
    connectedEdge,
    setEdge,
    stats,
    levels,
    warnings,
    micGainDb,
    speakerGainDb,
    setMicGainDb,
    setSpeakerGainDb,
    muted,
    inCall: state === "connecting" || state === "connected",
    inputs,
    outputs,
    outputSupported,
    connect,
    disconnect,
    setMuted,
    sendDigits,
    setInput,
    setOutput,
    clearError: () => setError(null),
  };
}

export type Softphone = ReturnType<typeof useSoftphone>;
