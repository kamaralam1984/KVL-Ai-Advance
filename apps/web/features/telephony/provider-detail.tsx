"use client";

import { CheckCircle2, Copy, RefreshCw, XCircle } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

import {
  Badge,
  Button,
  Dialog,
  ErrorState,
  Panel,
  Skeleton,
  TableShell,
  useToast,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { relativeTime } from "@/features/dashboard/format";
import type { Provider } from "@/lib/api/contracts";

import { ProviderStatusChip } from "./chips";
import { AUDIT_LABEL, CAPABILITY_LABEL, EVENT_STATUS_TONE } from "./labels";
import { CredentialFields } from "./provider-form";
import { SetupSteps } from "./setup-steps";
import { useTelephony } from "./use-telephony";
import { useVisiblePoll } from "./use-visible-poll";

const TEST_FRESH_MS = 24 * 60 * 60 * 1000;
/** ADR-603: polling is the Phase 6 realtime channel for provider status, events and audit. */
const PROVIDER_POLL_MS = 15_000;

function activationBlocker(p: Provider, allowed: boolean): string | undefined {
  if (!allowed) return "Only workspace owners and admins can activate providers.";
  if (p.enabled) return "This provider is already active.";
  if (p.status !== "connected" || p.last_test_result !== "passed")
    return "Run a successful connection test first.";
  if (!p.last_test_at || Date.now() - new Date(p.last_test_at).getTime() > TEST_FRESH_MS)
    return "The last successful test is older than 24 hours — test again.";
  return undefined;
}

export function ProviderDetail({ providerId }: { providerId: string }) {
  const router = useRouter();
  const created = useSearchParams().get("created") === "1";
  const { notify } = useToast();
  const { tid, tel, can } = useTelephony();
  const prov = useResource(
    tid && `${tid}:tel-provider:${providerId}`,
    useCallback((s: AbortSignal) => tel!.provider(providerId, { signal: s }), [tel, providerId]),
  );
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rotateOpen, setRotateOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [diagTick, setDiagTick] = useState(0);
  useVisiblePoll(prov.reload, busy ? null : PROVIDER_POLL_MS);

  const run = useCallback(
    async (label: string, fn: () => Promise<Provider | void>, success?: string) => {
      setBusy(label);
      setError(null);
      try {
        const res = await fn();
        if (res) prov.setData(res);
        if (success) notify({ title: success, tone: "success" });
        setDiagTick((t) => t + 1);
      } catch (err) {
        setError(describeError(err));
      } finally {
        setBusy(null);
      }
    },
    [prov, notify],
  );

  if (prov.error)
    return (
      <Panel>
        <ErrorState title="Couldn’t load provider" description={prov.error} onRetry={prov.reload} />
      </Panel>
    );
  if (!prov.data || !tel) return <Skeleton className="h-96 rounded-[var(--radius-lg)]" />;
  const p = prov.data;
  const testReason = can.testProviders
    ? undefined
    : "Only workspace owners and admins can test providers.";
  const activateReason = activationBlocker(p, can.activateProviders);
  const disableReason = !can.disableProviders
    ? "Only workspace owners and admins can disable providers."
    : !p.enabled
      ? "This provider is not active."
      : undefined;
  const manageReason = can.manageProviders
    ? undefined
    : "Only workspace owners and admins can change credentials.";
  const syncReason = !can.manageNumbers
    ? "Requires permission to manage numbers."
    : p.status !== "connected"
      ? "Numbers can be synced after a successful connection test."
      : undefined;

  const passed = p.status === "connected" && p.last_test_result === "passed";
  const setupStep = p.enabled || p.status === "disabled" ? null : passed ? 5 : 4;

  return (
    <div className="flex flex-col gap-4">
      {created ? (
        <FormAlert tone="success">
          Provider saved with encrypted credentials. It is not connected yet — run a connection test
          to verify it with the carrier.
        </FormAlert>
      ) : null}
      {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      {setupStep !== null ? (
        <Panel title="Setup progress">
          <SetupSteps current={setupStep} />
          <p className="mt-3 text-[13px] text-panel-muted">
            {setupStep === 4
              ? "Run a live connection test. Only a successful response from the provider marks it connected."
              : "Test passed. Review the capabilities the provider reported, then activate it for calling."}
          </p>
        </Panel>
      ) : null}
      <Panel
        title={p.display_name}
        actions={<ProviderStatusChip status={p.status} enabled={p.enabled} />}
      >
        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
          <Item label="Provider">{p.provider_name}</Item>
          <Item label="Environment">
            {p.environment === "production" ? "Production" : "Sandbox"}
          </Item>
          <Item label="Credentials">
            <span className="font-mono">{p.credential_hint ?? "Missing"}</span> (encrypted)
          </Item>
          <Item label="Last connection test">
            {p.last_test_at ? (
              <span className="inline-flex items-center gap-1">
                {p.last_test_result === "passed" ? (
                  <CheckCircle2 size={14} className="text-success-ink" aria-hidden="true" />
                ) : (
                  <XCircle size={14} className="text-danger-ink" aria-hidden="true" />
                )}
                {relativeTime(p.last_test_at)} — {p.last_test_message}
              </span>
            ) : (
              "Never tested"
            )}
          </Item>
          <Item label="Webhook URL" wide>
            <span className="flex items-center gap-2">
              <code className="truncate rounded bg-panel-sunken px-1.5 py-0.5 text-xs">
                {p.webhook_url}
              </code>
              <Button
                size="sm"
                variant="ghost"
                aria-label="Copy webhook URL"
                onClick={() =>
                  void navigator.clipboard
                    ?.writeText(p.webhook_url)
                    .then(() => notify({ title: "Webhook URL copied", tone: "success" }))
                }
              >
                <Copy size={14} aria-hidden="true" />
              </Button>
            </span>
            <span className="mt-1 block text-xs text-panel-muted">
              KVL sets this per call as the status callback. Events are accepted only with a valid
              provider signature.
            </span>
          </Item>
          <Item label="Last provider event">
            {p.last_event_at ? relativeTime(p.last_event_at) : "None received yet"}
          </Item>
        </dl>
        <div className="mt-4 flex flex-wrap gap-2 border-t border-panel-border pt-4">
          <Button
            loading={busy === "test"}
            disabled={!!testReason || !!busy}
            disabledReason={testReason}
            onClick={() =>
              void run("test", () => tel.testProvider(p.id), undefined).then(() =>
                setDiagTick((t) => t + 1),
              )
            }
          >
            Test connection
          </Button>
          <Button
            variant="success"
            loading={busy === "activate"}
            disabled={!!activateReason || !!busy}
            disabledReason={activateReason}
            onClick={() => void run("activate", () => tel.activate(p.id), "Provider activated")}
          >
            Activate for calling
          </Button>
          <Button
            variant="secondary"
            loading={busy === "sync"}
            disabled={!!syncReason || !!busy}
            disabledReason={syncReason}
            onClick={() =>
              void run("sync", async () => {
                const r = await tel.syncNumbers(p.id);
                notify({
                  title: "Numbers synced",
                  description: `${r.found ?? 0} on the account, ${r.added ?? 0} new, ${r.released ?? 0} released.`,
                  tone: "success",
                });
              })
            }
          >
            <RefreshCw size={14} aria-hidden="true" /> Sync numbers
          </Button>
          <Button
            variant="secondary"
            disabled={!!manageReason || !!busy}
            disabledReason={manageReason}
            onClick={() => setRotateOpen(true)}
          >
            Rotate credentials
          </Button>
          <Button
            variant="secondary"
            loading={busy === "disable"}
            disabled={!!disableReason || !!busy}
            disabledReason={disableReason}
            onClick={() => void run("disable", () => tel.disable(p.id), "Provider disabled")}
          >
            Disable
          </Button>
          <Button
            variant="danger"
            disabled={!!manageReason || !!busy}
            disabledReason={manageReason}
            onClick={() => setDeleteOpen(true)}
          >
            Remove
          </Button>
        </div>
      </Panel>

      <CapabilitySummary provider={p} />
      {can.diagnostics ? <Diagnostics providerId={p.id} tick={diagTick} /> : null}
      {can.diagnostics ? <AuditHistory providerId={p.id} tick={diagTick} /> : null}

      <RotateDialog
        open={rotateOpen}
        provider={p}
        onClose={() => setRotateOpen(false)}
        onRotated={(np) => {
          prov.setData(np);
          setRotateOpen(false);
          notify({
            title: "Credentials replaced",
            description: "The old secret was destroyed. Test the connection, then activate again.",
            tone: "success",
          });
        }}
      />
      <Dialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        title="Remove provider?"
        description="Stored credentials are destroyed and its numbers become inactive. Call history is kept."
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={busy === "delete"}
              onClick={() =>
                void run("delete", async () => {
                  await tel.removeProvider(p.id);
                  router.push("/telephony");
                })
              }
            >
              Remove provider
            </Button>
          </>
        }
      />
    </div>
  );
}

function Item({
  label,
  wide,
  children,
}: {
  label: string;
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-[13px] text-panel-muted">{label}</dt>
      <dd className="mt-0.5 min-w-0">{children}</dd>
    </div>
  );
}

function RotateDialog({
  open,
  provider,
  onClose,
  onRotated,
}: {
  open: boolean;
  provider: Provider;
  onClose: () => void;
  onRotated: (p: Provider) => void;
}) {
  const { tid, tel } = useTelephony();
  const types = useResource(
    open && tid ? `${tid}:tel-types` : null,
    useCallback((s: AbortSignal) => tel!.providerTypes({ signal: s }), [tel]),
  );
  const [config, setConfig] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spec = types.data?.find((t) => t.key === provider.provider_key);

  function close() {
    setConfig({});
    setError(null);
    onClose();
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!tel) return;
    setBusy(true);
    setError(null);
    try {
      const np = await tel.rotate(provider.id, config);
      setConfig({});
      onRotated(np);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title="Rotate credentials"
      description="Enter the new credentials. The provider is deactivated until a new test passes."
    >
      {!spec ? (
        types.error ? (
          <FormAlert tone="error">{types.error}</FormAlert>
        ) : (
          <Skeleton className="h-32" />
        )
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
          {error ? <FormAlert tone="error">{error}</FormAlert> : null}
          <CredentialFields
            spec={spec}
            values={config}
            onChange={(k, v) => setConfig((c) => ({ ...c, [k]: v }))}
          />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" loading={busy}>
              Replace credentials
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function Diagnostics({ providerId, tick }: { providerId: string; tick: number }) {
  const { tid, tel, can } = useTelephony();
  const { notify } = useToast();
  const diag = useResource(
    tid && `${tid}:tel-diag:${providerId}:${tick}`,
    useCallback((s: AbortSignal) => tel!.diagnostics(providerId, { signal: s }), [tel, providerId]),
  );
  const events = useResource(
    tid && `${tid}:tel-events:${providerId}:${tick}`,
    useCallback((s: AbortSignal) => tel!.events(providerId, { signal: s }), [tel, providerId]),
  );
  const [replaying, setReplaying] = useState<string | null>(null);
  const { reload: reloadDiag } = diag;
  const { reload: reloadEvents } = events;
  const pollDiag = useCallback(() => {
    reloadDiag();
    reloadEvents();
  }, [reloadDiag, reloadEvents]);
  useVisiblePoll(pollDiag, replaying ? null : PROVIDER_POLL_MS);

  async function replay(id: string) {
    if (!tel) return;
    setReplaying(id);
    try {
      const r = await tel.replay(id);
      notify({ title: `Event replayed: ${r.status}`, tone: "success" });
      events.reload();
      diag.reload();
    } catch (err) {
      notify({ title: "Replay failed", description: describeError(err), tone: "error" });
    } finally {
      setReplaying(null);
    }
  }

  return (
    <div className="grid gap-4 xl:grid-cols-[22rem_minmax(0,1fr)]">
      <Panel title="Diagnostics">
        {diag.error ? (
          <ErrorState title="Couldn’t load" description={diag.error} onRetry={diag.reload} />
        ) : !diag.data ? (
          <Skeleton className="h-48" />
        ) : (
          <div className="flex flex-col gap-3">
            <ul className="flex flex-col gap-2" aria-label="Health checks">
              {diag.data.checks.map((c) => (
                <li key={c.key} className="flex items-start gap-2 text-sm">
                  {c.ok ? (
                    <CheckCircle2
                      size={16}
                      className="mt-0.5 shrink-0 text-success-ink"
                      aria-label="Passing"
                    />
                  ) : (
                    <XCircle
                      size={16}
                      className="mt-0.5 shrink-0 text-danger-ink"
                      aria-label="Failing"
                    />
                  )}
                  <span>
                    <span className="block font-medium">{c.label}</span>
                    <span className="block text-xs text-panel-muted">{c.detail}</span>
                  </span>
                </li>
              ))}
            </ul>
            <dl className="grid grid-cols-2 gap-2 border-t border-panel-border pt-3 text-sm">
              <dt className="text-panel-muted">Calls (24 h)</dt>
              <dd className="text-right tabular">
                {Object.values(diag.data.calls_24h).reduce((a, b) => a + b, 0)}
              </dd>
              <dt className="text-panel-muted">Answered rate (24 h)</dt>
              <dd className="text-right tabular">
                {diag.data.connected_rate_24h == null
                  ? "—"
                  : `${Math.round(diag.data.connected_rate_24h * 100)}%`}
              </dd>
              <dt className="text-panel-muted">Avg. webhook delay</dt>
              <dd className="text-right tabular">
                {diag.data.avg_event_latency_s == null ? "—" : `${diag.data.avg_event_latency_s} s`}
              </dd>
            </dl>
          </div>
        )}
      </Panel>
      <Panel title="Provider events">
        {events.error ? (
          <ErrorState title="Couldn’t load" description={events.error} onRetry={events.reload} />
        ) : !events.data ? (
          <Skeleton className="h-48" />
        ) : (
          <TableShell
            caption="Provider webhook events"
            columns={[
              { key: "event", header: "Event" },
              { key: "status", header: "Processing", width: "w-[7.5rem]" },
              { key: "received", header: "Received", width: "w-[7rem]" },
              { key: "action", header: "", width: "w-[5.5rem]", align: "right" },
            ]}
            isEmpty={events.data.length === 0}
            empty={
              <p className="px-2 py-6 text-center text-sm text-panel-muted">
                No verified webhook events yet.
              </p>
            }
          >
            {events.data.map((e) => {
              const replayReason = !can.replay
                ? "Only owners and admins can replay events."
                : e.processing_status === "processed"
                  ? "Already processed."
                  : undefined;
              return (
                <tr key={e.id} className="border-b border-panel-border last:border-0">
                  <td className="truncate px-2 py-2">
                    <span className="block truncate">{e.event_type}</span>
                    {e.last_error ? (
                      <span className="block truncate text-xs text-danger-ink">{e.last_error}</span>
                    ) : null}
                  </td>
                  <td className="px-2 py-2">
                    <Badge tone={EVENT_STATUS_TONE[e.processing_status] ?? "neutral"}>
                      {e.processing_status}
                    </Badge>
                  </td>
                  <td className="px-2 py-2 text-xs text-panel-muted">
                    {relativeTime(e.received_at)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={replaying === e.id}
                      disabled={!!replayReason}
                      disabledReason={replayReason}
                      onClick={() => void replay(e.id)}
                    >
                      Replay
                    </Button>
                  </td>
                </tr>
              );
            })}
          </TableShell>
        )}
      </Panel>
    </div>
  );
}

function CapabilitySummary({ provider: p }: { provider: Provider }) {
  const verified = p.last_test_result === "passed";
  const flags = Object.entries(CAPABILITY_LABEL);
  const accountType =
    typeof p.capabilities.account_type === "string" ? p.capabilities.account_type : null;
  return (
    <Panel
      title="Capabilities"
      actions={
        verified ? (
          <Badge tone="success">Reported by provider</Badge>
        ) : (
          <Badge tone="neutral">Not verified</Badge>
        )
      }
    >
      {Object.keys(p.capabilities).length === 0 ? (
        <p className="text-sm text-panel-muted">
          Capabilities are discovered from the provider during a successful connection test.
        </p>
      ) : (
        <>
          <ul
            aria-label="Provider capabilities"
            className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4"
          >
            {flags.map(([key, label]) => {
              const on = p.capabilities[key] === true;
              return (
                <li key={key} className="flex items-center gap-2">
                  {on ? (
                    <CheckCircle2
                      size={16}
                      className="shrink-0 text-success-ink"
                      aria-hidden="true"
                    />
                  ) : (
                    <XCircle size={16} className="shrink-0 text-panel-muted" aria-hidden="true" />
                  )}
                  <span>
                    {label}
                    <span className="sr-only">{on ? ": supported" : ": not supported"}</span>
                  </span>
                </li>
              );
            })}
          </ul>
          {accountType ? (
            <p className="mt-3 text-[13px] text-panel-muted">Account type: {accountType}</p>
          ) : null}
          {!verified ? (
            <p className="mt-3 text-[13px] text-warning-ink">
              From an earlier test. Test again to confirm they still apply.
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

function AuditHistory({ providerId, tick }: { providerId: string; tick: number }) {
  const { tid, tel } = useTelephony();
  const audit = useResource(
    tid && `${tid}:tel-audit:${providerId}:${tick}`,
    useCallback((s: AbortSignal) => tel!.audit(providerId, { signal: s }), [tel, providerId]),
  );
  useVisiblePoll(audit.reload, PROVIDER_POLL_MS);
  return (
    <Panel title="Audit history">
      {audit.error ? (
        <ErrorState title="Couldn’t load" description={audit.error} onRetry={audit.reload} />
      ) : !audit.data ? (
        <Skeleton className="h-32" />
      ) : audit.data.length === 0 ? (
        <p className="text-sm text-panel-muted">No recorded changes yet.</p>
      ) : (
        <ol
          aria-label="Provider audit history"
          className="flex flex-col divide-y divide-panel-border"
        >
          {audit.data.map((a) => {
            const result = typeof a.details.result === "string" ? a.details.result : null;
            return (
              <li
                key={a.id}
                className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-sm"
              >
                <span className="font-medium">{AUDIT_LABEL[a.event_type] ?? a.event_type}</span>
                {result ? (
                  <Badge tone={result === "passed" ? "success" : "danger"}>{result}</Badge>
                ) : null}
                <span className="text-panel-muted">{a.actor_name ?? "System"}</span>
                <time className="ml-auto text-xs text-panel-muted tabular" dateTime={a.created_at}>
                  {relativeTime(a.created_at)}
                </time>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}
