"use client";

import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import type { AcceptedResponse } from "@/lib/api/contracts";

import { FormAlert } from "./auth-ui";
import { describeError, emailSchema } from "./schemas";

/** Email-only form whose success message is always generic (no account enumeration). */
export function EmailRequestForm({
  submitLabel,
  onRequest,
}: {
  submitLabel: string;
  onRequest: (email: string) => Promise<AcceptedResponse>;
}) {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | undefined>();
  const [formError, setFormError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    const parsed = emailSchema.safeParse(email);
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message);
      return;
    }
    setError(undefined);
    setSubmitting(true);
    try {
      setMessage((await onRequest(parsed.data)).message);
    } catch (err) {
      setFormError(describeError(err));
    } finally {
      setSubmitting(false);
    }
  }

  if (message) return <FormAlert tone="success">{message}</FormAlert>;
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4" aria-busy={submitting}>
      {formError ? <FormAlert tone="error">{formError}</FormAlert> : null}
      <Input
        label="Email"
        type="email"
        name="email"
        autoComplete="email"
        inputMode="email"
        required
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        error={error}
      />
      <Button type="submit" size="lg" loading={submitting}>
        {submitLabel}
      </Button>
    </form>
  );
}
