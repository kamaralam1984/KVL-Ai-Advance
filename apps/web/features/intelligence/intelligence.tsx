"use client";

import { useState } from "react";

import { EmptyState, Tabs, type TabItem } from "@/components/ui";

import { IntelligenceSettingsPanel, ReviewQueue, Scorecards, Taxonomy } from "./config";
import { Explorer, TranscriptSearch } from "./explorer";
import { Coaching, Overview } from "./overview";
import { useIntelligence } from "./use-intelligence";

export function Intelligence() {
  const { can } = useIntelligence();
  const [tab, setTab] = useState("overview");
  if (!can.view)
    return (
      <EmptyState
        title="No access to call intelligence"
        description="Ask a workspace admin for access."
      />
    );
  const items: TabItem[] = [
    { id: "overview", label: "Overview", content: <Overview /> },
    { id: "calls", label: "Calls", content: <Explorer /> },
    { id: "search", label: "Search", content: <TranscriptSearch /> },
    { id: "reviews", label: "Quality reviews", content: <ReviewQueue /> },
    ...(can.coaching ? [{ id: "coaching", label: "Coaching", content: <Coaching /> }] : []),
    { id: "scorecards", label: "Scorecards", content: <Scorecards /> },
    { id: "taxonomy", label: "Categories", content: <Taxonomy /> },
    { id: "settings", label: "Settings", content: <IntelligenceSettingsPanel /> },
  ];
  // Tab bodies sit on the light panel surface (readable labels and form fields).
  const boxed = items.map((it) => ({
    ...it,
    content: (
      <div className="kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-3 text-panel-text sm:p-4">
        {it.content}
      </div>
    ),
  }));
  return (
    <Tabs
      label="Call intelligence"
      surface="shell"
      items={boxed}
      value={tab}
      onValueChange={setTab}
    />
  );
}
