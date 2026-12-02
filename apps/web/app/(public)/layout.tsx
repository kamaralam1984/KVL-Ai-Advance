import { PhoneCall, ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 items-center border-b border-shell-border px-4 sm:px-6">
        <span className="flex items-center gap-2.5">
          <span
            aria-hidden="true"
            className="inline-flex size-8 items-center justify-center rounded-full border-2 border-shell-text/85 text-shell-text"
          >
            <PhoneCall size={15} strokeWidth={2.2} />
          </span>
          <span className="leading-none">
            <span className="block text-[15px] font-bold tracking-[0.02em] text-shell-text">
              KVL AI CALL
            </span>
            <span className="mt-0.5 block text-[10.5px] text-shell-muted">
              AI Calling · CRM · Automation
            </span>
          </span>
        </span>
      </header>
      <main id="main" className="flex flex-1 items-center justify-center px-4 py-10">
        {children}
      </main>
      <footer className="flex items-center justify-center gap-1.5 px-4 pb-6 text-xs text-shell-muted">
        <ShieldCheck size={13} aria-hidden="true" />
        Protected sign-in · Never share your password or email links
      </footer>
    </div>
  );
}
