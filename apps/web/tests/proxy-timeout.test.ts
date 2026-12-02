import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

// The proxy must outlast every client-side timeout, or slow provider tests and uploads
// fail with "API unreachable" even though the API finishes the work.
describe("API proxy timeout", () => {
  it("is longer than the longest client timeout", () => {
    const root = join(__dirname, "..");
    const client = readFileSync(join(root, "lib/api/client.ts"), "utf8");
    const route = readFileSync(join(root, "app/api/v1/[...path]/route.ts"), "utf8");
    const clientMax = Math.max(
      ...[...client.matchAll(/timeoutMs:\s*([\d_]+)/g)].map((m) =>
        Number(m[1]!.replaceAll("_", "")),
      ),
    );
    const proxy = Number(/UPSTREAM_TIMEOUT_MS = ([\d_]+)/.exec(route)![1]!.replaceAll("_", ""));
    expect(proxy).toBeGreaterThan(clientMax);
  });
});
