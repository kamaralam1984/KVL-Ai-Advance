import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceSwitcher } from "@/components/shell/workspace-switcher";
import { AcceptInvitation } from "@/features/tenants/accept-invitation";
import { CreateWorkspaceWizard } from "@/features/tenants/create-workspace-wizard";
import { assignableRoles, canManageMember } from "@/features/tenants/rank";
import { WorkspaceList } from "@/features/tenants/workspace-list";
import { WorkspaceSettings } from "@/features/tenants/workspace-settings";
import { api, ApiError } from "@/lib/api/client";
import { safeNextPath } from "@/lib/auth/routes";
import * as nav from "@/lib/utilities/hard-navigate";

import { makeMe, renderWithProviders } from "./helpers";

const A = {
  id: "t-a",
  name: "Acme Calls",
  slug: "acme-calls",
  status: "active",
  role: "owner",
  role_name: "Owner",
  active: true,
};
const B = {
  id: "t-b",
  name: "Beta Sales",
  slug: "beta-sales",
  status: "active",
  role: "agent",
  role_name: "Agent",
  active: false,
};
const DETAIL = {
  id: "t-b",
  name: "Beta Sales",
  slug: "beta-sales",
  status: "active",
  created_at: "2026-11-30T00:00:00Z",
  role: "agent",
  role_name: "Agent",
  permissions: ["tenant.read"],
  settings: null,
};

describe("rank helpers (UI hints mirror API rules)", () => {
  it("limits assignable roles below the actor, except for owners", () => {
    expect(assignableRoles("admin").map((r) => r.value)).toEqual(["manager", "agent", "viewer"]);
    expect(assignableRoles("owner", true).map((r) => r.value)).toEqual([
      "owner",
      "admin",
      "manager",
      "agent",
      "viewer",
    ]);
    expect(assignableRoles("viewer")).toEqual([]);
  });
  it("never lets users manage themselves or peers", () => {
    expect(canManageMember("owner", "owner", false)).toBe(true);
    expect(canManageMember("owner", "agent", true)).toBe(false);
    expect(canManageMember("admin", "admin", false)).toBe(false);
    expect(canManageMember("admin", "manager", false)).toBe(true);
  });
  it("allows the invitation page as a post-login return target", () => {
    expect(safeNextPath("/invitations/accept")).toBe("/invitations/accept");
    expect(safeNextPath("/register")).toBe("/control-center");
  });
});

describe("WorkspaceSwitcher", () => {
  it("lists only API-provided workspaces and switches server-side, then reloads", async () => {
    vi.spyOn(api, "tenants").mockResolvedValue({ tenants: [A, B] });
    const switchTenant = vi.spyOn(api, "switchTenant").mockResolvedValue(DETAIL);
    const go = vi.spyOn(nav, "hardNavigate").mockImplementation(() => {});
    const user = userEvent.setup();
    renderWithProviders(<WorkspaceSwitcher />);
    await user.click(screen.getByRole("button", { name: /Workspace: Acme Calls/ }));
    const list = await screen.findByRole("list", { name: "Workspaces" });
    const items = within(list).getAllByRole("button");
    expect(items).toHaveLength(2);
    expect(items[0]).toBeDisabled(); // current workspace
    await user.click(within(list).getByRole("button", { name: /Beta Sales/ }));
    await waitFor(() => expect(go).toHaveBeenCalledWith("/control-center"));
    expect(switchTenant).toHaveBeenCalledWith("t-b");
  });

  it("shows a clear state when switching is refused", async () => {
    vi.spyOn(api, "tenants").mockResolvedValue({ tenants: [A, B] });
    vi.spyOn(api, "switchTenant").mockRejectedValue(
      new ApiError("http", "Workspace not found.", 404, "tenant_not_found"),
    );
    const go = vi.spyOn(nav, "hardNavigate").mockImplementation(() => {});
    const user = userEvent.setup();
    renderWithProviders(<WorkspaceSwitcher />);
    await user.click(screen.getByRole("button", { name: /Workspace: Acme Calls/ }));
    await user.click(await screen.findByRole("button", { name: /Beta Sales/ }));
    expect(await screen.findByText("Couldn’t switch workspace")).toBeInTheDocument();
    expect(go).not.toHaveBeenCalled();
  });
});

