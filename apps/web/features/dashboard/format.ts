const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });
export function formatClock(d: Date): string {
  return clock.format(d);
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat("en-IN").format(n);
}

/** Bucket label in the WORKSPACE time zone (not the browser's). */
export function bucketLabel(iso: string, granularity: "hour" | "day", timeZone: string): string {
  const d = new Date(iso);
  const opts: Intl.DateTimeFormatOptions =
    granularity === "hour"
      ? { hour: "2-digit", hourCycle: "h23", timeZone }
      : { day: "numeric", month: "short", timeZone };
  try {
    return new Intl.DateTimeFormat("en-GB", opts).format(d);
  } catch {
    return new Intl.DateTimeFormat("en-GB", { ...opts, timeZone: "UTC" }).format(d);
  }
}

export function relativeTime(iso: string, now = Date.now()): string {
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export const RANGE_LABEL = { today: "Today", "7d": "Last 7 days", "30d": "Last 30 days" } as const;
