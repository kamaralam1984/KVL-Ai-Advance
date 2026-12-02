"use client";

import Link from "next/link";

import { api } from "@/lib/api/client";

import { AuthCard } from "./auth-ui";
import { EmailRequestForm } from "./email-request-form";

export function ForgotPasswordForm() {
  return (
    <AuthCard
      title="Reset your password"
      description="Enter your account email. If it’s registered, we’ll send a link to choose a new password. The link expires in 30 minutes."
      footer={
        <Link href="/login" className="font-medium text-primary hover:underline">
          Back to sign in
        </Link>
      }
    >
      <EmailRequestForm
        submitLabel="Send reset link"
        onRequest={(e) => api.requestPasswordReset(e)}
      />
    </AuthCard>
  );
}
