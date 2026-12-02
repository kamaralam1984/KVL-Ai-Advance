import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";

import { ComponentGallery } from "./gallery";

export const metadata: Metadata = { title: "Design System" };

export default function DesignSystemPage() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4">
      <PageHeader
        breadcrumbs={[
          { label: "KVL AI CALL", href: "/control-center" },
          { label: "Design System" },
        ]}
        title="Design System"
        description="Foundation tokens and component primitives (Phase 1). Reference for building module UIs."
      />
      <ComponentGallery />
    </div>
  );
}
