import type { BadgeTone } from "@/components/ui";

export { CALL_STATUS_LABEL, CALL_STATUS_TONE, formatDuration } from "@/features/telephony/labels";

export const KEYPAD: ReadonlyArray<{ key: string; letters: string }> = [
  { key: "1", letters: "" },
  { key: "2", letters: "ABC" },
  { key: "3", letters: "DEF" },
  { key: "4", letters: "GHI" },
  { key: "5", letters: "JKL" },
  { key: "6", letters: "MNO" },
  { key: "7", letters: "PQRS" },
  { key: "8", letters: "TUV" },
  { key: "9", letters: "WXYZ" },
  { key: "*", letters: "" },
  { key: "0", letters: "+" },
  { key: "#", letters: "" },
];

/** Characters a destination may contain (formatting is stripped by the API). */
export const DIAL_INPUT = /^[0-9+()\-.\s]*$/;
export const DTMF = /^[0-9*#]$/;

export const CHANNEL_LABEL: Record<string, string> = {
  phone_bridge: "Phone bridge",
  softphone: "Browser softphone",
  provider_message: "Test message",
};

export const CHANNEL_HELP: Record<string, string> = {
  phone_bridge:
    "Your own phone rings first. When you answer, the customer is dialled and you talk on your phone.",
  softphone: "You talk through this browser using your microphone and speakers.",
};

/** Agent leg = the agent's phone (bridge) or browser (softphone). */
export const AGENT_LEG_LABEL: Record<string, string> = {
  created: "Preparing",
  queued: "Calling your phone",
  initiating: "Calling your phone",
  ringing: "Your phone is ringing",
  answered: "You answered",
  in_progress: "You're connected",
  completed: "You hung up",
  busy: "Your phone was busy",
  no_answer: "You didn't answer",
  failed: "Couldn't reach your phone",
  cancelled: "Cancelled",
  rejected: "Your phone rejected the call",
  unknown: "Unknown",
};

export const DISPOSITION_LABEL: Record<string, string> = {
  connected: "Connected / conversation completed",
  no_answer: "No answer",
  busy: "Busy",
  failed: "Failed",
  callback_requested: "Callback requested",
  not_interested: "Not interested",
  qualified: "Qualified",
  unqualified: "Unqualified",
  wrong_number: "Wrong number",
  other: "Other",
};

export const ELIGIBILITY_LABEL: Record<string, { label: string; tone: BadgeTone }> = {
  eligible: { label: "Consent recorded", tone: "success" },
  restricted: { label: "Do not contact", tone: "danger" },
  unknown: { label: "Consent unknown", tone: "warning" },
  needs_review: { label: "Needs review", tone: "warning" },
};

export function eligibility(value: string): { label: string; tone: BadgeTone } {
  return ELIGIBILITY_LABEL[value] ?? { label: value.replace(/_/g, " "), tone: "neutral" };
}

export const ACTIVITY_LABEL: Record<string, string> = {
  "call.placed": "Call placed",
  "call.ended": "Call ended",
  "call.note_added": "Call note added",
  "call.outcome_set": "Call outcome saved",
  "call.follow_up_set": "Callback scheduled",
  "call.linked": "Call linked",
  "call.unlinked": "Call unlinked",
};

export function activityLabel(type: string): string {
  return ACTIVITY_LABEL[type] ?? type.replace(/[._]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** Seconds since the provider-confirmed answer, frozen at the final duration once ended. */
export function elapsedSeconds(
  call: { answered_at: string | null; ended_at: string | null; duration_seconds: number | null },
  now = Date.now(),
): number | null {
  if (!call.answered_at) return null;
  if (call.duration_seconds != null) return call.duration_seconds;
  const start = Date.parse(call.answered_at);
  const end = call.ended_at ? Date.parse(call.ended_at) : now;
  return Math.max(0, Math.floor((end - start) / 1000));
}
