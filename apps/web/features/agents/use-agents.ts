"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

export function useAgents() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const agents = useMemo(() => (tid ? api.agents(tid) : null), [tid]);
  return {
    tid,
    agents,
    can: {
      view: canTenant("agents.view"),
      manage: canTenant("agents.manage"),
      publish: canTenant("agents.publish"),
    },
  };
}
