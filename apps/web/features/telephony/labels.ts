import type { BadgeTone } from "@/components/ui";

/** Normalised call statuses (API lifecycle) → human labels + tones. Never invented client-side. */
export const CALL_STATUS_LABEL: Record<string, string> = {
  created: "Created",
  queued: "Queued",
  initiating: "Initiating",
  ringing: "Ringing",
  answered: "Answered",
  in_progress: "In progress",
  completed: "Completed",
  busy: "Busy",
  no_answer: "No answer",
  failed: "Failed",
  cancelled: "Cancelled",
  rejected: "Rejected",
  unknown: "Unknown — needs check",
};

export const CALL_STATUS_TONE: Record<string, BadgeTone> = {
  created: "neutral",
  queued: "info",
  initiating: "info",
  ringing: "info",
  answered: "success",
  in_progress: "success",
  completed: "success",
  busy: "warning",
  no_answer: "warning",
  failed: "danger",
  cancelled: "neutral",
  rejected: "danger",
  unknown: "warning",
};

export const PROVIDER_STATUS_LABEL: Record<string, string> = {
  not_configured: "Not configured",
  configured: "Not tested",
  testing: "Testing",
  connected: "Connected",
  degraded: "Degraded",
  disconnected: "Disconnected",
  disabled: "Disabled",
  error: "Connection failed",
};

export const PROVIDER_STATUS_TONE: Record<string, BadgeTone> = {
  not_configured: "neutral",
  configured: "warning",
  testing: "info",
  connected: "success",
  degraded: "warning",
  disconnected: "danger",
  disabled: "neutral",
  error: "danger",
};

export const NUMBER_STATUS_TONE: Record<string, BadgeTone> = {
  active: "success",
  inactive: "neutral",
  released: "warning",
};

export const EVENT_STATUS_TONE: Record<string, BadgeTone> = {
  processed: "success",
  received: "info",
  ignored: "neutral",
  failed: "danger",
};

export const CALL_STATUS_FILTERS = [
  "active",
  "queued",
  "ringing",
  "in_progress",
  "completed",
  "busy",
  "no_answer",
  "failed",
  "cancelled",
  "unknown",
] as const;

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return "—";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

/** Cryptographically random idempotency key (one per user intent, reused on retry). */
export function newIdempotencyKey(): string {
  return `web-${crypto.randomUUID()}`;
}

/** Capability flags reported by the provider adapter after a passing connection test. */
export const CAPABILITY_LABEL: Record<string, string> = {
  outbound_calls: "Outbound calls",
  inbound_calls: "Inbound calls",
  hangup: "Hang up calls",
  number_listing: "Number sync",
  status_callbacks: "Status webhooks",
  call_lookup: "Call status lookup",
  recording_metadata: "Recording metadata",
};

export const AUDIT_LABEL: Record<string, string> = {
  "telephony.provider.created": "Provider added",
  "telephony.provider.updated": "Settings changed",
  "telephony.provider.credentials_rotated": "Credentials rotated",
  "telephony.provider.tested": "Connection tested",
  "telephony.provider.activated": "Activated for calling",
  "telephony.provider.disabled": "Disabled",
  "telephony.provider.deleted": "Removed",
  "telephony.numbers.synced": "Numbers synced",
};