describe("WorkspaceList", () => {
  it("explains the no-workspace state", async () => {
    vi.spyOn(api, "tenants").mockResolvedValue({ tenants: [] });
    renderWithProviders(<WorkspaceList />, "online", { me: makeMe({ active_tenant: null }) });
    expect(await screen.findByText("You’re not in a workspace yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Create workspace/ })).toHaveAttribute(
      "href",
      "/workspaces/new",
    );
  });
});

describe("CreateWorkspaceWizard", () => {
  it("validates, suggests an address, reviews and creates", async () => {
    vi.spyOn(api, "slugCheck").mockResolvedValue({ slug: "kamar-coaching", available: true });
    const create = vi.spyOn(api, "createTenant").mockResolvedValue({ ...DETAIL, role: "owner" });
    const go = vi.spyOn(nav, "hardNavigate").mockImplementation(() => {});
    const user = userEvent.setup();
    renderWithProviders(<CreateWorkspaceWizard />, "online", {
      me: makeMe({ active_tenant: null }),
    });

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByText("Enter a name between 2 and 80 characters.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Business or workspace name"), "Kamar Coaching");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("kamar-coaching is available")).toBeInTheDocument();
    expect(screen.getByLabelText("Workspace address")).toHaveValue("kamar-coaching");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(screen.getByText("Owner")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    await waitFor(() => expect(go).toHaveBeenCalledWith("/control-center"));
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Kamar Coaching", slug: "kamar-coaching" }),
    );
  });

  it("blocks unavailable addresses", async () => {
    vi.spyOn(api, "slugCheck").mockResolvedValue({
      slug: "taken",
      available: false,
      reason: "This address is already taken.",
    });
    const user = userEvent.setup();
    renderWithProviders(<CreateWorkspaceWizard />);
    await user.type(screen.getByLabelText("Business or workspace name"), "Taken");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.clear(screen.getByLabelText("Workspace address"));
    await user.type(screen.getByLabelText("Workspace address"), "taken");
    expect(await screen.findByText("This address is already taken.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeDisabled();
  });
});

describe("WorkspaceSettings", () => {
  it("shows only the sections the role allows", () => {
    renderWithProviders(<WorkspaceSettings />, "online", {
      me: makeMe({
        active_tenant: {
          ...makeMe().active_tenant!,
          role: "viewer",
          role_name: "Viewer",
          permissions: ["tenant.read", "dashboard.read"],
        },
      }),
    });
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["Leave & archive"]);
  });
});

describe("AcceptInvitation", () => {
  it("asks signed-out visitors to sign in and keeps the token for the return trip", async () => {
    window.history.replaceState(
      null,
      "",
      "/invitations/accept#token=abcdefghijklmnopqrstuvwxyz012345",
    );
    vi.spyOn(api, "previewInvitation").mockResolvedValue({
      workspace_name: "Acme Calls",
      role_name: "Agent",
      invited_by: "Asha Rao",
      email_hint: "n***@example.com",
      expires_at: "2026-12-07T00:00:00Z",
    });
    vi.spyOn(api, "me").mockRejectedValue(
      new ApiError("http", "Sign in", 401, "not_authenticated"),
    );
    renderWithProviders(<AcceptInvitation />);
    expect(await screen.findByRole("heading", { name: "Join Acme Calls" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in to accept" })).toHaveAttribute(
      "href",
      "/login?next=%2Finvitations%2Faccept",
    );
    expect(window.location.hash).toBe("");
    expect(window.sessionStorage.getItem("kvl.pendingInvitation")).toBe(
      "abcdefghijklmnopqrstuvwxyz012345",
    );
  });

  it("accepts for a signed-in user and opens the workspace", async () => {
    window.sessionStorage.setItem("kvl.pendingInvitation", "abcdefghijklmnopqrstuvwxyz012345");
    window.history.replaceState(null, "", "/invitations/accept");
    vi.spyOn(api, "previewInvitation").mockResolvedValue({
      workspace_name: "Acme Calls",
      role_name: "Agent",
      invited_by: null,
      email_hint: "a***@example.com",
      expires_at: "2026-12-07T00:00:00Z",
    });
    vi.spyOn(api, "me").mockResolvedValue(makeMe());
    const accept = vi.spyOn(api, "acceptInvitation").mockResolvedValue(DETAIL);
    const go = vi.spyOn(nav, "hardNavigate").mockImplementation(() => {});
    const user = userEvent.setup();
    renderWithProviders(<AcceptInvitation />);
    await user.click(await screen.findByRole("button", { name: "Accept and open workspace" }));
    await waitFor(() => expect(go).toHaveBeenCalledWith("/control-center"));
    expect(accept).toHaveBeenCalledWith("abcdefghijklmnopqrstuvwxyz012345");
    expect(window.sessionStorage.getItem("kvl.pendingInvitation")).toBeNull();
  });
});
