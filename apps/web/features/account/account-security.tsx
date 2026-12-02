"use client";

import { History, KeyRound, LogOut, MonitorSmartphone, ShieldCheck, UserRound } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Panel,
  Skeleton,
  TableShell,
  useToast,
} from "@/components/ui";
import { FormAlert, PasswordGuidance, PasswordInput, ProblemList } from "@/features/auth/auth-ui";
import { useAuth } from "@/features/auth/auth-provider";
import {
  describeError,
  type FieldErrors,
  fieldErrors,
  newPasswordSchema,
  passwordChecks,
  passwordProblems,
} from "@/features/auth/schemas";
import { api } from "@/lib/api/client";
import { IndicatorLamp, KeySwitch } from "@/components/device/peripherals";
import type { MfaStatus, SecurityEvent, SessionInfo } from "@/lib/api/contracts";
import { eventLabel, formatDateTime } from "@/lib/utilities/format";

export function AccountSecurity() {
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
      <div className="flex flex-col gap-4">
        <ProfilePanel />
        <ChangePasswordPanel />
        <MfaPanel />
      </div>
      <div className="flex flex-col gap-4">
        <SessionsPanel />
        <ActivityPanel />
      </div>
    </div>
  );
}

function ProfilePanel() {
  const { me } = useAuth();
  return (
    <Panel title="Profile" icon={<UserRound size={16} />}>
      <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-sm">
        <dt className="text-panel-muted">Name</dt>
        <dd className="truncate">{me.user.full_name}</dd>
        <dt className="text-panel-muted">Email</dt>
        <dd className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="truncate">{me.user.email}</span>
          {me.user.email_verified ? (
            <Badge tone="success">Confirmed</Badge>
          ) : (
            <Badge tone="warning">Unconfirmed</Badge>
          )}
        </dd>
        <dt className="text-panel-muted">Roles</dt>
        <dd className="flex flex-wrap gap-1.5">
          {me.roles.length ? (
            me.roles.map((r) => <Badge key={r}>{r}</Badge>)
          ) : (
            <span className="text-panel-muted">None</span>
          )}
        </dd>
        <dt className="text-panel-muted">Member since</dt>
        <dd>
          {/* Server renders in UTC, the browser in local time: let the client text win. */}
          <time dateTime={me.user.created_at} suppressHydrationWarning>
            {formatDateTime(me.user.created_at)}
          </time>
        </dd>
      </dl>
      <p className="mt-3 text-xs text-panel-muted">
        Team roles are managed in Workspace settings. Editing your name isn&apos;t available yet.
      </p>
    </Panel>
  );
}

