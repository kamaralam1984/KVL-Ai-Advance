"use client";

import { useMemo } from "react";

import { useAuth } from "@/features/auth/auth-provider";
import { api } from "@/lib/api/client";

export { useCcResource as useStableResource } from "@/features/call-center/use-call-center";

export function useWorkflows() {
  const { tenant, canTenant } = useAuth();
  const tid = tenant?.id ?? null;
  const wf = useMemo(() => (tid ? api.workflows(tid) : null), [tid]);
  return {
    tid,
    wf,
    can: {
      read: canTenant("workflow.read"),
      create: canTenant("workflow.create"),
      edit: canTenant("workflow.edit"),
      test: canTenant("workflow.test"),
      publish: canTenant("workflow.publish"),
      pause: canTenant("workflow.pause"),
      run: canTenant("workflow.execute_manual"),
      cancel: canTenant("workflow.cancel_execution"),
      replay: canTenant("workflow.replay_step"),
      approve: canTenant("workflow.approve"),
      logs: canTenant("workflow.view_logs"),
      exportLogs: canTenant("workflow.export_logs"),
      webhooks: canTenant("workflow.manage_webhooks"),
      secrets: canTenant("workflow.manage_secrets"),
    },
  };
}

export const EX_TONE: Record<string, "neutral" | "success" | "warning" | "danger" | "info"> = {
  completed: "success",
  running: "info",
  queued: "info",
  waiting: "info",
  needs_approval: "warning",
  retrying: "warning",
  needs_attention: "danger",
  failed: "danger",
  dead_letter: "danger",
  timed_out: "danger",
  cancelled: "neutral",
};
