export const BUSINESS_TYPE_OPTIONS = [
  { value: "agency", label: "Agency" },
  { value: "call_center", label: "Call center" },
  { value: "coaching", label: "Coaching" },
  { value: "education", label: "Education" },
  { value: "healthcare", label: "Healthcare" },
  { value: "real_estate", label: "Real estate" },
  { value: "retail", label: "Retail" },
  { value: "saas", label: "Software / SaaS" },
  { value: "services", label: "Professional services" },
  { value: "other", label: "Other" },
] as const;

export const LOCALE_OPTIONS = [
  { value: "en-IN", label: "English (India)" },
  { value: "en", label: "English" },
  { value: "en-US", label: "English (US)" },
  { value: "en-GB", label: "English (UK)" },
  { value: "hi-IN", label: "हिन्दी (India)" },
] as const;

const COMMON_ZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Europe/London",
  "Europe/Berlin",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Australia/Sydney",
  "UTC",
];

/** Common zones plus every IANA zone the browser knows; always includes `current`. */
export function timezoneOptions(current: string): { value: string; label: string }[] {
  let all: string[] = [];
  try {
    all = Intl.supportedValuesOf("timeZone");
  } catch {
    all = [];
  }
  const ordered = [...new Set([current, ...COMMON_ZONES, ...all])].filter(Boolean);
  return ordered.map((z) => ({ value: z, label: z.replaceAll("_", " ") }));
}
