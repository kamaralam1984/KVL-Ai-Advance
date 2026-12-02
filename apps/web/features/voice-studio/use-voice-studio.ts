"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

export function useVoiceStudio() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const vs = useMemo(() => (tid ? api.voiceStudio(tid) : null), [tid]);
  return {
    tid,
    vs,
    can: {
      view: canTenant("voice_studio.view"),
      preview: canTenant("voice_studio.preview"),
      manage: canTenant("voice_studio.manage"),
      publish: canTenant("voice_studio.publish"),
      settings: canTenant("voice_studio.settings"),
    },
  };
}
