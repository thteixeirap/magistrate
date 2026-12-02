// Hand-written types of the API responses the dashboard reads. The snapshots under
// tests/api/contract/ (written by the API tests) are assigned to them in tests/contract.test.ts,
// so `tsc` fails when a response changes shape.

export interface TraceRef {
  system: string;
  id: string;
  url?: string | null;
}

export interface Interval {
  low: number;
  high: number;
  level: number;
}

export interface SuiteSummary {
  name: string;
  run_count: number;
  last_run_at: string;
}

export interface SuitesResponse {
  suites: SuiteSummary[];
}

export interface HistoryMetric {
  mean: number | null;
  ci: Interval | null;
  n: number;
}

export interface HistoryEntry {
  run_id: string;
  created_at: string;
  git: { commit: string | null; branch: string | null; pr: number | null };
  mode: string;
  dataset_hash: string;
  target_version: string | null;
  derived_from: string | null;
  totals: { cost_usd: number; duration_s: number; error_rate: number; case_count: number };
  latency_ms: { p50: number; p95: number } | null;
  metrics: Record<string, HistoryMetric>;
}

export interface HistoryResponse {
  suite: string;
  runs: HistoryEntry[];
}

export interface MetricComparison {
  name: string;
  type: string;
  direction: string;
  critical: boolean;
  problem: string | null;
  notes: string[];
  base_only: number;
  head_only: number;
  /** "improved", "regressed" or "inconclusive"; `null` when the metric could not be compared. */
  verdict: string | null;
  method?: string;
  n?: number;
  base_mean?: number | null;
  head_mean?: number | null;
  delta?: number | null;
  ci?: Interval | null;
  p_value?: number | null;
  mde?: number | null;
  required_n?: number | null;
  min_effect?: number;
}

export interface RegressionDelta {
  metric: string;
  critical: boolean;
  base: number | null;
  head: number | null;
  delta: number;
}

export interface RegressedCase {
  case_id: string;
  deltas: RegressionDelta[];
  base_trace_ref: TraceRef | null;
  head_trace_ref: TraceRef | null;
  diff: string[];
  diff_lines_cut: number;
}

export interface CompareResponse {
  suite: string;
  base_run_id: string;
  head_run_id: string;
  dataset_changed: boolean;
  hybrid: boolean;
  head_baseline_run_id: string | null;
  stats: { method: string; confidence: number; resamples: number; min_effect: number; seed: number };
  metrics: MetricComparison[];
  critical_regressions: string[];
  critical_uncompared: string[];
  top_regressions: { total: number; cases: RegressedCase[] };
}

export interface RunCase {
  case_id: string;
  repetition: number;
  outcome: {
    output?: unknown;
    usage?: { cost_usd?: number | null };
    trace_ref?: TraceRef | null;
    error?: { type: string; message: string } | null;
  } | null;
  scores: Record<string, number | null>;
  score_errors: Record<string, string>;
  latency_ms: number;
  infra_error: { detail: string; attempts: number; kind?: string | null } | null;
  baseline_trace_ref: TraceRef | null;
  cached: boolean;
}

export interface RunResponse {
  run_id: string;
  suite: string;
  created_at: string;
  mode: string;
  git: { commit: string | null; branch: string | null; pr: number | null };
  target_version: string | null;
  derived_from: string | null;
  baseline_run_id: string | null;
  dataset_hash: string;
  metrics: Record<string, { critical: boolean; direction: string; type: string }>;
  aggregates: Record<string, HistoryMetric>;
  totals: { cost_usd: number; duration_s: number; error_rate: number };
  cases: RunCase[];
}
