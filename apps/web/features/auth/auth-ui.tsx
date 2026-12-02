"use client";

import { AlertCircle, CheckCircle2, Eye, EyeOff, Info } from "lucide-react";
import { forwardRef, type ReactNode, useState } from "react";

import { Input, type InputProps } from "@/components/ui/field";
import { cn } from "@/lib/utilities/cn";

import type { PasswordCheck } from "./schemas";

export function AuthCard({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <section
      aria-labelledby="auth-title"
      className="w-full max-w-[26rem] kvl-plate rounded-[var(--radius-lg)] border border-panel-border bg-panel-surface p-6 text-panel-text shadow-[var(--shadow-panel)] sm:p-7"
    >
      <h1 id="auth-title" className="text-xl font-semibold tracking-tight">
        {title}
      </h1>
      {description ? <p className="mt-1.5 text-sm text-panel-muted">{description}</p> : null}
      <div className="mt-5">{children}</div>
      {footer ? (
        <div className="mt-6 border-t border-panel-border pt-4 text-center text-sm text-panel-muted">
          {footer}
        </div>
      ) : null}
    </section>
  );
}

const ALERT_STYLES = {
  error: { icon: AlertCircle, cls: "border-danger/40 bg-danger/8 text-danger-ink" },
  success: { icon: CheckCircle2, cls: "border-success/40 bg-success/8 text-success-ink" },
  info: { icon: Info, cls: "border-info/40 bg-info/8 text-info-ink" },
} as const;

export function FormAlert({
  tone,
  children,
  className,
}: {
  tone: keyof typeof ALERT_STYLES;
  children: ReactNode;
  className?: string;
}) {
  const { icon: Icon, cls } = ALERT_STYLES[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        "flex gap-2.5 rounded-[var(--radius-sm)] border px-3 py-2.5 text-[13px] leading-relaxed",
        // Opaque underlay: the tinted tone stays readable on the dark shell (WCAG AA).
        "relative isolate before:absolute before:inset-0 before:-z-10 before:rounded-[inherit] before:bg-panel-surface",
        cls,
        className,
      )}
    >
      <Icon size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export const PasswordInput = forwardRef<HTMLInputElement, Omit<InputProps, "type">>(
  function PasswordInput({ className, ...props }, ref) {
    const [visible, setVisible] = useState(false);
    return (
      <div className="relative">
        <Input
          ref={ref}
          type={visible ? "text" : "password"}
          className={cn("pr-10", className)}
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          className="absolute top-[1.65rem] right-1 inline-flex size-8 items-center justify-center rounded-[var(--radius-sm)] text-panel-muted hover:text-panel-text"
        >
          {visible ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
        </button>
      </div>
    );
  },
);

export function PasswordGuidance({ checks, id }: { checks: PasswordCheck[]; id?: string }) {
  return (
    <ul id={id} className="mt-1 flex flex-col gap-1 text-xs" aria-label="Password requirements">
      {checks.map((c) => (
        <li
          key={c.label}
          className={cn(
            "flex items-center gap-1.5",
            c.ok ? "text-success-ink" : "text-panel-muted",
          )}
        >
          {c.ok ? (
            <CheckCircle2 size={13} aria-hidden="true" />
          ) : (
            <span
              aria-hidden="true"
              className="inline-block size-[13px] rounded-full border border-current"
            />
          )}
          <span>
            {c.label}
            <span className="sr-only">{c.ok ? " — met" : " — not yet met"}</span>
          </span>
        </li>
      ))}
      <li className="text-panel-muted">
        Tip: a few unrelated words make a strong, memorable passphrase.
      </li>
    </ul>
  );
}

export function ProblemList({ problems }: { problems: string[] }) {
  if (problems.length === 0) return null;
  return (
    <ul className="mt-1 list-disc pl-4">
      {problems.map((p) => (
        <li key={p}>{p}</li>
      ))}
    </ul>
  );
}