function ChangePasswordPanel() {
  const { me, setMe, handleAuthError } = useAuth();
  const { notify } = useToast();
  const [current, setCurrent] = useState("");
  const [values, setValues] = useState({ password: "", confirmPassword: "" });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (submitting) return;
    setFormError(null);
    setProblems([]);
    const parsed = newPasswordSchema.safeParse(values);
    const nextErrors: FieldErrors = parsed.success ? {} : fieldErrors(parsed.error);
    if (!current) nextErrors.current = "Enter your current password.";
    if (Object.keys(nextErrors).length) {
      setErrors(nextErrors);
      return;
    }
    setErrors({});
    setSubmitting(true);
    try {
      setMe(await api.changePassword(current, values.password));
      setCurrent("");
      setValues({ password: "", confirmPassword: "" });
      notify({
        tone: "success",
        title: "Password changed",
        description: "Other sessions were signed out.",
      });
    } catch (err) {
      if (handleAuthError(err)) return;
      setProblems(passwordProblems(err));
      setFormError(describeError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Panel title="Change password" icon={<KeyRound size={16} />}>
      <form onSubmit={onSubmit} noValidate className="flex flex-col gap-3.5" aria-busy={submitting}>
        {formError ? (
          <FormAlert tone="error">
            {formError}
            <ProblemList problems={problems} />
          </FormAlert>
        ) : null}
        {/* Hidden username helps password managers associate the new password. */}
        <input
          type="text"
          name="username"
          autoComplete="username"
          value={me.user.email}
          readOnly
          hidden
        />
        <PasswordInput
          label="Current password"
          name="current-password"
          autoComplete="current-password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          error={errors.current}
        />
        <div>
          <PasswordInput
            label="New password"
            name="new-password"
            autoComplete="new-password"
            maxLength={128}
            value={values.password}
            onChange={(e) => setValues((v) => ({ ...v, password: e.target.value }))}
            error={errors.password}
          />
          <PasswordGuidance
            checks={passwordChecks(values.password, {
              email: me.user.email,
              fullName: me.user.full_name,
            })}
          />
        </div>
        <PasswordInput
          label="Confirm new password"
          name="confirm-password"
          autoComplete="new-password"
          value={values.confirmPassword}
          onChange={(e) => setValues((v) => ({ ...v, confirmPassword: e.target.value }))}
          error={errors.confirmPassword}
        />
        <div>
          <Button type="submit" loading={submitting}>
            Update password
          </Button>
        </div>
        <p className="text-xs text-panel-muted">
          Changing your password signs out every other device and emails you a confirmation.
        </p>
      </form>
    </Panel>
  );
}

function MfaPanel() {
  const { handleAuthError } = useAuth();
  const [status, setStatus] = useState<MfaStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [armed, setArmed] = useState(false);

  const load = useCallback(() => {
    api.mfa
      .status()
      .then(setStatus)
      .catch((e: unknown) => {
        if (!handleAuthError(e)) setError(describeError(e));
      });
  }, [handleAuthError]);
  useEffect(load, [load]);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setCode("");
    } catch (e) {
      if (!handleAuthError(e)) setError(describeError(e));
    } finally {
      setBusy(false);
    }
  }

  const valid = code.trim().length >= 6;
  return (
    <Panel
      title="Two-step sign-in"
      icon={<ShieldCheck size={16} />}
      actions={
        status ? (
          <IndicatorLamp
            color={status.enabled ? "green" : "amber"}
            on
            label={status.enabled ? "On" : "Off"}
            size={10}
          />
        ) : null
      }
    >
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {!status ? (
        <Skeleton className="h-20" />
      ) : !status.available ? (
        <p className="text-sm text-panel-muted">
          Two-step sign-in is not configured on this server (MFA_ENCRYPTION_KEYS is unset). Ask the
          platform operator to set it.
        </p>
      ) : codes ? (
        <div className="flex flex-col gap-3">
          <FormAlert tone="success">
            Save these recovery codes somewhere safe. Each works once, and they are shown only now.
          </FormAlert>
          <ul className="grid grid-cols-2 gap-1.5 font-mono text-sm" aria-label="Recovery codes">
            {codes.map((c) => (
              <li key={c} className="kvl-well rounded px-2 py-1">
                {c}
              </li>
            ))}
          </ul>
          <Button variant="secondary" onClick={() => setCodes(null)}>
            I saved them
          </Button>
        </div>
      ) : status.enabled ? (
        <div className="flex flex-col gap-3 text-sm">
          <p>
            On since {status.enabled_at ? formatDateTime(status.enabled_at) : "—"} ·{" "}
            {status.recovery_codes_left} recovery codes left.
          </p>
          <div className="flex flex-wrap gap-4">
            <IndicatorLamp
              color={status.session_verified ? "green" : "amber"}
              on
              label={status.session_verified ? "This session verified" : "Not verified here"}
              size={10}
            />
            <IndicatorLamp
              color="blue"
              on={status.required_for_platform}
              label="Required for platform tools"
              size={10}
            />
          </div>
          <Input
            label="Code from your app (or a recovery code)"
            autoComplete="one-time-code"
            maxLength={20}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <div className="flex flex-wrap items-end gap-3">
            {!status.session_verified ? (
              <Button
                disabled={!valid || busy}
                onClick={() => run(async () => setStatus(await api.mfa.stepUp(code.trim())))}
              >
                Verify this session
              </Button>
            ) : null}
            <Button
              variant="secondary"
              disabled={!valid || busy}
              onClick={() =>
                run(async () => setCodes((await api.mfa.recoveryCodes(code.trim())).recovery_codes))
              }
            >
              New recovery codes
            </Button>
            <KeySwitch label="Arm turn-off" armed={armed} onArmedChange={setArmed} />
            <Button
              variant="danger"
              disabled={!armed || !valid || busy}
              onClick={() =>
                run(async () => {
                  setStatus(await api.mfa.disable(code.trim()));
                  setArmed(false);
                })
              }
            >
              Turn off
            </Button>
          </div>
        </div>
      ) : setup ? (
        <div className="flex flex-col gap-3 text-sm">
          <p>
            In your authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…)
            add an account with this key, then enter the 6-digit code it shows.
          </p>
          <p className="kvl-well rounded px-3 py-2 font-mono text-[15px] tracking-[0.18em] break-all">
            {setup.secret.match(/.{1,4}/g)?.join(" ")}
          </p>
          <a className="text-[13px] text-primary-ink underline" href={setup.otpauth_uri}>
            Open in an authenticator app on this device
          </a>
          <Input
            label="6-digit code"
            autoComplete="one-time-code"
            inputMode="numeric"
            maxLength={8}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
          <Button
            disabled={!valid || busy}
            onClick={() =>
              run(async () => {
                const out = await api.mfa.confirm(code.trim());
                setCodes(out.recovery_codes);
                setStatus(out.status);
                setSetup(null);
              })
            }
          >
            Turn on two-step sign-in
          </Button>
        </div>
      ) : (
        <div className="flex flex-col gap-3 text-sm">
          <p className="text-panel-muted">
            Protect your account with a code from an authenticator app at every sign-in.
            {status.required_for_platform ? " Platform staff must use it." : ""}
          </p>
          <div>
            <Button
              disabled={busy}
              onClick={() => run(async () => setSetup(await api.mfa.enroll()))}
            >
              Set up two-step sign-in
            </Button>
          </div>
        </div>
      )}
    </Panel>
  );
}

