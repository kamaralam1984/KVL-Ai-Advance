"use client";

import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

import { cn } from "@/lib/utilities/cn";

import { IconButton } from "./icon-button";

interface OverlayProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
}

/**
 * Shared native-<dialog> behaviour: modal focus trapping, Escape to close and
 * focus restoration are provided by the platform.
 */
function useNativeDialog(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) {
      if (typeof el.showModal === "function") el.showModal();
      else el.setAttribute("open", "");
    } else if (!open && el.open) {
      if (typeof el.close === "function") el.close();
      else el.removeAttribute("open");
    }
  }, [open]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const handleCancel = (e: Event) => {
      e.preventDefault();
      onClose();
    };
    el.addEventListener("cancel", handleCancel);
    return () => el.removeEventListener("cancel", handleCancel);
  }, [onClose]);
  return ref;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  className,
}: OverlayProps) {
  const ref = useNativeDialog(open, onClose);
  return (
    <dialog
      ref={ref}
      aria-labelledby="kvl-dialog-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className={cn(
        "m-auto w-[min(34rem,calc(100vw-1rem))] max-w-none border-0 bg-transparent p-2 text-panel-text",
        className,
      )}
    >
      {open ? (
        <div className="kvl-metal kvl-metal-silver flex flex-col shadow-[var(--shadow-overlay)]">
          <header className="kvl-metal-head flex items-start justify-between gap-3">
            <h2 id="kvl-dialog-title" className="kvl-metal-tab min-w-0">
              {title}
            </h2>
            <div className="kvl-metal-actions mt-1 !p-0.5">
              <IconButton
                tone="panel"
                label="Close dialog"
                icon={<X size={18} />}
                onClick={onClose}
              />
            </div>
          </header>
          <div className="kvl-metal-screen">
            {description ? (
              <p className="border-b border-panel-border px-5 py-3 text-sm text-panel-muted">
                {description}
              </p>
            ) : null}
            <div className="px-5 py-4 text-sm">{children}</div>
            {footer ? (
              <footer className="flex justify-end gap-2 rounded-b-[8px] border-t border-panel-border bg-black/30 px-5 py-3">
                {footer}
              </footer>
            ) : null}
          </div>
        </div>
      ) : null}
    </dialog>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  children,
  side = "left",
  className,
}: OverlayProps & { side?: "left" | "right" }) {
  const ref = useNativeDialog(open, onClose);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className={cn(
        "fixed inset-y-0 m-0 h-dvh max-h-dvh w-[min(20rem,88vw)] max-w-none border-shell-border bg-shell-surface p-0 text-shell-text",
        side === "left" ? "left-0 border-r" : "right-0 left-auto border-l",
        className,
      )}
    >
      {open ? (
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between border-b border-shell-border px-4 py-3">
            <span className="text-sm font-semibold">{title}</span>
            <IconButton label="Close menu" icon={<X size={18} />} onClick={onClose} />
          </div>
          <div className="flex-1 overflow-y-auto">{children}</div>
        </div>
      ) : null}
    </dialog>
  );
}
