"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api/client";

import { AuthCard, FormAlert, PasswordInput } from "./auth-ui";
import { describeError, type FieldErrors, fieldErrors, loginSchema } from "./schemas";

const REASON_TEXT = {
  expired: { tone: "info", text: "Your session has ended. Sign in again to continue." },
  signed_out: { tone: "success", text: "You have signed out." },
  reset: { tone: "success", text: "Password updated. Sign in with your new password." },
  verified: { tone: "success", text: "Email confirmed. You can sign in now." },
} as const;

export function LoginForm({ next, reason }: { next: string; reason?: keyof typeof REASON_TEXT }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [unverified, setUnverified] = useState(false);
  const [resendState, setResendState] = useState<"idle" | "sending" | "sent">("idle");
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    setUnverified(false);
    const parsed = loginSchema.safeParse({ email, password });
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      return;
    }
    setErrors({});
    setSubmitting(true);
    try {
      await api.login(parsed.data);
      router.replace(next);
      router.refresh();
    } catch (err) {
      setPassword("");
      if (err instanceof ApiError && err.code === "email_not_verified") setUnverified(true);
      setFormError(describeError(err));
      setSubmitting(false);
    }
  }

  async function resend() {
    setResendState("sending");
    try {
      await api.resendVerification(email.trim());
      setResendState("sent");
    } catch (err) {
      setResendState("idle");
      setFormError(describeError(err));
    }
  }

  const banner = reason ? REASON_TEXT[reason] : null;
  return (
    <AuthCard
      title="Sign in"
      description="Access the KVL AI CALL control center."
      footer={
        <>
          New to KVL AI CALL?{" "}
          <Link href="/register" className="font-medium text-primary hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4" aria-busy={submitting}>
        {banner && !formError ? <FormAlert tone={banner.tone}>{banner.text}</FormAlert> : null}
        {formError ? (
          <FormAlert tone="error">
            {formError}
            {unverified ? (
              <div className="mt-2">
                {resendState === "sent" ? (
                  <span>If this account needs confirmation, a new link is on its way.</span>
                ) : (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    loading={resendState === "sending"}
                    onClick={resend}
                  >
                    Resend confirmation email
                  </Button>
                )}
              </div>
            ) : null}
          </FormAlert>
        ) : null}
        <Input
          label="Email"
          type="email"
          name="email"
          autoComplete="username"
          inputMode="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={errors.email}
        />
        <div className="flex flex-col gap-1">
          <PasswordInput
            label="Password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            error={errors.password}
          />
          <Link
            href="/forgot-password"
            className="self-end text-[13px] font-medium text-primary hover:underline"
          >
            Forgot password?
          </Link>
        </div>
        <Button type="submit" size="lg" loading={submitting}>
          Sign in
        </Button>
      </form>
    </AuthCard>
  );
}
