import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { IndicatorLamp, LcdMeter, SevenSegment, TowerLight } from "@/components/device/peripherals";

describe("Panel peripherals", () => {
  it("show real values and say 'no data' instead of inventing numbers", () => {
    render(
      <>
        <SevenSegment label="Calls" value={128} />
        <SevenSegment label="Rate" value={null} unit="%" />
        <IndicatorLamp color="red" on={false} label="Alarm" />
        <TowerLight label="Health" green red={false} amber={false} />
        <LcdMeter label="AI calls" value={null} />
      </>,
    );
    expect(screen.getByRole("img", { name: "Calls: 128" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Rate: no data" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Alarm: off" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Health: running" })).toBeInTheDocument();
    expect(screen.getByText("--")).toBeInTheDocument();
  });
});