function SessionsPanel() {
  const { handleAuthError, signOut } = useAuth();
  const { notify } = useToast();
  const [sessions, setSessions] = useState<SessionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setSessions((await api.sessions()).sessions);
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }, [handleAuthError]);

  useEffect(() => {
    const id = setTimeout(() => void load(), 0);
    return () => clearTimeout(id);
  }, [load]);

  async function revoke(s: SessionInfo) {
    if (s.current) {
      await signOut();
      return;
    }
    setBusy(s.id);
    try {
      await api.revokeSession(s.id);
      notify({ tone: "success", title: "Session signed out", description: s.device });
      await load();
    } catch (err) {
      if (!handleAuthError(err))
        notify({
          tone: "error",
          title: "Couldn’t sign out session",
          description: describeError(err),
        });
    } finally {
      setBusy(null);
    }
  }

  async function revokeOthers() {
    setBusy("all");
    try {
      const { revoked } = await api.revokeOtherSessions();
      notify({
        tone: "success",
        title: "Other sessions signed out",
        description: `${revoked} session(s) ended.`,
      });
      setConfirmAll(false);
      await load();
    } catch (err) {
      if (!handleAuthError(err))
        notify({
          tone: "error",
          title: "Couldn’t sign out sessions",
          description: describeError(err),
        });
    } finally {
      setBusy(null);
    }
  }

  const others = sessions?.filter((s) => !s.current).length ?? 0;
  return (
    <Panel
      title="Signed-in devices"
      icon={<MonitorSmartphone size={16} />}
      actions={
        <Button
          size="sm"
          variant="secondary"
          leadingIcon={<LogOut size={14} />}
          onClick={() => setConfirmAll(true)}
          disabledReason={
            sessions && others === 0
              ? "No other active sessions"
              : sessions
                ? undefined
                : "Loading sessions"
          }
        >
          Sign out other sessions
        </Button>
      }
    >
      {error ? (
        <ErrorState
          title="Couldn’t load sessions"
          description={error}
          onRetry={load}
          className="py-6"
        />
      ) : !sessions ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-9" />
          <Skeleton className="h-9" />
        </div>
      ) : (
        <TableShell
          caption="Active sessions"
          columns={[
            { key: "device", header: "Device" },
            {
              key: "ip",
              header: "IP address",
              width: "w-[8.5rem]",
              className: "hidden sm:table-cell",
            },
            {
              key: "seen",
              header: "Last active",
              width: "w-[10.5rem]",
              className: "hidden md:table-cell",
            },
            { key: "action", header: "Action", width: "w-[6.5rem]", align: "right" },
          ]}
          isEmpty={sessions.length === 0}
          empty={<EmptyState compact title="No active sessions" />}
        >
          {sessions.map((s) => (
            <tr key={s.id} className="border-b border-panel-border/70 last:border-0">
              <td className="truncate px-2 py-2.5">
                <span className="block truncate font-medium">{s.device}</span>
                <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-panel-muted">
                  {s.current ? <Badge tone="info">This device</Badge> : null}
                  Signed in {formatDateTime(s.created_at)}
                </span>
              </td>
              <td className="tabular hidden truncate px-2 py-2.5 text-panel-muted sm:table-cell">
                {s.ip_address ?? "—"}
              </td>
              <td className="hidden truncate px-2 py-2.5 text-panel-muted md:table-cell">
                {formatDateTime(s.last_seen_at)}
              </td>
              <td className="px-2 py-2.5 text-right">
                <Button
                  size="sm"
                  variant="ghost"
                  loading={busy === s.id}
                  onClick={() => void revoke(s)}
                >
                  {s.current ? "Sign out" : "Revoke"}
                </Button>
              </td>
            </tr>
          ))}
        </TableShell>
      )}
      <Dialog
        open={confirmAll}
        onClose={() => setConfirmAll(false)}
        title="Sign out other sessions?"
        description="Every device except this one will be signed out immediately."
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmAll(false)}>
              Cancel
            </Button>
            <Button variant="danger" loading={busy === "all"} onClick={() => void revokeOthers()}>
              Sign out {others} session{others === 1 ? "" : "s"}
            </Button>
          </>
        }
      />
    </Panel>
  );
}

