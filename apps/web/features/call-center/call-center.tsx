"use client";

import { useState } from "react";

import { EmptyState, Tabs, type TabItem } from "@/components/ui";

import { AgentWorkspace } from "./agent-workspace";
import { CallHistory, FollowUps } from "./history";
import { CallCenterSetup } from "./setup";
import { SupervisorDashboard } from "./supervisor";
import { useCallCenterApi } from "./use-call-center";

export function CallCenter() {
  const { can } = useCallCenterApi();
  const [tab, setTab] = useState("workspace");
  if (!can.workspace)
    return (
      <EmptyState
        title="No access to the call center"
        description="Ask a workspace admin for the call-center agent role."
      />
    );
  const items: TabItem[] = [
    { id: "workspace", label: "My workspace", content: <AgentWorkspace /> },
    ...(can.supervisor
      ? [{ id: "supervisor", label: "Supervisor", content: <SupervisorDashboard /> }]
      : []),
    { id: "history", label: "History", content: <CallHistory /> },
    { id: "follow-ups", label: "Follow-ups", content: <FollowUps /> },
    { id: "setup", label: "Setup", content: <CallCenterSetup /> },
  ];
  return (
    <Tabs label="Call center" surface="shell" items={items} value={tab} onValueChange={setTab} />
  );
}
