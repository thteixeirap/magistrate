import type { HistoryEntry } from "./api-types";

/** The label of a run on the x axis: target version, else short commit, else the run id tail. */
export function runLabel(run: HistoryEntry): string {
  return run.target_version ?? run.git.commit?.slice(0, 7) ?? run.run_id.slice(-6);
}

export interface Point {
  label: string;
  runId: string;
  /** `null` is a gap in the line, never zero. */
  value: number | null;
  low?: number | null;
  high?: number | null;
}

export interface Series {
  name: string;
  points: Point[];
}

/** One series per metric: mean and interval of each run, a gap where the mean is missing. */
export function metricSeries(
  runs: HistoryEntry[],
  critical: ReadonlySet<string> = new Set(),
): { name: string; critical: boolean; series: Series }[] {
  const names = [...new Set(runs.flatMap((run) => Object.keys(run.metrics)))].sort();
  return names.map((name) => ({
    name,
    critical: critical.has(name),
    series: {
      name,
      points: runs.map((run) => {
        const metric = run.metrics[name];
        const mean = metric?.mean ?? null;
        return {
          label: runLabel(run),
          runId: run.run_id,
          value: mean,
          low: mean === null ? null : (metric?.ci?.low ?? null),
          high: mean === null ? null : (metric?.ci?.high ?? null),
        };
      }),
    },
  }));
}

export function costSeries(runs: HistoryEntry[]): Series {
  return {
    name: "custo (USD)",
    points: runs.map((run) => ({
      label: runLabel(run),
      runId: run.run_id,
      value: run.totals.cost_usd,
    })),
  };
}

export function latencySeries(runs: HistoryEntry[]): Series[] {
  const make = (name: string, pick: (l: { p50: number; p95: number }) => number): Series => ({
    name,
    points: runs.map((run) => ({
      label: runLabel(run),
      runId: run.run_id,
      value: run.latency_ms ? pick(run.latency_ms) : null,
    })),
  });
  return [make("mediana (ms)", (l) => l.p50), make("p95 (ms)", (l) => l.p95)];
}

export interface Scale {
  min: number;
  max: number;
}

/** The y range that holds every value and interval bound, padded so a flat line is visible. */
export function scaleOf(series: Series[]): Scale {
  const values = series
    .flatMap((s) => s.points.flatMap((p) => [p.value, p.low, p.high]))
    .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
  if (values.length === 0) return { min: 0, max: 1 };
  const min = Math.min(...values);
  const max = Math.max(...values);
  if (min === max) return { min: min - 0.5, max: max + 0.5 };
  const pad = (max - min) * 0.05;
  return { min: min - pad, max: max + pad };
}

/** Runs of consecutive non-null points: each run is one connected line segment. */
export function segments(points: Point[]): number[][] {
  const out: number[][] = [];
  let current: number[] = [];
  points.forEach((point, index) => {
    if (point.value === null) {
      if (current.length > 0) out.push(current);
      current = [];
    } else {
      current.push(index);
    }
  });
  if (current.length > 0) out.push(current);
  return out;
}

/** Indexes of the x-axis labels to draw: at most `max`, evenly spaced, always the last one. */
export function labelIndexes(count: number, max = 10): number[] {
  if (count <= max) return Array.from({ length: count }, (_, i) => i);
  const step = Math.ceil((count - 1) / (max - 1));
  const picked: number[] = [];
  for (let i = 0; i < count - 1; i += step) picked.push(i);
  if (count - 1 - (picked[picked.length - 1] ?? 0) < step / 2) picked.pop();
  picked.push(count - 1);
  return picked;
}
