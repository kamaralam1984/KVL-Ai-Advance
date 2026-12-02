import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRouter } from "next/navigation";
import { StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";

import { LoginForm } from "@/features/auth/login-form";
import { RegisterForm } from "@/features/auth/register-form";
import { ResetPasswordForm } from "@/features/auth/reset-password-form";
import { passwordChecks } from "@/features/auth/schemas";
import { VerifyEmail } from "@/features/auth/verify-email";
import { api, ApiError } from "@/lib/api/client";
import { isPublicPath, safeNextPath } from "@/lib/auth/routes";

import { makeMe } from "./helpers";

// The mocked module returns one shared object (see tests/setup.ts); not a hook call in React.
const router = vi.mocked(useRouter)();
const GOOD = "violet lantern orbit meadow";

function setHash(hash: string) {
  window.history.replaceState(null, "", `/page${hash}`);
}

describe("route helpers", () => {
  it("only allows same-site relative redirect targets", () => {
    expect(safeNextPath("/account/security?tab=1")).toBe("/account/security?tab=1");
    for (const bad of [null, "", "https://evil.example", "//evil.example", "/\\evil", "/login"]) {
      expect(safeNextPath(bad)).toBe("/control-center");
    }
  });
  it("identifies public pages", () => {
    expect(isPublicPath("/login")).toBe(true);
    expect(isPublicPath("/reset-password")).toBe(true);
    expect(isPublicPath("/control-center")).toBe(false);
    expect(isPublicPath("/loginx")).toBe(false);
  });
});

describe("password guidance", () => {
  it("tracks length and personal information", () => {
    const [length, personal] = passwordChecks("short", { email: "asha@example.com" });
    expect(length?.ok).toBe(false);
    expect(passwordChecks(GOOD)[0]?.ok).toBe(true);
    expect(personal?.ok).toBe(true);
    expect(passwordChecks("asha-very-long-pass", { email: "asha@example.com" })[1]?.ok).toBe(false);
  });
});

describe("LoginForm", () => {
  it("validates on the client before calling the API", async () => {
    const login = vi.spyOn(api, "login");
    const user = userEvent.setup();
    render(<LoginForm next="/control-center" />);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });

  it("signs in and returns to the requested page", async () => {
    const login = vi.spyOn(api, "login").mockResolvedValue(makeMe());
    const user = userEvent.setup();
    render(<LoginForm next="/account/security" />);
    await user.type(screen.getByLabelText("Email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/account/security"));
    expect(login).toHaveBeenCalledWith({ email: "asha@example.com", password: GOOD });
  });

  it("shows a generic error and clears the password on failure", async () => {
    vi.spyOn(api, "login").mockRejectedValue(
      new ApiError("http", "Incorrect email or password.", 401, "invalid_credentials"),
    );
    const user = userEvent.setup();
    render(<LoginForm next="/control-center" />);
    await user.type(screen.getByLabelText("Email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("offers to resend the confirmation email for unverified accounts", async () => {
    vi.spyOn(api, "login").mockRejectedValue(
      new ApiError(
        "http",
        "Confirm your email address before signing in.",
        403,
        "email_not_verified",
      ),
    );
    const resend = vi
      .spyOn(api, "resendVerification")
      .mockResolvedValue({ status: "accepted", message: "ok" });
    const user = userEvent.setup();
    render(<LoginForm next="/control-center" />);
    await user.type(screen.getByLabelText("Email"), "new@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.click(await screen.findByRole("button", { name: "Resend confirmation email" }));
    expect(resend).toHaveBeenCalledWith("new@example.com");
    expect(await screen.findByText(/a new link is on its way/)).toBeInTheDocument();
  });

  it("explains rate limiting", async () => {
    vi.spyOn(api, "login").mockRejectedValue(
      new ApiError("http", "Too many attempts.", 429, "rate_limited", null, {
        retry_after_seconds: 600,
      }),
    );
    const user = userEvent.setup();
    render(<LoginForm next="/control-center" />);
    await user.type(screen.getByLabelText("Email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in about 10 minute(s).");
  });

  it("explains why the user was sent to sign in", () => {
    render(<LoginForm next="/control-center" reason="expired" />);
    expect(screen.getByRole("status")).toHaveTextContent("Your session has ended");
  });
});

describe("RegisterForm", () => {
  it("checks the confirmation and shows live password guidance", async () => {
    const register = vi.spyOn(api, "register");
    const user = userEvent.setup();
    render(<RegisterForm />);
    await user.type(screen.getByLabelText("Full name"), "Asha Rao");
    await user.type(screen.getByLabelText("Work email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    expect(screen.getByText(/At least 12 characters/)).toHaveTextContent("met");
    await user.type(screen.getByLabelText("Confirm password"), "something else");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Passwords do not match.")).toBeInTheDocument();
    expect(register).not.toHaveBeenCalled();
  });

  it("shows a privacy-safe confirmation after submitting", async () => {
    vi.spyOn(api, "register").mockResolvedValue({ status: "accepted", message: "ok" });
    const user = userEvent.setup();
    render(<RegisterForm />);
    await user.type(screen.getByLabelText("Full name"), "Asha Rao");
    await user.type(screen.getByLabelText("Work email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), GOOD);
    await user.type(screen.getByLabelText("Confirm password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
    expect(screen.getByText(/can be used for a new account/)).toBeInTheDocument();
  });

  it("lists server-side password problems", async () => {
    vi.spyOn(api, "register").mockRejectedValue(
      new ApiError("http", "Choose a stronger password.", 422, "weak_password", null, {
        problems: ["This password is too common or predictable."],
      }),
    );
    const user = userEvent.setup();
    render(<RegisterForm />);
    await user.type(screen.getByLabelText("Full name"), "Asha Rao");
    await user.type(screen.getByLabelText("Work email"), "asha@example.com");
    await user.type(screen.getByLabelText("Password"), "password1234");
    await user.type(screen.getByLabelText("Confirm password"), "password1234");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("too common or predictable");
  });
});

describe("email-link pages", () => {
  it("verifies the fragment token exactly once and removes it from the URL", async () => {
    setHash("#token=abcdefghijklmnopqrstuvwxyz012345");
    const verify = vi
      .spyOn(api, "verifyEmail")
      .mockResolvedValue({ status: "ok", message: "Your email address is confirmed." });
    render(
      <StrictMode>
        <VerifyEmail />
      </StrictMode>,
    );
    expect(await screen.findByRole("heading", { name: "Email confirmed" })).toBeInTheDocument();
    expect(verify).toHaveBeenCalledTimes(1);
    expect(verify).toHaveBeenCalledWith("abcdefghijklmnopqrstuvwxyz012345");
    expect(window.location.hash).toBe("");
  });

  it("offers a new link when verification fails", async () => {
    setHash("#token=abcdefghijklmnopqrstuvwxyz012345");
    vi.spyOn(api, "verifyEmail").mockRejectedValue(
      new ApiError("http", "expired", 400, "token_expired"),
    );
    render(<VerifyEmail />);
    expect(await screen.findByText(/confirmation link has expired/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send new confirmation link" })).toBeInTheDocument();
  });

  it("explains a missing reset token", async () => {
    setHash("");
    render(<ResetPasswordForm />);
    expect(
      await screen.findByRole("heading", { name: "Reset link not valid" }),
    ).toBeInTheDocument();
  });

  it("completes a password reset and returns to sign-in", async () => {
    setHash("#token=abcdefghijklmnopqrstuvwxyz012345");
    const complete = vi
      .spyOn(api, "completePasswordReset")
      .mockResolvedValue({ status: "ok", message: "done" });
    const user = userEvent.setup();
    render(<ResetPasswordForm />);
    await act(async () => {});
    expect(window.location.hash).toBe("");
    await user.type(await screen.findByLabelText("New password"), GOOD);
    await user.type(screen.getByLabelText("Confirm new password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Save new password" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?reason=reset"));
    expect(complete).toHaveBeenCalledWith("abcdefghijklmnopqrstuvwxyz012345", GOOD);
  });
});
