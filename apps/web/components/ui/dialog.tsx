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
        "m-auto w-[min(32rem,calc(100vw-2rem))] rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-0 text-panel-text",
        "shadow-[0_0_0_1px_rgba(243,198,77,.55),inset_0_1px_0_rgba(255,255,255,.08),var(--shadow-overlay)]",
        className,
      )}
    >
      {open ? (
        <div className="flex flex-col">
          <header className="flex items-start justify-between gap-4 border-b border-panel-border px-5 py-4">
            <div>
              <h2 id="kvl-dialog-title" className="text-base font-semibold">
                {title}
              </h2>
              {description ? <p className="mt-1 text-sm text-panel-muted">{description}</p> : null}
            </div>
            <IconButton
              tone="panel"
              label="Close dialog"
              icon={<X size={18} />}
              onClick={onClose}
            />
          </header>
          <div className="px-5 py-4 text-sm">{children}</div>
          {footer ? (
            <footer className="flex justify-end gap-2 border-t border-panel-border bg-panel-sunken px-5 py-3">
              {footer}
            </footer>
          ) : null}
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
