"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

/** Voice engine API bound to the active workspace + permission flags (server enforces too). */
export function useVoice() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const voice = useMemo(() => (tid ? api.voice(tid) : null), [tid]);
  return {
    tid,
    voice,
    can: {
      view: canTenant("voice.sessions.view"),
      manage: canTenant("voice.sessions.manage"),
      transcripts: canTenant("voice.transcripts.view"),
      configure: canTenant("voice.config.manage"),
      placeCalls: canTenant("telephony.calls.initiate"),
    },
  };
}
