"use client";

import { CircleHelp } from "lucide-react";
import { useState } from "react";

import { Dialog, IconButton } from "@/components/ui";
import { useSystemStatus } from "@/features/system-status/system-status-provider";

/** Help & support: real, current guidance only (no fake chat or ticket system). */
export function HelpMenu() {
  const [open, setOpen] = useState(false);
  const { version } = useSystemStatus();
  return (
    <>
      <IconButton
        label="Help and support"
        icon={<CircleHelp size={18} />}
        onClick={() => setOpen(true)}
      />
      <Dialog open={open} onClose={() => setOpen(false)} title="Help & support">
        <div className="flex flex-col gap-4 text-sm">
          <section>
            <h3 className="font-semibold">Getting started</h3>
            <ol className="mt-1 list-decimal space-y-1 pl-5 text-panel-muted">
              <li>Create or open a workspace from the switcher.</li>
              <li>Invite teammates from Settings → Invitations and choose their role.</li>
              <li>Review security from your account menu → Account security.</li>
            </ol>
          </section>
          <section>
            <h3 className="font-semibold">What is available</h3>
            <p className="mt-1 text-panel-muted">
              Items tagged <span className="font-mono text-xs">P5</span>,{" "}
              <span className="font-mono text-xs">P6</span>… in the sidebar are planned and arrive
              in that roadmap phase. The Control Center never shows sample data: a dash (—) means no
              data source is connected yet.
            </p>
          </section>
          <section>
            <h3 className="font-semibold">Reporting a problem</h3>
            <p className="mt-1 text-panel-muted">
              Error messages include a request ID. Send it with a short description to your
              workspace owner or KVL AI CALL administrator; it lets support find the exact request.
            </p>
          </section>
          <section>
            <h3 className="font-semibold">Keyboard</h3>
            <p className="mt-1 text-panel-muted">
              Tab moves between controls, Enter or Space activates them, Escape closes menus and
              dialogs, and arrow keys move between tabs.
            </p>
          </section>
          <p className="border-t border-panel-border pt-3 font-mono text-xs text-panel-muted">
            Version {version?.version ?? "—"} · API {version?.api_version ?? "—"}
          </p>
        </div>
      </Dialog>
    </>
  );
}
