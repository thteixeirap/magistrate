"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { QueryState } from "@/components/query-state";
import { TraceLink } from "@/components/trace-link";
import { api } from "@/lib/api";
import { caseHref, ms, num, percent, usd, when } from "@/lib/format";
import type { RunCase } from "@/lib/api-types";

export function caseStatus(c: RunCase): "ok" | "error" {
  return c.infra_error || c.outcome?.error ? "error" : "ok";
}

export function caseCost(c: RunCase): number | null {
  return c.outcome?.usage?.cost_usd ?? null;
}

export function RunScreen({ runId }: { runId: string }) {
  const run = useQuery({ queryKey: ["run", runId], queryFn: () => api.getRun(runId) });
  const data = run.data;
  const metrics = Object.keys(data?.metrics ?? {}).sort();

  return (
    <section>
      <h1>
        Run <span className="mono">{runId}</span>
      </h1>
      <QueryState isPending={run.isPending} error={run.error} />
      {data ? (
        <>
          <p className="muted">
            <Link href={`/suites/${encodeURIComponent(data.suite)}`}>{data.suite}</Link> · {when(data.created_at)} ·{" "}
            {data.mode} · versão {data.target_version ?? "—"} · branch {data.git.branch ?? "—"} · commit{" "}
            <span className="mono">{data.git.commit?.slice(0, 7) ?? "—"}</span>
          </p>
          <p>
            Custo {usd(data.totals.cost_usd)} · duração {data.totals.duration_s.toFixed(1)} s · erros{" "}
            {percent(data.totals.error_rate)} · {data.cases.length} resultados
          </p>
          <h2>Casos</h2>
          <table>
            <thead>
              <tr>
                <th>Caso</th>
                <th>Rep.</th>
                <th>Status</th>
                {metrics.map((m) => (
                  <th key={m}>{m}</th>
                ))}
                <th>Latência</th>
                <th>Custo</th>
                <th>Cache</th>
                <th>trace_ref</th>
              </tr>
            </thead>
            <tbody>
              {data.cases.map((c) => {
                const cost = caseCost(c);
                const status = caseStatus(c);
                return (
                  <tr key={`${c.case_id}#${c.repetition}`}>
                    <td>
                      <Link href={caseHref(runId, c.case_id)} className="mono">
                        {c.case_id}
                      </Link>
                    </td>
                    <td>{c.repetition}</td>
                    <td>
                      <span className={`badge ${status}`}>{status === "ok" ? "ok" : "erro"}</span>
                    </td>
                    {metrics.map((m) => (
                      <td key={m}>{num(c.scores[m])}</td>
                    ))}
                    <td>{ms(c.latency_ms)}</td>
                    <td>{cost === null ? "—" : usd(cost)}</td>
                    <td>{c.cached ? "sim" : "não"}</td>
                    <td>
                      <TraceLink trace={c.outcome?.trace_ref} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </>
      ) : null}
    </section>
  );
}
