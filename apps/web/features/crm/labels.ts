import type { BadgeTone } from "@/components/ui";

export const STATUS_LABEL: Record<string, string> = {
  new: "New",
  contacted: "Contacted",
  interested: "Interested",
  follow_up: "Follow-up",
  qualified: "Qualified",
  appointment_pending: "Appointment pending",
  converted: "Converted",
  not_interested: "Not interested",
};
export const STATUS_TONE: Record<string, BadgeTone> = {
  new: "info",
  contacted: "neutral",
  interested: "success",
  follow_up: "warning",
  qualified: "success",
  appointment_pending: "warning",
  converted: "success",
  not_interested: "danger",
};
export const SOURCE_LABEL: Record<string, string> = {
  manual: "Manual",
  import: "Import",
  website: "Website",
  referral: "Referral",
  event: "Event",
  partner: "Partner",
  other: "Other",
};
export const ELIGIBILITY_LABEL = {
  eligible: "Eligible",
  restricted: "Do not contact",
  unknown: "Consent unknown",
} as const;
export const ELIGIBILITY_TONE: Record<string, BadgeTone> = {
  eligible: "success",
  restricted: "danger",
  unknown: "neutral",
};
export const TAG_CLASS: Record<string, string> = {
  slate: "border-slate-300 bg-slate-100 text-slate-700",
  blue: "border-blue-200 bg-blue-50 text-blue-800",
  teal: "border-teal-200 bg-teal-50 text-teal-800",
  green: "border-green-200 bg-green-50 text-green-800",
  amber: "border-amber-200 bg-amber-50 text-amber-900",
  red: "border-red-200 bg-red-50 text-red-800",
  violet: "border-violet-200 bg-violet-50 text-violet-800",
  pink: "border-pink-200 bg-pink-50 text-pink-800",
};
export const ACTIVITY_LABEL: Record<string, string> = {
  "lead.created": "Lead created",
  "lead.imported": "Imported",
  "lead.updated": "Details updated",
  "lead.status_changed": "Status changed",
  "lead.assigned": "Assignment changed",
  "lead.tags_changed": "Tags changed",
  "lead.note_added": "Note added",
  "lead.note_deleted": "Note deleted",
  "lead.archived": "Archived",
  "lead.restored": "Restored",
  "lead.dnc_set": "Marked do-not-contact",
  "lead.dnc_cleared": "Do-not-contact cleared",
  "lead.consent_updated": "Consent updated",
  // Phase 7: manual calls reference the call record (details.call_id); no call data is copied.
  "call.placed": "Call placed",
  "call.ended": "Call ended",
  "call.note_added": "Call note added",
  "call.outcome_set": "Call outcome saved",
  "call.follow_up_set": "Callback scheduled",
  "call.linked": "Call linked to this lead",
  "call.unlinked": "Call unlinked from this lead",
  "call.handoff_requested": "AI call handed off for follow-up",
};
