import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BillingHome, money } from "@/features/billing/billing";
import { api } from "@/lib/api/client";

import { makeMe, renderWithProviders } from "./helpers";

const me = (perms: string[]) =>
  makeMe({ active_tenant: { ...makeMe().active_tenant!, permissions: perms } });

const PLAN = {
  plan_id: "p1",
  code: "starter",
  name: "Starter",
  description: null,
  public: true,
  version_id: "v1",
  version: 1,
  currency: "INR",
  interval: "month",
  base_price_minor: 299900,
  price_label: "₹2,999.00",
  trial_days: 14,
  entitlements: { seats: { type: "quota", limit: 3 } },
  meters: {},
};

const OVERVIEW = {
  subscription: {
    id: "s1",
    status: "grace_period",
    restricted: false,
    reason: null,
    period_start: "2026-12-01T00:00:00Z",
    period_end: "2027-01-01T00:00:00Z",
    trial_end: null,
    grace_until: "2026-12-10T00:00:00Z",
    cancel_at_period_end: false,
    provider: "manual",
    version: 3,
  },
  plan: PLAN,
  pending_change: null,
  entitlements: [
    { key: "seats", label: "Team seats", type: "quota", source: "plan", limit: 3, used: 3 },
    { key: "auto_dialer", label: "Auto dialer", type: "feature", source: "plan", enabled: false },
  ],
  usage: [],
  usage_as_of: "2026-12-02T10:00:00Z",
  projected_overage_minor: 0,
  next_invoice_estimate_minor: 299900,
  addons: [],
  open_invoices: [],
  recovery: "Pay the open invoice by bank transfer/UPI quoting the invoice number.",
  profile: { legal_name: null, billing_email: null, address: {}, tax_id: null, provider: "manual" },
  providers: {
    manual: { available: true, detail: "bank" },
    stripe: { available: false, detail: "Not configured" },
  },
  policy: {
    tax_percent: 0,
    tax_label: "GST",
    invoice_due_days: 7,
    grace_days: 7,
    cancellation: "Cancelling stops renewal.",
  },
};

afterEach(() => vi.restoreAllMocks());

describe("Billing", () => {
  it("formats integer minor units as money", () => {
    expect(money(299900)).toBe("₹2,999.00");
    expect(money(5, "USD")).toBe("$0.05");
  });

  it("is hidden from members without billing access", () => {
    renderWithProviders(<BillingHome />, "online", { me: me(["tenant.read"]) });
    expect(screen.getByText("No access to billing")).toBeInTheDocument();
  });

  it("shows the real state, recovery steps and needs the key before cancelling", async () => {
    const fake = { overview: vi.fn().mockResolvedValue(OVERVIEW), cancel: vi.fn() };
    vi.spyOn(api, "billing").mockReturnValue(fake as unknown as ReturnType<typeof api.billing>);
    const user = userEvent.setup();
    renderWithProviders(<BillingHome />, "online", {
      me: me(["billing.view", "billing.manage"]),
    });
    expect(await screen.findByText(/Pay the open invoice/)).toBeInTheDocument();
    expect(screen.getByText("3 / 3")).toBeInTheDocument();
    expect(screen.getByText("not in plan")).toBeInTheDocument();
    const cancel = screen.getByRole("button", { name: "Cancel at period end" });
    expect(cancel).toBeDisabled(); // needs the key first
    await user.click(screen.getByRole("switch", { name: "Arm cancellation" }));
    expect(cancel).toBeEnabled();
    await user.click(cancel);
    expect(fake.cancel).toHaveBeenCalledWith(null);
  });
});
