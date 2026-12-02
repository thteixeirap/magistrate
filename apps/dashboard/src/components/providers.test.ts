import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api";
import { shouldRetry } from "./providers";

describe("shouldRetry", () => {
  it("never retries a 4xx answer from the API", () => {
    expect(shouldRetry(0, new ApiError(404, "run not found"))).toBe(false);
    expect(shouldRetry(0, new ApiError(422, "suites differ"))).toBe(false);
  });

  it("retries an unreachable API or a 5xx twice", () => {
    expect(shouldRetry(0, new ApiError(0, "down"))).toBe(true);
    expect(shouldRetry(1, new ApiError(503, "down"))).toBe(true);
    expect(shouldRetry(2, new ApiError(503, "down"))).toBe(false);
  });
});
