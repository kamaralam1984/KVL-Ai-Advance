const dateTime = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : dateTime.format(d);
}

const EVENT_LABELS: Record<string, string> = {
  registration: "Account registration",
  email_verification: "Email confirmation",
  verification_resend: "Confirmation link resent",
  login: "Sign-in",
  logout: "Sign-out",
  password_reset_request: "Password reset requested",
  password_reset_complete: "Password reset completed",
  password_change: "Password changed",
  session_revoked: "Session signed out",
  sessions_revoked_all: "Sessions signed out",
  role_assigned: "Role assigned",
  role_removed: "Role removed",
  email_delivery: "Email delivery",
};

export function eventLabel(type: string): string {
  return EVENT_LABELS[type] ?? type;
}

export const EVENT_TYPES = Object.keys(EVENT_LABELS);
