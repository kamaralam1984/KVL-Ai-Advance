import { describe, expect, it } from "vitest";

import nextConfig from "../next.config";

// Pages that open the microphone (softphones, Voice Lab, Testing Lab sessions, own-voice
// recording) must be served with microphone=(self); everything else keeps it off.
describe("Permissions-Policy", () => {
  it("allows the microphone only where it is really used", async () => {
    const rules = await nextConfig.headers!();
    const policy = (source: string) =>
      rules
        .filter((r) => r.source === source)
        .flatMap((r) => r.headers)
        .find((h) => h.key === "Permissions-Policy")?.value;
    expect(policy("/:path*")).toContain("microphone=()");
    for (const page of [
      "/dialer",
      "/call-center",
      "/voice/lab",
      "/testing-lab/sessions/:path*",
      "/voice-studio/my-voice/:path*",
    ]) {
      expect(policy(page), page).toContain("microphone=(self)");
    }
  });
});
