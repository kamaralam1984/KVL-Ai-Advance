"use client";

import { Delete, Phone, PhoneCall, Settings2, X } from "lucide-react";
import Link from "next/link";
import {
  type KeyboardEvent as ReactKeyboardEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  IconButton,
  Panel,
  Skeleton,
  Tabs,
} from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import { useResource } from "@/features/crm/use-resource";
import { newIdempotencyKey } from "@/features/telephony/labels";
import { useVisiblePoll } from "@/features/telephony/use-visible-poll";
import type {
  DestinationCheck,
  DialerCall,
  DialerCallDetail,
  DialerChannel,
  DialerConfig,
  Favorite,
} from "@/lib/api/contracts";
import { cn } from "@/lib/utilities/cn";

import { ActiveCall } from "./active-call";
import { CallWrapUp } from "./call-wrap-up";
import { ContactContext, ContactSearch } from "./contact-panel";
import { Favorites } from "./favorites";
import { Keypad } from "./keypad";
import { CHANNEL_HELP, CHANNEL_LABEL, DIAL_INPUT, eligibility } from "./labels";
import { RecentCalls } from "./recent-calls";
import { SettingsDialog } from "./settings-dialog";
import { ShellSelect } from "./shell-select";
import { useMicPolicyDocument } from "@/lib/audio/mic-policy";

import { useDialer } from "./use-dialer";
import { NetworkDevice } from "./network-device";
import { useSoftphone } from "./use-softphone";

const REGIONS: ReadonlyArray<[string, string]> = [
  ["IN", "India (+91)"],
  ["US", "United States (+1)"],
  ["GB", "United Kingdom (+44)"],
  ["AE", "UAE (+971)"],
  ["SA", "Saudi Arabia (+966)"],
  ["SG", "Singapore (+65)"],
  ["AU", "Australia (+61)"],
  ["CA", "Canada (+1)"],
  ["DE", "Germany (+49)"],
];
const MAX_INPUT = 32;

function useOnline() {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, []);
  return online;
}

export function DialerWorkspace() {
  useMicPolicyDocument(); // browser softphone needs the dialer's microphone policy
  const { tid, dialer, can } = useDialer();
  const config = useResource(
    tid && can.view ? `${tid}:dialer-config` : null,
    useCallback((s: AbortSignal) => dialer!.config({ signal: s }), [dialer]),
  );
  useVisiblePoll(config.reload, 30_000);

  if (!can.view) {
    return (
      <EmptyState
        title="The dialer isn't available for your role"
        description="Ask a workspace admin for dialer access."
      />
    );
  }
  if (config.error) {
    return (
      <ErrorState
        title="Couldn’t load the dialer"
        description={config.error}
        onRetry={config.reload}
      />
    );
  }
  if (!config.data) return <Skeleton className="h-[34rem]" />;
  return <Workspace config={config.data} setConfig={config.setData} reloadConfig={config.reload} />;
}

