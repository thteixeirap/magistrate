import { describe, expect, it } from "vitest";
import type { HistoryEntry } from "./api-types";
import { labelIndexes, latencySeries, metricSeries, runLabel, scaleOf, segments } from "./series";

function run(partial: Partial<HistoryEntry> & { run_id: string }): HistoryEntry {
  return {
    created_at: "2026-11-01T12:00:00Z",
    git: { commit: null, branch: null, pr: null },
    mode: "live",
    dataset_hash: "sha256:a",
    target_version: null,
    derived_from: null,
    totals: { cost_usd: 1, duration_s: 1, error_rate: 0, case_count: 1 },
    latency_ms: null,
    metrics: {},
    ...partial,
  };
}

describe("runLabel", () => {
  it("prefers the target version", () => {
    expect(runLabel(run({ run_id: "R1", target_version: "1.0", git: { commit: "abc1234def", branch: null, pr: null } }))).toBe("1.0");
  });

  it("falls back to the 7-character commit", () => {
    expect(runLabel(run({ run_id: "R1", git: { commit: "abc1234def", branch: null, pr: null } }))).toBe("abc1234");
  });

  it("falls back to the tail of the run id", () => {
    expect(runLabel(run({ run_id: "01ABCDEFGHJKMNPQRSTVWXYZ12" }))).toBe("WXYZ12");
  });
});

describe("metricSeries", () => {
  const runs = [
    run({ run_id: "A", metrics: { m: { mean: 0.5, ci: { low: 0.4, high: 0.6, level: 0.95 }, n: 3 } } }),
    run({ run_id: "B", metrics: { m: { mean: null, ci: null, n: 0 } } }),
    run({ run_id: "C", metrics: {} }),
  ];

  it("leaves a gap where the mean is missing, never a zero", () => {
    const [m] = metricSeries(runs);
    expect(m?.series.points.map((p) => p.value)).toEqual([0.5, null, null]);
  });

  it("carries the interval of each point", () => {
    const [m] = metricSeries(runs);
    expect(m?.series.points[0]).toMatchObject({ low: 0.4, high: 0.6 });
  });
});

describe("segments", () => {
  it("splits the line at a gap", () => {
    const points = [1, null, 2, 3, null].map((value, i) => ({ label: String(i), runId: String(i), value }));
    expect(segments(points)).toEqual([[0], [2, 3]]);
  });
});

describe("scaleOf", () => {
  it("covers the interval bounds", () => {
    const series = metricSeries([
      run({ run_id: "A", metrics: { m: { mean: 0.5, ci: { low: 0.1, high: 0.9, level: 0.95 }, n: 1 } } }),
    ]);
    const scale = scaleOf(series.map((s) => s.series));
    expect(scale.min).toBeLessThan(0.1);
    expect(scale.max).toBeGreaterThan(0.9);
  });

  it("pads a flat series and defaults an empty one", () => {
    expect(scaleOf([{ name: "x", points: [{ label: "a", runId: "a", value: 2 }] }])).toEqual({ min: 1.5, max: 2.5 });
    expect(scaleOf([])).toEqual({ min: 0, max: 1 });
  });
});

describe("latencySeries", () => {
  it("has a gap for a run without latency", () => {
    const [p50] = latencySeries([run({ run_id: "A", latency_ms: { p50: 10, p95: 20 } }), run({ run_id: "B" })]);
    expect(p50?.points.map((p) => p.value)).toEqual([10, null]);
  });
});

describe("labelIndexes", () => {
  it("keeps every label when there are few runs", () => {
    expect(labelIndexes(4)).toEqual([0, 1, 2, 3]);
  });

  it("thins many runs to at most ten evenly spaced labels, keeping the last", () => {
    const picked = labelIndexes(150);
    expect(picked.length).toBeLessThanOrEqual(10);
    expect(picked[0]).toBe(0);
    expect(picked[picked.length - 1]).toBe(149);
  });
});
