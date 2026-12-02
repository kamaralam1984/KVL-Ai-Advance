import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SessionUnavailable } from "@/features/auth/session-unavailable";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("SessionUnavailable", () => {
  it("reloads the same page by itself once the API answers again", async () => {
    vi.useFakeTimers();
    const reload = vi.fn();
    vi.stubGlobal("location", { ...window.location, reload });
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    render(<SessionUnavailable />);
    expect(screen.getByRole("alert")).toHaveTextContent("Can’t verify your session");

    await act(async () => vi.advanceTimersByTimeAsync(5_000));
    expect(reload).not.toHaveBeenCalled(); // still down
    await act(async () => vi.advanceTimersByTimeAsync(5_000));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/health", { cache: "no-store" });
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
