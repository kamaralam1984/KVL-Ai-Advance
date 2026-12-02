"use client";

import { hardNavigate } from "@/lib/utilities/hard-navigate";
import { Building2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { AuthCard, FormAlert } from "@/features/auth/auth-ui";
import { consumeFragmentToken, describeError } from "@/features/auth/schemas";
import { api, ApiError } from "@/lib/api/client";
import type { InvitationPreview, Me } from "@/lib/api/contracts";
import { formatDateTime } from "@/lib/utilities/format";

// Survives the sign-in / sign-up detour in the same tab; never sent anywhere but our API.
const STORAGE_KEY = "kvl.pendingInvitation";
const NEXT = encodeURIComponent("/invitations/accept");

function readStored(): string | null {
  try {
    return window.sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}
function store(token: string | null) {
  try {
    if (token) window.sessionStorage.setItem(STORAGE_KEY, token);
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    /* storage unavailable: user can reopen the email link */
  }
}

type State =
  | { kind: "loading" }
  | { kind: "invalid"; message: string }
  | { kind: "ready"; preview: InvitationPreview; me: Me | null };

export function AcceptInvitation() {
  const token = useRef<string | null>(null);
  const started = useRef(false);
  const [state, setState] = useState<State>({ kind: "loading" });
  const [accepting, setAccepting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    token.current = consumeFragmentToken() ?? readStored();
    if (!token.current) {
      const id = setTimeout(
        () => setState({ kind: "invalid", message: "Open the invitation link from your email." }),
        0,
      );
      return () => clearTimeout(id);
    }
    store(token.current);
    Promise.all([api.previewInvitation(token.current), api.me().catch(() => null)])
      .then(([preview, me]) => setState({ kind: "ready", preview, me }))
      .catch((err: unknown) => {
        store(null);
        setState({ kind: "invalid", message: describeError(err) });
      });
  }, []);

  async function accept() {
    if (!token.current) return;
    setAccepting(true);
    setError(null);
    try {
      await api.acceptInvitation(token.current);
      store(null);
      hardNavigate("/control-center");
    } catch (err) {
      setAccepting(false);
      if (err instanceof ApiError && err.code === "invitation_invalid") store(null);
      setError(describeError(err));
    }
  }

  if (state.kind === "loading") {
    return (
      <AuthCard title="Workspace invitation">
        <p className="flex items-center gap-2 text-sm text-panel-muted">
          <Spinner size="sm" label="Checking invitation" /> Checking your invitation…
        </p>
      </AuthCard>
    );
  }
  if (state.kind === "invalid") {
    return (
      <AuthCard
        title="Invitation not valid"
        footer={
          <Link href="/login" className="font-medium text-primary hover:underline">
            Go to sign in
          </Link>
        }
      >
        <FormAlert tone="error">{state.message}</FormAlert>
        <p className="mt-3 text-sm text-panel-muted">
          Ask the person who invited you to send a new invitation.
        </p>
      </AuthCard>
    );
  }

  const { preview, me } = state;
  return (
    <AuthCard title={`Join ${preview.workspace_name}`}>
      <div className="flex flex-col gap-4">
        <div className="flex items-start gap-3 rounded-[var(--radius-sm)] border border-panel-border bg-panel-sunken p-3">
          <Building2 size={20} aria-hidden="true" className="mt-0.5 text-primary" />
          <p className="text-sm">
            {preview.invited_by ?? "A workspace admin"} invited{" "}
            <strong>{preview.email_hint}</strong> to join <strong>{preview.workspace_name}</strong>{" "}
            as <strong>{preview.role_name}</strong>.
            <span className="block text-xs text-panel-muted">
              Expires {formatDateTime(preview.expires_at)}
            </span>
          </p>
        </div>
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
        {me ? (
          <>
            <p className="text-sm text-panel-muted">
              Signed in as <strong className="text-panel-text">{me.user.email}</strong>. The
              invitation must match this address.
            </p>
            <Button size="lg" loading={accepting} onClick={() => void accept()}>
              Accept and open workspace
            </Button>
          </>
        ) : (
          <>
            <p className="text-sm text-panel-muted">
              Sign in with the invited email address to accept. New to KVL AI CALL? Create an
              account with that address, confirm it, then come back to this page.
            </p>
            <Link
              href={`/login?next=${NEXT}`}
              className="inline-flex h-11 items-center justify-center rounded-[var(--radius-sm)] bg-primary text-[15px] font-medium text-white hover:bg-primary-hover"
            >
              Sign in to accept
            </Link>
            <Link
              href="/register"
              className="text-center text-sm font-medium text-primary hover:underline"
            >
              Create an account
            </Link>
          </>
        )}
      </div>
    </AuthCard>
  );
}
