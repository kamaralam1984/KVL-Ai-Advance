"use client";

import { type FormEvent, useState } from "react";

import { Button, Dialog, Input, Select } from "@/components/ui";
import { FormAlert } from "@/features/auth/auth-ui";
import { describeError } from "@/features/auth/schemas";
import type { DialerChannel, DialerConfig } from "@/lib/api/contracts";

import { CHANNEL_HELP, CHANNEL_LABEL } from "./labels";
import { useDialer } from "./use-dialer";

/** Per-user dialer settings: bridge phone, preferred channel and default caller. */
export function SettingsDialog({
  open,
  onClose,
  config,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  config: DialerConfig;
  onSaved: (c: DialerConfig) => void;
}) {
  const { dialer } = useDialer();
  const s = config.settings;
  const [bridge, setBridge] = useState(s.bridge_phone ?? "");
  const [channel, setChannel] = useState<string>(s.preferred_channel ?? "");
  const [pair, setPair] = useState(
    s.default_provider_id && s.default_number_id
      ? `${s.default_provider_id}|${s.default_number_id}`
      : "",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pairs = config.providers.flatMap((p) =>
    p.numbers
      .filter((n) => n.usable && p.usable)
      .map((n) => ({
        value: `${p.id}|${n.id}`,
        label: `${n.number ?? "Hidden"}${n.label ? ` (${n.label})` : ""} — ${p.display_name}`,
      })),
  );

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!dialer) return;
    setBusy(true);
    setError(null);
    const [pid, nid] = pair ? pair.split("|") : [null, null];
    try {
      const next = await dialer.saveSettings({
        bridge_phone: bridge.trim() || null,
        preferred_channel: (channel || null) as DialerChannel | null,
        default_provider_id: pid ?? null,
        default_number_id: nid ?? null,
      });
      onSaved(next);
      onClose();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Dialer settings"
      description="These apply to you only."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="dialer-settings" loading={busy}>
            Save settings
          </Button>
        </>
      }
    >
      <form id="dialer-settings" onSubmit={save} className="flex flex-col gap-4">
        <Input
          label="Your bridge phone"
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          value={bridge}
          onChange={(e) => setBridge(e.target.value)}
          placeholder="+91 98765 43210"
          hint="Phone-bridge calls ring this number first; you talk on it. On Twilio trial accounts it must be a verified number."
        />
        <Select
          label="Preferred way to talk"
          value={channel}
          onChange={(e) => setChannel(e.target.value)}
          hint={channel ? CHANNEL_HELP[channel] : "Choose per call."}
          options={[
            { value: "", label: "No preference" },
            { value: "phone_bridge", label: CHANNEL_LABEL.phone_bridge! },
            { value: "softphone", label: CHANNEL_LABEL.softphone! },
          ]}
        />
        <Select
          label="Default caller number"
          value={pair}
          onChange={(e) => setPair(e.target.value)}
          hint="Never switched silently: if it stops being usable, you'll be asked to choose."
          options={[{ value: "", label: "None — choose each time" }, ...pairs]}
        />
        {error ? <FormAlert tone="error">{error}</FormAlert> : null}
      </form>
    </Dialog>
  );
}
