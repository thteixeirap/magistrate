// The snapshots under tests/api/contract/ are written by the API's own tests. Assigning them to
// the hand-written types makes `tsc` (and so `make dashboard-check`) fail when a response
// changes shape; the assertions below cover what types cannot.
import { describe, expect, it } from "vitest";
import compare from "../../../tests/api/contract/compare.json";
import history from "../../../tests/api/contract/history.json";
import run from "../../../tests/api/contract/run.json";
import suites from "../../../tests/api/contract/suites.json";
import type {
  CompareResponse,
  HistoryResponse,
  RunResponse,
  SuitesResponse,
} from "@/lib/api-types";

const checked = {
  suites: suites satisfies SuitesResponse,
  history: history satisfies HistoryResponse,
  compare: compare satisfies CompareResponse,
  run: run satisfies RunResponse,
};

describe("API contract", () => {
  it("has a snapshot of every response the dashboard reads", () => {
    expect(Object.keys(checked).sort()).toEqual(["compare", "history", "run", "suites"]);
  });

  it("gives every history entry the latency of its cases", () => {
    for (const entry of history.runs) expect(entry.latency_ms).toHaveProperty("p95");
  });

  it("keeps trace refs with and without url in the snapshots", () => {
    const urls = compare.top_regressions.cases.flatMap((c) => [
      c.base_trace_ref?.url,
      c.head_trace_ref?.url,
    ]);
    expect(urls).toContain(null);
    expect(urls.some((u) => typeof u === "string")).toBe(true);
  });
});
