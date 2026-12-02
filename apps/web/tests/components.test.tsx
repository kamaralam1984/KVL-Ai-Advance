import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  Skeleton,
  StatusIndicator,
  TableShell,
  Tabs,
  Toggle,
  ToastProvider,
  useToast,
} from "@/components/ui";
import ModuleLoading from "@/app/(app)/loading";

import { mockMatchMedia } from "./setup";

describe("Button", () => {
  it("exposes the disabled reason as an accessible description", () => {
    render(<Button disabledReason="Arrives in Phase 7">Call</Button>);
    const b = screen.getByRole("button", { name: "Call" });
    expect(b).toBeDisabled();
    expect(b).toHaveAccessibleDescription("Arrives in Phase 7");
  });
  it("shows a busy state while loading", () => {
    render(<Button loading>Save</Button>);
    expect(screen.getByRole("button", { name: /Save/ })).toHaveAttribute("aria-busy", "true");
  });
});

describe("Input", () => {
  it("links label, hint and error", () => {
    render(<Input label="Email" error="Enter a valid email address." />);
    const input = screen.getByLabelText("Email");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Enter a valid email address.");
  });
});

describe("Toggle", () => {
  it("is a switch that toggles", async () => {
    function T() {
      const [on, setOn] = useState(false);
      return <Toggle label="Enabled" checked={on} onCheckedChange={setOn} />;
    }
    render(<T />);
    const sw = screen.getByRole("switch", { name: "Enabled" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    await userEvent.click(sw);
    expect(sw).toHaveAttribute("aria-checked", "true");
  });
});

describe("Tabs", () => {
  it("supports arrow-key navigation", async () => {
    const user = userEvent.setup();
    function T() {
      const [v, setV] = useState("a");
      return (
        <Tabs
          label="Example"
          value={v}
          onValueChange={setV}
          items={[
            { id: "a", label: "Alpha", content: "A content" },
            { id: "b", label: "Beta", content: "B content" },
          ]}
        />
      );
    }
    render(<T />);
    await user.click(screen.getByRole("tab", { name: "Alpha" }));
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Beta" })).toHaveFocus();
    expect(screen.getByText("B content")).toBeVisible();
  });
});

describe("Dialog", () => {
  it("renders title and closes", async () => {
    function T() {
      const [open, setOpen] = useState(true);
      return (
        <Dialog open={open} onClose={() => setOpen(false)} title="Confirm launch">
          Body
        </Dialog>
      );
    }
    render(<T />);
    expect(screen.getByRole("dialog", { name: "Confirm launch" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close dialog" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Status and states", () => {
  it("status indicator always has a text label", () => {
    render(<StatusIndicator state="offline" />);
    expect(screen.getByText("Offline")).toBeInTheDocument();
  });

  it("LED pulses only when explicitly active and only via motion-safe", () => {
    const { rerender } = render(<StatusIndicator state="online" />);
    expect(screen.getByTestId("status-led").className).not.toContain("animate-led-pulse");
    rerender(<StatusIndicator state="online" pulse />);
    expect(screen.getByTestId("status-led").className).toContain("motion-safe:animate-led-pulse");
  });

  it("renders empty, error, badge, skeleton and loading primitives", () => {
    render(
      <>
        <EmptyState title="No leads" description="Add one" />
        <ErrorState requestId="req-abc" onRetry={() => undefined} />
        <Badge tone="planned">Planned</Badge>
        <Skeleton />
        <ModuleLoading />
      </>,
    );
    expect(screen.getByText("No leads")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("req-abc");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.getByText("Planned")).toBeInTheDocument();
    expect(screen.getAllByTestId("skeleton").length).toBeGreaterThan(1);
    expect(screen.getByLabelText("Loading page")).toHaveAttribute("aria-busy", "true");
  });

  it("table shell shows the empty slot below the headers, inside the table region", () => {
    render(
      <TableShell
        caption="Leads"
        columns={[
          { key: "a", header: "A" },
          { key: "b", header: "B" },
        ]}
        isEmpty
        empty={<span>Nothing</span>}
      />,
    );
    expect(screen.getByRole("columnheader", { name: "A" })).toBeInTheDocument();
    // Outside the <table> so it always fits the visible width on phones.
    expect(screen.getByText("Nothing").closest("table")).toBeNull();
    expect(screen.getByRole("region", { name: "Leads" })).toContainElement(
      screen.getByText("Nothing"),
    );
  });
});

describe("Toast", () => {
  it("announces notifications and respects reduced motion", async () => {
    mockMatchMedia(true);
    function Trigger() {
      const { notify } = useToast();
      return <button onClick={() => notify({ title: "Saved", tone: "success" })}>go</button>;
    }
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "go" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
    mockMatchMedia(false);
  });
});
