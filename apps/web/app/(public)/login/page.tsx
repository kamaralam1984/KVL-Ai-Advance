import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { LoginForm } from "@/features/auth/login-form";
import { devAutoLoginUrl, safeNextPath } from "@/lib/auth/routes";
import { getServerSession } from "@/lib/auth/server";

export const metadata: Metadata = { title: "Sign in" };

const REASONS = ["expired", "signed_out", "reset", "verified"] as const;
type Reason = (typeof REASONS)[number];

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const next = safeNextPath(typeof params.next === "string" ? params.next : null);
  const session = await getServerSession();
  if (session.status === "authenticated") redirect(next);
  // Dev auto-login (KVL_DEV_AUTO_LOGIN): skip the form, except right after an explicit sign-out.
  const devLogin = params.reason === "signed_out" ? null : devAutoLoginUrl(next);
  if (devLogin) redirect(devLogin);
  const reason = REASONS.find((r) => r === params.reason) as Reason | undefined;
  return <LoginForm next={next} reason={reason} />;
}
