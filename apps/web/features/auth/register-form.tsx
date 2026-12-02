"use client";

import { MailCheck } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { api } from "@/lib/api/client";

import { AuthCard, FormAlert, PasswordGuidance, PasswordInput, ProblemList } from "./auth-ui";
import {
  describeError,
  type FieldErrors,
  fieldErrors,
  passwordChecks,
  passwordProblems,
  registerSchema,
} from "./schemas";

export function RegisterForm() {
  const [values, setValues] = useState({
    fullName: "",
    email: "",
    password: "",
    confirmPassword: "",
  });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);

  const set = (key: keyof typeof values) => (e: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [key]: e.target.value }));

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    setProblems([]);
    const parsed = registerSchema.safeParse(values);
    if (!parsed.success) {
      setErrors(fieldErrors(parsed.error));
      return;
    }
    setErrors({});
    setSubmitting(true);
    try {
      await api.register({
        full_name: parsed.data.fullName,
        email: parsed.data.email,
        password: parsed.data.password,
      });
      setSentTo(parsed.data.email);
    } catch (err) {
      setProblems(passwordProblems(err));
      setFormError(describeError(err));
    } finally {
      setSubmitting(false);
    }
  }

  if (sentTo) {
    return (
      <AuthCard
        title="Check your inbox"
        footer={
          <Link href="/login" className="font-medium text-primary hover:underline">
            Back to sign in
          </Link>
        }
      >
        <div className="flex flex-col items-center gap-3 text-center">
          <MailCheck size={32} aria-hidden="true" className="text-primary" />
          <p className="text-sm text-panel-muted" role="status">
            If <strong className="text-panel-text">{sentTo}</strong> can be used for a new account,
            we’ve sent a confirmation link to it. Open the link to activate your account, then sign
            in. The link expires in 24 hours.
          </p>
          <p className="text-xs text-panel-muted">
            Didn’t get it? Check spam, or{" "}
            <Link href="/verify-email" className="font-medium text-primary hover:underline">
              request a new link
            </Link>
            .
          </p>
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Create your account"
      description="You’ll confirm your email address before your first sign-in."
      footer={
        <>
          Already have an account?{" "}
          <Link href="/login" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4" aria-busy={submitting}>
        {formError ? (
          <FormAlert tone="error">
            {formError}
            <ProblemList problems={problems} />
          </FormAlert>
        ) : null}
        <Input
          label="Full name"
          name="name"
          autoComplete="name"
          required
          maxLength={120}
          value={values.fullName}
          onChange={set("fullName")}
          error={errors.fullName}
        />
        <Input
          label="Work email"
          type="email"
          name="email"
          autoComplete="email"
          inputMode="email"
          required
          value={values.email}
          onChange={set("email")}
          error={errors.email}
        />
        <div>
          <PasswordInput
            label="Password"
            name="new-password"
            autoComplete="new-password"
            required
            maxLength={128}
            value={values.password}
            onChange={set("password")}
            error={errors.password}
          />
          <PasswordGuidance
            checks={passwordChecks(values.password, {
              email: values.email,
              fullName: values.fullName,
            })}
          />
        </div>
        <PasswordInput
          label="Confirm password"
          name="confirm-password"
          autoComplete="new-password"
          required
          value={values.confirmPassword}
          onChange={set("confirmPassword")}
          error={errors.confirmPassword}
        />
        <Button type="submit" size="lg" loading={submitting}>
          Create account
        </Button>
      </form>
    </AuthCard>
  );
}
