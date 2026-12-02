import { z } from "zod";

import { ApiError } from "@/lib/api/client";
import { passwordProblemsSchema } from "@/lib/api/contracts";

/** Mirrors the server policy for instant feedback; the API remains the authority. */
export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;

export const emailSchema = z
  .string()
  .trim()
  .min(1, "Enter your email address.")
  .max(320, "Email address is too long.")
  .pipe(z.email("Enter a valid email address."));

export const passwordSchema = z
  .string()
  .min(PASSWORD_MIN_LENGTH, `Use at least ${PASSWORD_MIN_LENGTH} characters.`)
  .max(PASSWORD_MAX_LENGTH, `Use at most ${PASSWORD_MAX_LENGTH} characters.`);

export const loginSchema = z.object({
  email: emailSchema,
  password: z.string().min(1, "Enter your password."),
});

export const registerSchema = z
  .object({
    fullName: z.string().trim().min(1, "Enter your full name.").max(120, "Name is too long."),
    email: emailSchema,
    password: passwordSchema,
    confirmPassword: z.string(),
  })
  .refine((v) => v.password === v.confirmPassword, {
    path: ["confirmPassword"],
    message: "Passwords do not match.",
  });

export const newPasswordSchema = z
  .object({ password: passwordSchema, confirmPassword: z.string() })
  .refine((v) => v.password === v.confirmPassword, {
    path: ["confirmPassword"],
    message: "Passwords do not match.",
  });

export type FieldErrors = Partial<Record<string, string>>;

export function fieldErrors(error: z.ZodError): FieldErrors {
  const out: FieldErrors = {};
  for (const issue of error.issues) {
    const key = String(issue.path[0] ?? "form");
    out[key] ??= issue.message;
  }
  return out;
}

export interface PasswordCheck {
  label: string;
  ok: boolean;
}

/** Live guidance list (length + personal info). Commonness is checked server-side. */
export function passwordChecks(
  password: string,
  context: { email?: string; fullName?: string } = {},
): PasswordCheck[] {
  const lowered = password.toLowerCase();
  const parts = [
    context.email?.split("@")[0] ?? "",
    ...(context.fullName ?? "").toLowerCase().split(/\W+/),
  ].filter((p) => p.length >= 4);
  return [
    {
      label: `At least ${PASSWORD_MIN_LENGTH} characters`,
      ok: password.length >= PASSWORD_MIN_LENGTH,
    },
    {
      label: "Doesn’t contain your name or email",
      ok: password.length > 0 && !parts.some((p) => lowered.includes(p.toLowerCase())),
    },
  ];
}

/** User-facing message for an API failure. Never leaks internals. */
export function describeError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.kind === "network" || err.kind === "timeout") {
      return "We couldn’t reach KVL AI CALL. Check your connection and try again.";
    }
    if (err.code === "rate_limited") {
      const seconds = (err.details as { retry_after_seconds?: number } | undefined)
        ?.retry_after_seconds;
      const wait = seconds ? ` Try again in about ${Math.ceil(seconds / 60)} minute(s).` : "";
      return `Too many attempts.${wait}`;
    }
    if (err.code === "validation_error") return describeValidation(err.details);
    if (err.kind === "http" && err.status && err.status < 500) return err.message;
  }
  return "Something went wrong on our side. Please try again.";
}

/** Turns the API's field-level validation details into one readable sentence. */
function describeValidation(details: unknown): string {
  const items = Array.isArray(details) ? details : [];
  const parts = items
    .map((d: { loc?: unknown[]; msg?: unknown }) => {
      const loc = (d.loc ?? []).filter((x) => x !== "body" && typeof x === "string");
      const field = String(loc.at(-1) ?? "").replaceAll("_", " ");
      const msg = typeof d.msg === "string" ? d.msg.replace(/^Value error, /, "") : "";
      return field ? `${field}: ${msg.charAt(0).toLowerCase()}${msg.slice(1)}` : msg;
    })
    .filter(Boolean)
    .slice(0, 3);
  return parts.length ? `Please check — ${parts.join("; ")}.` : "Some fields are not valid.";
}

export function passwordProblems(err: unknown): string[] {
  if (!(err instanceof ApiError) || err.code !== "weak_password") return [];
  const parsed = passwordProblemsSchema.safeParse(err.details);
  return parsed.success ? parsed.data.problems : [];
}

/** Reads `#token=` from the URL fragment, then removes it from the address bar/history. */
export function consumeFragmentToken(): string | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const token = params.get("token");
  if (token) {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  return token && /^[A-Za-z0-9_-]{16,256}$/.test(token) ? token : null;
}
