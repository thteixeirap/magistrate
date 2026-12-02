import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("API_BASE", () => {
  it("defaults to the local API", async () => {
    vi.stubEnv("NEXT_PUBLIC_MAGISTRATE_API", "");
    delete process.env.NEXT_PUBLIC_MAGISTRATE_API;
    vi.resetModules();
    expect((await import("./config")).API_BASE).toBe("http://127.0.0.1:8000");
  });

  it("takes the environment variable without a trailing slash", async () => {
    vi.stubEnv("NEXT_PUBLIC_MAGISTRATE_API", "http://api.test:9000/");
    vi.resetModules();
    expect((await import("./config")).API_BASE).toBe("http://api.test:9000");
  });
});