function ActivityPanel() {
  const { handleAuthError } = useAuth();
  const [events, setEvents] = useState<SecurityEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setEvents((await api.activity()).events);
    } catch (err) {
      if (!handleAuthError(err)) setError(describeError(err));
    }
  }, [handleAuthError]);

  useEffect(() => {
    const id = setTimeout(() => void load(), 0);
    return () => clearTimeout(id);
  }, [load]);

  return (
    <Panel title="Recent security activity" icon={<History size={16} />}>
      {error ? (
        <ErrorState
          title="Couldn’t load activity"
          description={error}
          onRetry={load}
          className="py-6"
        />
      ) : !events ? (
        <Skeleton className="h-24" />
      ) : (
        <SecurityEventTable events={events} caption="Your recent security activity" />
      )}
    </Panel>
  );
}

export function SecurityEventTable({
  events,
  caption,
  showUser = false,
}: {
  events: SecurityEvent[];
  caption: string;
  showUser?: boolean;
}) {
  return (
    <TableShell
      caption={caption}
      columns={[
        { key: "event", header: "Event" },
        { key: "result", header: "Result", width: "w-[5.5rem]" },
        ...(showUser
          ? [
              {
                key: "user",
                header: "User ID",
                width: "w-[7rem]",
                className: "hidden lg:table-cell",
              },
            ]
          : []),
        { key: "ip", header: "IP address", width: "w-[8.5rem]", className: "hidden sm:table-cell" },
        { key: "time", header: "Time", width: "w-[10.5rem]", className: "hidden md:table-cell" },
      ]}
      isEmpty={events.length === 0}
      empty={<EmptyState compact title="No security events yet" />}
    >
      {events.map((e) => (
        <tr key={e.id} className="border-b border-panel-border/70 last:border-0">
          <td className="truncate px-2 py-2.5">
            <span className="font-medium">{eventLabel(e.event_type)}</span>
            <span className="block truncate text-xs text-panel-muted">
              {e.device}
              {typeof e.details.reason === "string"
                ? ` · ${String(e.details.reason).replaceAll("_", " ")}`
                : ""}
            </span>
          </td>
          <td className="px-2 py-2.5">
            <Badge tone={e.outcome === "success" ? "success" : "danger"}>
              {e.outcome === "success" ? "OK" : "Failed"}
            </Badge>
          </td>
          {showUser ? (
            <td
              className="tabular hidden truncate px-2 py-2.5 text-xs text-panel-muted lg:table-cell"
              title={e.user_id ?? undefined}
            >
              {e.user_id ? e.user_id.slice(0, 8) : "—"}
            </td>
          ) : null}
          <td className="tabular hidden truncate px-2 py-2.5 text-panel-muted sm:table-cell">
            {e.ip_address ?? "—"}
          </td>
          <td className="hidden truncate px-2 py-2.5 text-panel-muted md:table-cell">
            {formatDateTime(e.created_at)}
          </td>
        </tr>
      ))}
    </TableShell>
  );
}
