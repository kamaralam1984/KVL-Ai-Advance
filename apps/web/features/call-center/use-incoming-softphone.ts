"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { SoftphoneToken } from "@/lib/api/contracts";

type SdkDevice = import("@twilio/voice-sdk").Device;
type SdkCall = import("@twilio/voice-sdk").Call;

export type IncomingState = "off" | "registering" | "ready" | "ringing" | "in_call" | "error";

/**
 * Browser softphone that can RECEIVE queue calls (Twilio `<Dial><Client>`). The browser
 * only rings for a call this agent accepted in the workspace; it never answers by itself
 * unless the agent accepted that offer moments ago.
 */
export function useIncomingSoftphone(getToken: () => Promise<SoftphoneToken>) {
  const device = useRef<SdkDevice | null>(null);
  const call = useRef<SdkCall | null>(null);
  const acceptedAt = useRef(0);
  const [state, setState] = useState<IncomingState>("off");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const tokenFn = useRef(getToken);
  useEffect(() => {
    tokenFn.current = getToken;
  }, [getToken]);

  const stop = useCallback(() => {
    call.current = null;
    device.current?.destroy();
    device.current = null;
    setState("off");
  }, []);
  useEffect(() => stop, [stop]);

  const bind = useCallback((c: SdkCall) => {
    call.current = c;
    c.on("accept", () => setState("in_call"));
    const end = () => {
      call.current = null;
      setMuted(false);
      setState(device.current ? "ready" : "off");
    };
    c.on("disconnect", end);
    c.on("cancel", end);
    c.on("reject", end);
  }, []);

  const start = useCallback(async () => {
    if (device.current) return;
    setState("registering");
    setError(null);
    try {
      if (typeof window === "undefined" || !window.RTCPeerConnection)
        throw new Error("This browser does not support calling (WebRTC).");
      const [{ Device, Call }, token] = await Promise.all([
        import("@twilio/voice-sdk"),
        tokenFn.current(),
      ]);
      const d = new Device(token.token, {
        codecPreferences: [Call.Codec.Opus, Call.Codec.PCMU],
        closeProtection: "A call is in progress. Leaving will hang it up.",
        logLevel: "error",
      });
      d.on("registered", () => setState("ready"));
      d.on("unregistered", () => setState("off"));
      d.on("error", (e: { message?: string }) => {
        setError(e?.message ?? "The softphone reported an error.");
        setState("error");
      });
      d.on("tokenWillExpire", () => {
        tokenFn
          .current()
          .then((t) => d.updateToken(t.token))
          .catch(() => setError("Couldn't refresh the softphone session. Reload the page."));
      });
      d.on("incoming", (c: SdkCall) => {
        bind(c);
        if (Date.now() - acceptedAt.current < 30_000) {
          c.accept();
        } else {
          setState("ringing");
        }
      });
      device.current = d;
      await d.register();
    } catch (err) {
      device.current?.destroy();
      device.current = null;
      setError(err instanceof Error ? err.message : "Couldn't start the softphone.");
      setState("error");
    }
  }, [bind]);

  return {
    state,
    error,
    muted,
    start,
    stop,
    /** Call right after the API accepted an offer: the browser call that follows is answered. */
    expectCall: () => {
      acceptedAt.current = Date.now();
    },
    answer: () => call.current?.accept(),
    /** DTMF tones into the call (IVR menus on transferred numbers). */
    sendDigits: (d: string) => call.current?.sendDigits(d),
    reject: () => call.current?.reject(),
    hangup: () => call.current?.disconnect(),
    toggleMute: () => {
      if (!call.current) return;
      const next = !call.current.isMuted();
      call.current.mute(next);
      setMuted(next);
    },
  };
}
