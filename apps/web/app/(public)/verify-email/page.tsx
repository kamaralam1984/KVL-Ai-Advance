import type { Metadata } from "next";

import { VerifyEmail } from "@/features/auth/verify-email";

export const metadata: Metadata = { title: "Confirm email", referrer: "no-referrer" };

export default function VerifyEmailPage() {
  return <VerifyEmail />;
}
