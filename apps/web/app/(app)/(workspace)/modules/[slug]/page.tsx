import { CalendarClock } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { Badge, EmptyState, PageHeader, Panel } from "@/components/ui";
import { getModule, MODULES, phaseLabel } from "@/lib/navigation";

type Params = Promise<{ slug: string }>;

export function generateStaticParams() {
  return MODULES.filter((m) => m.status === "planned").map((m) => ({ slug: m.slug }));
}
export const dynamicParams = false;

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const m = getModule((await params).slug);
  return { title: m ? m.label : "Module" };
}

/** Honest placeholder for modules that are not built yet. */
export default async function PlannedModulePage({ params }: { params: Params }) {
  const m = getModule((await params).slug);
  if (!m || m.status !== "planned") notFound();
  const Icon = m.icon;
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader
        breadcrumbs={[{ label: "KVL AI CALL", href: "/control-center" }, { label: m.label }]}
        title={m.label}
        description={m.summary}
        actions={
          <Badge tone="planned" surface="shell">
            Planned · {phaseLabel(m)}
          </Badge>
        }
      />
      <Panel>
        <EmptyState
          icon={<Icon size={18} />}
          title="This module is not available yet"
          description={
            m.phase === null ? (
              <>
                This module is in the product scope but has not been assigned to a roadmap phase
                yet.
              </>
            ) : (
              <>
                It is scheduled for <strong>{phaseLabel(m)}</strong> of the 20-phase roadmap.
                Nothing on this page is functional until then.
              </>
            )
          }
          action={
            <Link
              href="/control-center"
              className="text-sm font-medium text-primary-ink underline-offset-4 hover:underline"
            >
              Back to Control Center
            </Link>
          }
        />
        <p className="flex items-center justify-center gap-1.5 border-t border-panel-border pt-3 text-xs text-panel-muted">
          <CalendarClock size={13} aria-hidden="true" /> Phase status is defined in the master
          roadmap.
        </p>
      </Panel>
    </div>
  );
}
