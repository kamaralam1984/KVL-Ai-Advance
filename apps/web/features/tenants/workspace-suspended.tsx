import { PauseCircle } from "lucide-react";
import Link from "next/link";

import { Panel } from "@/components/ui";

/** Shown instead of workspace pages when the platform has suspended the workspace. */
export function WorkspaceSuspended({ name }: { name: string }) {
  return (
    <div className="mx-auto max-w-xl pt-6">
      <Panel>
        <div role="alert" className="flex flex-col items-center gap-3 py-8 text-center">
          <PauseCircle aria-hidden="true" size={30} className="text-warning-ink" />
          <h1 className="text-lg font-semibold">{name} is suspended</h1>
          <p className="max-w-md text-sm text-panel-muted">
            KVL AI CALL has suspended this workspace, so its data and settings are unavailable.
            Nothing has been deleted. Contact KVL AI CALL support, or switch to another workspace.
          </p>
          <Link
            href="/workspaces"
            className="inline-flex h-9 items-center rounded-[var(--radius-sm)] bg-primary px-4 text-sm font-medium text-white hover:bg-primary-hover"
          >
            View your workspaces
          </Link>
        </div>
      </Panel>
    </div>
  );
}
