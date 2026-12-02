"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { LineChart } from "@/components/line-chart";
import { QueryState } from "@/components/query-state";
import { api } from "@/lib/api";
import { ms, percent, shortId, usd, when } from "@/lib/format";
import { costSeries, latencySeries, metricSeries, runLabel } from "@/lib/series";

export function SuiteScreen({ name }: { name: string }) {
  const history = useQuery({ queryKey: ["history", name], queryFn: () => api.history(name) });
  const runs = history.data?.runs ?? [];
  const latest = runs.at(-1)?.run_id;
  // The history does not say which metrics are critical; the newest run does.
  const latestRun = useQuery({
    queryKey: ["run", latest],
    queryFn: () => api.getRun(latest as string),
    enabled: latest !== undefined,
  });
  const critical = new Set(
    Object.entries(latestRun.data?.metrics ?? {})
      .filter(([, m]) => m.critical)
      .map(([metric]) => metric),
  );

  const [picked, setPicked] = useState<{ base?: string; head?: string }>({});
  const head = picked.head ?? runs.at(-1)?.run_id;
  const base = picked.base ?? runs.at(-2)?.run_id;
  const canCompare = base !== undefined && head !== undefined && base !== head;
  const compareHref = `/compare?base=${base}&head=${head}`;

  return (
    <section>
      <h1>{name}</h1>
      <QueryState isPending={history.isPending} error={history.error} />
      {runs.length > 0 ? (
        <>
          <h2>Qualidade</h2>
          <div className="charts">
            {metricSeries(runs, critical).map((m) => (
              <LineChart
                key={m.name}
                title={m.critical ? `${m.name} (crítica)` : m.name}
                series={[m.series]}
              />
            ))}
          </div>
          <h2>Custo e latência</h2>
          <div className="charts">
            <LineChart title="Custo por run (USD)" series={[costSeries(runs)]} format={(v) => `$${v.toFixed(3)}`} />
            <LineChart title="Latência por caso (ms)" series={latencySeries(runs)} />
          </div>
          <h2>Runs</h2>
          <p>
            {canCompare ? (
              <Link className="button" href={compareHref}>
                Comparar
              </Link>
            ) : (
              <button type="button" disabled>
                Comparar
              </button>
            )}
          </p>
          <table>
            <thead>
              <tr>
                <th>Base</th>
                <th>Head</th>
                <th>Data</th>
                <th>Versão</th>
                <th>Branch</th>
                <th>Commit</th>
                <th>Modo</th>
                <th>Casos</th>
                <th>Erros</th>
                <th>Custo</th>
                <th>Latência (p50 / p95)</th>
              </tr>
            </thead>
            <tbody>
              {[...runs].reverse().map((run) => (
                <tr key={run.run_id}>
                  <td>
                    <input
                      type="radio"
                      name="base"
                      aria-label={`base ${runLabel(run)}`}
                      checked={base === run.run_id}
                      onChange={() => setPicked({ ...picked, base: run.run_id })}
                    />
                  </td>
                  <td>
                    <input
                      type="radio"
                      name="head"
                      aria-label={`head ${runLabel(run)}`}
                      checked={head === run.run_id}
                      onChange={() => setPicked({ ...picked, head: run.run_id })}
                    />
                  </td>
                  <td>{when(run.created_at)}</td>
                  <td>
                    <Link href={`/runs/${run.run_id}`}>{run.target_version ?? shortId(run.run_id)}</Link>
                  </td>
                  <td>{run.git.branch ?? "—"}</td>
                  <td className="mono">{run.git.commit?.slice(0, 7) ?? "—"}</td>
                  <td>{run.mode}</td>
                  <td>{run.totals.case_count}</td>
                  <td>{percent(run.totals.error_rate)}</td>
                  <td>{usd(run.totals.cost_usd)}</td>
                  <td>
                    {run.latency_ms ? `${ms(run.latency_ms.p50)} / ${ms(run.latency_ms.p95)}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : null}
    </section>
  );
}
