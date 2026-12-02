"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api/client";

import { AuthCard, FormAlert, PasswordGuidance, PasswordInput, ProblemList } from "./auth-ui";
import {
  consumeFragmentToken,
  describeError,
  type FieldErrors,
  fieldErrors,
  newPasswordSchema,
  passwordChecks,
  passwordProblems,
} from "./schemas";

export function ResetPasswordForm() {
  const router = useRouter();
  const token = useRef<string | null>(null);
  const [ready, setReady] = useState<"pending" | "ok" | "missing">("pending");
  const [values, setValues] = useState({ password: "", confirmPassword: "" });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [linkDead, setLinkDead] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (token.current === null) token.current = consumeFragmentToken();
    const id = setTimeout(() => setReady(token.current ? "ok" : "missing"), 0);
    return () => clearTimeout(id);
  }, []);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting || !token.current) return;
    setFormError(null);
    setProblems([]);
    const parsed = newPasswordSchema.safeParse(values);
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      return;
    }
    setErrors({});
    setSubmitting(true);
    try {
      await api.completePasswordReset(token.current, parsed.data.password);
      router.replace("/login?reason=reset");
    } catch (err) {
      setSubmitting(false);
      setProblems(passwordProblems(err));
      setLinkDead(
        err instanceof ApiError && (err.code === "token_invalid" || err.code === "token_expired"),
      );
      setFormError(describeError(err));
    }
  }

  const footer = (
    <Link href="/login" className="font-medium text-primary hover:underline">
      Back to sign in
    </Link>
  );

  if (ready === "pending") return <AuthCard title="Choose a new password">{null}</AuthCard>;
  if (ready === "missing" || linkDead) {
    return (
      <AuthCard title="Reset link not valid" footer={footer}>
        <FormAlert tone="error">
          {formError ?? "This page needs the link from your password reset email."}
        </FormAlert>
        <Link
          href="/forgot-password"
          className="mt-4 inline-flex h-10 w-full items-center justify-center rounded-[var(--radius-sm)] bg-primary text-sm font-medium text-white hover:bg-primary-hover"
        >
          Request a new reset link
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Choose a new password"
      description="After you save it, all devices are signed out and you’ll sign in again."
      footer={footer}
    >
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4" aria-busy={submitting}>
        {formError ? (
          <FormAlert tone="error">
            {formError}
            <ProblemList problems={problems} />
          </FormAlert>
        ) : null}
        <div>
          <PasswordInput
            label="New password"
            name="new-password"
            autoComplete="new-password"
            required
            maxLength={128}
            value={values.password}
            onChange={(e) => setValues((v) => ({ ...v, password: e.target.value }))}
            error={errors.password}
          />
          <PasswordGuidance checks={passwordChecks(values.password)} />
        </div>
        <PasswordInput
          label="Confirm new password"
          name="confirm-password"
          autoComplete="new-password"
          required
          value={values.confirmPassword}
          onChange={(e) => setValues((v) => ({ ...v, confirmPassword: e.target.value }))}
          error={errors.confirmPassword}
        />
        <Button type="submit" size="lg" loading={submitting}>
          Save new password
        </Button>
      </form>
    </AuthCard>
  );
}
