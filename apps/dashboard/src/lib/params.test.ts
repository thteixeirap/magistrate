import { describe, expect, it } from "vitest";
import { decodeParam } from "./params";

describe("decodeParam", () => {
  it("decodes an encoded segment", () => {
    expect(decodeParam("50%25off")).toBe("50%off");
    expect(decodeParam("a%20b")).toBe("a b");
  });

  it("returns a malformed segment unchanged instead of throwing", () => {
    expect(decodeParam("50%off")).toBe("50%off");
  });
});
