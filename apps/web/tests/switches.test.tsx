import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import {
  EmergencyStop,
  RockerSwitch,
  SelectorSwitch,
  ToggleLever,
} from "@/components/device/switches";

function Harness() {
  const [on, setOn] = useState(false);
  const [mode, setMode] = useState("off");
  const [stop, setStop] = useState(false);
  return (
    <>
      <ToggleLever label="Power" checked={on} onCheckedChange={setOn} />
      <RockerSwitch
        label="Rocker"
        checked={on}
        onCheckedChange={setOn}
        disabledReason="Locked by the supervisor."
      />
      <SelectorSwitch
        label="Mode"
        value={mode}
        onChange={setMode}
        options={[
          { value: "off", label: "Off" },
          { value: "manual", label: "Manual" },
          { value: "auto", label: "Auto" },
        ]}
      />
      <EmergencyStop label="Emergency stop" engaged={stop} onPress={() => setStop(true)} />
    </>
  );
}

describe("Gold machine switches", () => {
  it("are real, keyboard-accessible controls", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const power = screen.getByRole("switch", { name: "Power" });
    expect(power).toHaveAttribute("aria-checked", "false");
    await user.click(power);
    expect(power).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("switch", { name: "Rocker" })).toBeDisabled();
    const group = screen.getByRole("radiogroup", { name: "Mode" });
    expect(group).toBeInTheDocument();
    screen.getByRole("radio", { name: "Off" }).focus();
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(screen.getByRole("radio", { name: "Auto" })).toHaveAttribute("aria-checked", "true");
    const stop = screen.getByRole("button", { name: "Emergency stop" });
    await user.click(stop);
    expect(stop).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Stopped")).toBeInTheDocument();
  });
});
