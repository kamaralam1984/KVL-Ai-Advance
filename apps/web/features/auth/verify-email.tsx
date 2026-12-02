"use client";

import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Spinner } from "@/components/ui/spinner";
import { api, ApiError } from "@/lib/api/client";

import { AuthCard, FormAlert } from "./auth-ui";
import { EmailRequestForm } from "./email-request-form";
import { consumeFragmentToken, describeError } from "./schemas";

type State =
  | { kind: "checking" }
  | { kind: "no-token" }
  | { kind: "verified"; message: string }
  | { kind: "failed"; message: string };

export function VerifyEmail() {
  const [state, setState] = useState<State>({ kind: "checking" });
  // Tokens are single-use: guard against React StrictMode's double effect run.
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const token = consumeFragmentToken();
    if (!token) {
      const id = setTimeout(() => setState({ kind: "no-token" }), 0);
      return () => clearTimeout(id);
    }
    api
      .verifyEmail(token)
      .then((res) => setState({ kind: "verified", message: res.message }))
      .catch((err: unknown) =>
        setState({
          kind: "failed",
          message:
            err instanceof ApiError && err.code === "token_expired"
              ? "This confirmation link has expired. Request a new one below."
              : describeError(err),
        }),
      );
  }, []);

  if (state.kind === "checking") {
    return (
      <AuthCard title="Confirming your email">
        <p className="flex items-center gap-2 text-sm text-panel-muted">
          <Spinner size="sm" label="Checking your link" /> Checking your link…
        </p>
      </AuthCard>
    );
  }

  if (state.kind === "verified") {
    return (
      <AuthCard title="Email confirmed">
        <div className="flex flex-col items-center gap-3 text-center">
          <CheckCircle2 size={32} aria-hidden="true" className="text-success" />
          <p role="status" className="text-sm text-panel-muted">
            {state.message}
          </p>
          <Link
            href="/login?reason=verified"
            className="inline-flex h-10 items-center rounded-[var(--radius-sm)] bg-primary px-5 text-sm font-medium text-white hover:bg-primary-hover"
          >
            Continue to sign in
          </Link>
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title={state.kind === "failed" ? "Link not valid" : "Request a confirmation link"}
      description={
        state.kind === "no-token"
          ? "Open the link from your confirmation email, or request a new one."
          : undefined
      }
      footer={
        <Link href="/login" className="font-medium text-primary hover:underline">
          Back to sign in
        </Link>
      }
    >
      {state.kind === "failed" ? (
        <FormAlert tone="error" className="mb-4">
          {state.message}
        </FormAlert>
      ) : null}
      <EmailRequestForm
        submitLabel="Send new confirmation link"
        onRequest={(email) => api.resendVerification(email)}
      />
    </AuthCard>
  );
}