function Workspace({
  config,
  setConfig,
  reloadConfig,
}: {
  config: DialerConfig;
  setConfig: (c: DialerConfig) => void;
  reloadConfig: () => void;
}) {
  const { dialer, can } = useDialer();
  const online = useOnline();

  // ---------------------------------------------------------------- caller selection
  const [channel, setChannel] = useState<DialerChannel | "">(config.default_channel ?? "");
  const [providerId, setProviderId] = useState(config.default_provider_id ?? "");
  const [numberId, setNumberId] = useState(config.default_number_id ?? "");
  // A saved default that stops being usable is dropped, never silently replaced.
  const foundProvider = config.providers.find((p) => p.id === providerId);
  const provider = foundProvider?.usable ? foundProvider : null;
  const foundNumber = provider?.numbers.find((n) => n.id === numberId);
  const number = foundNumber?.usable ? foundNumber : null;

  // ---------------------------------------------------------------- destination
  const [raw, setRaw] = useState("");
  const [region, setRegionState] = useState("");
  const [lead, setLead] = useState<{ id: string; name: string } | null>(null);
  const [selectedLead, setSelectedLead] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const intentKey = useRef<string | null>(null);
  // Validation results are stored with the input they answer (never shown for stale input).
  const checkKey = `${raw.trim()}|${region}`;
  const [checked, setChecked] = useState<{ key: string; result: DestinationCheck } | null>(null);
  const check = raw.trim() && checked?.key === checkKey ? checked.result : null;
  const checking = Boolean(raw.trim()) && checked?.key !== checkKey;

  useEffect(() => {
    if (!dialer || !raw.trim()) return;
    const c = new AbortController();
    const id = setTimeout(() => {
      dialer
        .validate(raw, region || null, { signal: c.signal })
        .then((result) => setChecked({ key: checkKey, result }))
        .catch(() => {
          if (c.signal.aborted) return;
          setChecked({
            key: checkKey,
            result: {
              input: raw,
              valid: false,
              e164: null,
              international: null,
              national: null,
              region: null,
              number_type: null,
              reason: "Couldn’t check this number. Try again.",
              lead: null,
            },
          });
        });
    }, 300);
    return () => {
      clearTimeout(id);
      c.abort();
    };
  }, [dialer, raw, region, checkKey]);

  function edit(next: string) {
    const clean = next.slice(0, MAX_INPUT);
    if (!DIAL_INPUT.test(clean)) return;
    setRaw(clean);
    setLead(null); // typing breaks the link to a chosen lead
    intentKey.current = null; // a different number is a new call intent
  }
  function setRegion(next: string) {
    setRegionState(next);
    intentKey.current = null;
  }
  /** Fill the dialer from a lead, favorite or past call — never places the call. */
  function fill(destination: string, linked: { id: string; name: string } | null) {
    setRaw(destination);
    setLead(linked);
    intentKey.current = null;
  }
  function press(sym: string) {
    if (sym === "*" || sym === "#") return; // tones only during a call
    edit(raw + sym);
  }

  // ---------------------------------------------------------------- the call
  const [detail, setDetail] = useState<DialerCallDetail | null>(null);
  const [placing, setPlacing] = useState(false);
  const [busy, setBusy] = useState<"hangup" | "reconcile" | null>(null);
  const [callError, setCallError] = useState<string | null>(null);
  const [lastSync, setLastSync] = useState<number | null>(null);
  const [historyKey, setHistoryKey] = useState(0);
  const softphone = useSoftphone(
    useCallback((pid: string) => dialer!.softphoneToken(pid), [dialer]),
  );

  // Recover the authoritative state after a refresh / reconnect.
  useEffect(() => {
    if (!dialer) return;
    const c = new AbortController();
    dialer
      .activeCall({ signal: c.signal })
      .then((d) => {
        if (d) {
          setDetail(d);
          setLastSync(Date.now());
        }
      })
      .catch(() => undefined);
    return () => c.abort();
  }, [dialer]);

  const refreshCall = useCallback(() => {
    if (!dialer || !detail) return;
    dialer
      .call(detail.call.id)
      .then((d) => {
        setDetail(d);
        setLastSync(Date.now());
        if (d.call.terminal) setHistoryKey((k) => k + 1);
      })
      .catch(() => undefined);
  }, [dialer, detail]);
  const activeCall = detail && !detail.call.terminal;
  useVisiblePoll(refreshCall, activeCall && online ? 2_000 : null);

  const callReason = (() => {
    if (!can.call) return "Placing calls needs the dialer and call permissions.";
    if (!online) return "You’re offline.";
    if (activeCall) return "Finish the current call first.";
    if (!channel) return config.channels.phone_bridge?.reason ?? "Choose how you'll talk.";
    if (!config.channels[channel]?.available) return config.channels[channel]?.reason ?? undefined;
    if (!provider) return "Choose a provider.";
    if (!provider.usable) return provider.reason ?? "Provider unavailable.";
    if (channel === "phone_bridge" && !provider.phone_bridge)
      return "This provider can't do phone-bridge calls.";
    if (channel === "softphone" && !provider.softphone)
      return "The softphone isn't enabled on this provider.";
    if (!number) return "Choose the number to call from.";
    if (!number.usable) return number.reason ?? "Number unavailable.";
    if (!raw.trim()) return "Enter a number.";
    if (checking || !check) return "Checking the number…";
    if (!check.valid) return check.reason ?? "Invalid number.";
    if (check.lead && check.lead.eligibility !== "eligible")
      return `This number belongs to ${check.lead.name}: ${eligibility(check.lead.eligibility).label.toLowerCase()}.`;
    if (check.e164 === number.number) return "A number can't call itself.";
    return undefined;
  })();

  async function placeCall() {
    if (!dialer || callReason || !check?.e164 || !channel) return;
    setPlacing(true);
    setCallError(null);
    intentKey.current ??= newIdempotencyKey();
    try {
      const d = await dialer.placeCall({
        channel,
        provider_id: providerId,
        from_number_id: numberId,
        ...(lead ? { lead_id: lead.id } : { to: check.e164 }),
        idempotency_key: intentKey.current,
      });
      setDetail(d);
      setLastSync(Date.now());
      setHistoryKey((k) => k + 1);
      intentKey.current = null;
      if (d.call.channel === "softphone" && !d.call.terminal) {
        try {
          await softphone.connect(providerId, d.call.id);
        } catch {
          // The browser couldn't connect: release the authorised call so it can't dangle.
          const ended = await dialer.hangup(d.call.id).catch(() => null);
          if (ended) setDetail(ended);
        }
      }
    } catch (err) {
      setCallError(describeError(err));
    } finally {
      setPlacing(false);
    }
  }

  async function hangup() {
    if (!dialer || !detail) return;
    setBusy("hangup");
    setCallError(null);
    try {
      if (detail.call.channel === "softphone") softphone.disconnect();
      setDetail(await dialer.hangup(detail.call.id));
      setHistoryKey((k) => k + 1);
    } catch (err) {
      setCallError(describeError(err));
    } finally {
      setBusy(null);
    }
  }

  async function reconcile() {
    if (!dialer || !detail) return;
    setBusy("reconcile");
    setCallError(null);
    try {
      setDetail(await dialer.reconcile(detail.call.id));
      setLastSync(Date.now());
    } catch (err) {
      setCallError(describeError(err));
    } finally {
      setBusy(null);
    }
  }

  function finish() {
    setDetail(null);
    setCallError(null);
    setRaw("");
    setLead(null);
    softphone.clearError();
    inputRef.current?.focus();
  }

  // Keyboard: digits/+ type into the dialer from anywhere on the page that isn't a field.
  const onGlobalKey = useRef<(e: KeyboardEvent) => void>(() => undefined);
  useEffect(() => {
    onGlobalKey.current = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || activeCall) return;
      const t = e.target as HTMLElement | null;
      if (
        t &&
        (t.closest("input, textarea, select, [contenteditable=true]") || t.isContentEditable)
      )
        return;
      if (/^[0-9+]$/.test(e.key)) {
        e.preventDefault();
        press(e.key);
      } else if (e.key === "Backspace" && raw) {
        e.preventDefault();
        edit(raw.slice(0, -1));
      }
    };
  });
  useEffect(() => {
    const listener = (e: KeyboardEvent) => onGlobalKey.current(e);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  function onInputKey(e: ReactKeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      void placeCall();
    }
  }

  const [tab, setTab] = useState(can.search ? "search" : "recent");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const current =
    check?.valid && check.e164
      ? { e164: check.e164, leadId: lead?.id ?? null, name: lead?.name ?? null }
      : null;

  const providerOptions = useMemo(
    () => [
      { value: "", label: "Choose provider…" },
      ...config.providers.map((p) => ({
        value: p.id,
        label: `${p.display_name}${p.environment === "sandbox" ? " (sandbox)" : ""}${p.usable ? "" : ` — ${p.reason}`}`,
        disabled: !p.usable,
      })),
    ],
    [config.providers],
  );
  const numberOptions = [
    { value: "", label: provider ? "Choose number…" : "Choose a provider first" },
    ...(provider?.numbers ?? []).map((n) => ({
      value: n.id,
      label: `${n.number ?? "Hidden"}${n.label ? ` · ${n.label}` : ""}${n.usable ? "" : ` — ${n.reason}`}`,
      disabled: !n.usable,
    })),
  ];

  const noProviders = config.providers.length === 0;

  return (
    <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)] xl:grid-cols-[minmax(0,20rem)_minmax(0,30rem)_minmax(0,1fr)]">
      {/* ---------------------------------------------------------- device */}
      <Panel
        surface="shell"
        title="Dialer"
        icon={<Phone size={16} />}
        className="lg:col-start-2 lg:row-start-1 xl:col-start-2"
        actions={
          <IconButton
            tone="shell"
            label="Dialer settings"
            icon={<Settings2 size={16} />}
            onClick={() => setSettingsOpen(true)}
          />
        }
        bodyClassName="flex flex-col gap-4"
      >
        {!online ? (
          <FormAlert tone="error">
            You’re offline. Calls and live status resume when you reconnect.
          </FormAlert>
        ) : null}
        {noProviders ? (
          <div className="rounded-[var(--radius-md)] border border-shell-border bg-shell-bg p-4 text-sm text-shell-muted">
            No telephony provider is connected yet.{" "}
            {can.manageProviders ? (
              <Link
                href="/telephony/providers/new"
                className="font-medium text-secondary underline-offset-2 hover:underline"
              >
                Connect one under Telecom
              </Link>
            ) : (
              "Ask an admin to connect one under Telecom."
            )}
          </div>
        ) : null}

        {detail ? (
          <>
            <ActiveCall
              detail={detail}
              softphone={softphone}
              onHangup={hangup}
              onReconcile={reconcile}
              busy={busy}
              error={callError}
              lastSync={lastSync}
              live={online}
            />
            {detail.call.channel === "softphone" ? <NetworkDevice softphone={softphone} /> : null}
            {detail.call.terminal ? (
              <Button
                tone="shell"
                variant="secondary"
                leadingIcon={<PhoneCall size={16} />}
                onClick={finish}
              >
                New call
              </Button>
            ) : null}
          </>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <ShellSelect
                label="Talk via"
                value={channel}
                onChange={(v) => setChannel(v as DialerChannel | "")}
                hint={channel ? CHANNEL_HELP[channel] : null}
                className="col-span-2"
                options={[
                  { value: "", label: "Choose…" },
                  ...(["phone_bridge", "softphone"] as const).map((c) => ({
                    value: c,
                    label: `${CHANNEL_LABEL[c]}${config.channels[c]?.available ? "" : " — unavailable"}`,
                    disabled: !config.channels[c]?.available,
                  })),
                ]}
              />
              <ShellSelect
                label="Provider"
                value={provider ? providerId : ""}
                onChange={(v) => {
                  setProviderId(v);
                  setNumberId("");
                }}
                options={providerOptions}
              />
              <ShellSelect
                label="Call from"
                value={number ? numberId : ""}
                onChange={setNumberId}
                options={numberOptions}
                disabled={!provider}
              />
            </div>
            {!config.channels.phone_bridge?.available &&
            !config.channels.softphone?.available &&
            !noProviders ? (
              <p className="text-xs text-shell-muted">
                {config.channels.phone_bridge?.reason}{" "}
                <button
                  type="button"
                  onClick={() => setSettingsOpen(true)}
                  className="font-medium text-secondary underline-offset-2 hover:underline"
                >
                  Open dialer settings
                </button>
              </p>
            ) : null}

            <div className="rounded-[var(--radius-md)] border border-shell-border bg-shell-bg px-3 pt-3 pb-2">
              <div className="flex items-center gap-2">
                <label htmlFor="dialer-number" className="sr-only">
                  Number to call
                </label>
                <input
                  ref={inputRef}
                  id="dialer-number"
                  value={raw}
                  onChange={(e) => edit(e.target.value)}
                  onKeyDown={onInputKey}
                  inputMode="tel"
                  autoComplete="off"
                  placeholder="Enter a number"
                  aria-describedby="dialer-number-status"
                  aria-invalid={check && !check.valid ? true : undefined}
                  className="min-w-0 flex-1 bg-transparent text-center font-mono text-2xl tracking-wide text-shell-text tabular-nums placeholder:text-base placeholder:tracking-normal placeholder:text-shell-muted/70 focus-visible:outline-none"
                />
                <IconButton
                  tone="shell"
                  label="Delete last digit"
                  icon={<Delete size={18} />}
                  disabledReason={!raw ? "Nothing to delete." : undefined}
                  onClick={() => edit(raw.slice(0, -1))}
                />
                <IconButton
                  tone="shell"
                  label="Clear number"
                  icon={<X size={18} />}
                  disabledReason={!raw ? "Nothing to clear." : undefined}
                  onClick={() => edit("")}
                />
              </div>
              <div
                id="dialer-number-status"
                aria-live="polite"
                className="mt-1 min-h-5 text-center text-xs"
              >
                {!raw ? (
                  <span className="text-shell-muted">Type, paste or use the keypad.</span>
                ) : checking && !check ? (
                  <span className="text-shell-muted">Checking…</span>
                ) : check?.valid ? (
                  <span className="text-success">
                    {check.international} · {check.region}
                    {check.number_type && check.number_type !== "other"
                      ? ` · ${check.number_type.replace(/_/g, " ")}`
                      : ""}
                  </span>
                ) : check ? (
                  <span className="text-warning">{check.reason}</span>
                ) : null}
              </div>
              {lead || check?.lead ? (
                <div className="mt-1 flex items-center justify-center gap-2 text-xs text-shell-text">
                  <span>{lead?.name ?? check?.lead?.name}</span>
                  {check?.lead ? (
                    <Badge surface="shell" tone={eligibility(check.lead.eligibility).tone}>
                      {eligibility(check.lead.eligibility).label}
                    </Badge>
                  ) : null}
                </div>
              ) : null}
            </div>

            <ShellSelect
              label="Country for numbers without +"
              value={region}
              onChange={setRegion}
              options={[
                {
                  value: "",
                  label: config.default_region
                    ? `Workspace default (${config.default_region})`
                    : "None — include +country code",
                },
                ...REGIONS.map(([value, label]) => ({ value, label })),
              ]}
            />

            <Keypad onPress={press} />

            {callError ? <FormAlert tone="error">{callError}</FormAlert> : null}
            {check?.valid && number && provider && channel ? (
              <p className="text-center text-xs text-shell-muted">
                Calling <span className="font-mono text-shell-text">{check.e164}</span> from{" "}
                <span className="font-mono text-shell-text">{number.number}</span> via{" "}
                {provider.display_name}
                {provider.environment === "production" ? " (production)" : " (sandbox)"}
                {channel === "phone_bridge" && config.settings.bridge_phone
                  ? ` · rings ${config.settings.bridge_phone} first`
                  : ""}
              </p>
            ) : null}
            <Button
              variant="success"
              size="lg"
              leadingIcon={<Phone size={18} />}
              loading={placing}
              disabledReason={callReason}
              onClick={placeCall}
              className={cn("w-full", !callReason && "shadow-[0_0_0_3px_rgb(47_191_113/0.18)]")}
            >
              Call
            </Button>
            {channel === "softphone" ? <NetworkDevice softphone={softphone} /> : null}
          </>
        )}
      </Panel>

      {/* ---------------------------------------------------------- context / wrap-up */}
      <Panel
        title={detail ? "Call notes & outcome" : selectedLead ? "Lead" : "Context"}
        className="lg:col-span-2 lg:row-start-2 xl:col-span-1 xl:col-start-3 xl:row-start-1"
      >
        {detail ? (
          <CallWrapUp
            key={detail.call.id}
            detail={detail}
            defaultZone={config.timezone}
            onChanged={refreshCall}
          />
        ) : selectedLead ? (
          <ContactContext
            leadId={selectedLead}
            canDial={can.call}
            onClose={() => setSelectedLead(null)}
            onUseNumber={(id, phone, name) => {
              fill(phone, { id, name });
              inputRef.current?.focus();
            }}
          />
        ) : (
          <EmptyState
            compact
            title="Choose a lead or place a call"
            description="Lead details, call notes, the outcome and callbacks appear here."
          />
        )}
      </Panel>

      {/* ---------------------------------------------------------- lookup / history */}
      <Panel className="lg:col-start-1 lg:row-start-1 lg:row-span-1" bodyClassName="p-3">
        <Tabs
          label="Contacts and history"
          value={tab}
          onValueChange={setTab}
          items={[
            {
              id: "search",
              label: "Leads",
              content: <ContactSearch selectedId={selectedLead} onSelect={setSelectedLead} />,
              disabled: !can.search,
            },
            {
              id: "recent",
              label: "Recent",
              content: (
                <RecentCalls
                  refreshKey={historyKey}
                  defaultZone={config.timezone}
                  onRedial={(c: DialerCall) => {
                    if (activeCall) return;
                    finish();
                    fill(
                      c.destination,
                      c.lead_id && c.lead_name ? { id: c.lead_id, name: c.lead_name } : null,
                    );
                  }}
                />
              ),
            },
            {
              id: "favorites",
              label: "Favorites",
              content: (
                <Favorites
                  current={current}
                  onPick={(f: Favorite) => {
                    if (activeCall) return;
                    fill(
                      f.destination,

                      f.lead_id ? { id: f.lead_id, name: f.lead_name ?? f.display_name } : null,
                    );
                  }}
                />
              ),
            },
          ]}
        />
      </Panel>

      {settingsOpen ? (
        <SettingsDialog
          open
          config={config}
          onClose={() => setSettingsOpen(false)}
          onSaved={(c) => {
            setConfig(c);
            reloadConfig();
            if (!channel && c.default_channel) setChannel(c.default_channel);
            if (!providerId && c.default_provider_id) setProviderId(c.default_provider_id);
            if (!numberId && c.default_number_id) setNumberId(c.default_number_id);
          }}
        />
      ) : null}
    </div>
  );
}
