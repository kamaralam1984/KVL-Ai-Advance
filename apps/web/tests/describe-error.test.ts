import { describe, expect, it } from "vitest";

import { describeError } from "@/features/auth/schemas";
import { ApiError } from "@/lib/api/client";

describe("describeError", () => {
  it("names the field instead of a generic validation message", () => {
    const err = new ApiError("http", "Request validation failed", 422, "validation_error", null, [
      { loc: ["body", "name"], msg: "String should have at least 1 character", type: "x" },
    ]);
    expect(describeError(err)).toBe(
      "Please check — name: string should have at least 1 character.",
    );
  });

  it("falls back when no details are given", () => {
    const err = new ApiError("http", "Request validation failed", 422, "validation_error", null);
    expect(describeError(err)).toBe("Some fields are not valid.");
  });
});
