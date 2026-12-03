import type { ReactNode } from "react";

import { CustomizePanel } from "@/features/preferences/customize-panel";
import { HiddenPanelsBar, PageLayoutProvider } from "@/features/preferences/page-layout";

import { Sidebar } from "./sidebar";
import { TopBar } from "./top-bar";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <PageLayoutProvider>
      <div className="min-h-dvh">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[var(--z-tooltip)] focus:rounded focus:bg-primary focus:px-3 focus:py-2 focus:text-white"
        >
          Skip to content
        </a>
        <TopBar />
        <div className="flex">
          <Sidebar />
          <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-5 sm:px-5 lg:px-6">
            <HiddenPanelsBar />
            {children}
          </main>
        </div>
        <CustomizePanel />
      </div>
    </PageLayoutProvider>
  );
}
