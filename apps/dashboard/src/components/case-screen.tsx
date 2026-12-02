"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { QueryState } from "@/components/query-state";
import { TraceLink } from "@/components/trace-link";
import { caseCost, caseStatus } from "@/components/run-screen";
import { api } from "@/lib/api";
import { ms, num, usd } from "@/lib/format";

function outputText(output: unknown): string {
  return typeof output === "string" ? output : JSON.stringify(output, null, 2);
}

export function CaseScreen({ runId, caseId }: { runId: string; caseId: string }) {
  const run = useQuery({ queryKey: ["run", runId], queryFn: () => api.getRun(runId) });
  const reps = run.data?.cases.filter((c) => c.case_id === caseId) ?? [];

  return (
    <section>
      <h1>
        Caso <span className="mono">{caseId}</span>
      </h1>
      <p className="muted">
        Run <Link href={`/runs/${runId}`} className="mono">{runId}</Link>
      </p>
      <QueryState isPending={run.isPending} error={run.error} />
      {run.data && reps.length === 0 ? (
        <p role="alert" className="banner error">O caso {caseId} não existe nessa run.</p>
      ) : null}
      {reps.map((c) => {
        const cost = caseCost(c);
        const status = caseStatus(c);
        return (
          <article key={c.repetition} className="card" aria-label={`repetição ${c.repetition}`}>
            <h2>Repetição {c.repetition}</h2>
            <p>
              <span className={`badge ${status}`}>{status === "ok" ? "ok" : "erro"}</span>{" "}
              latência {ms(c.latency_ms)} · custo {cost === null ? "—" : usd(cost)} ·{" "}
              {c.cached ? "veio do cache" : "não veio do cache"}
            </p>
            {c.infra_error ? (
              <p role="alert" className="banner error">
                Erro de infraestrutura{c.infra_error.kind ? ` (${c.infra_error.kind})` : ""}: {c.infra_error.detail}
              </p>
            ) : null}
            {c.outcome?.error ? (
              <p role="alert" className="banner error">
                Erro do target: {c.outcome.error.type}: {c.outcome.error.message}
              </p>
            ) : null}
            <p>
              trace_ref: <TraceLink trace={c.outcome?.trace_ref} />
              {c.baseline_trace_ref ? (
                <>
                  {" "}
                  · baseline_trace_ref: <TraceLink trace={c.baseline_trace_ref} />
                </>
              ) : null}
            </p>
            <h2>Output</h2>
            <pre>{c.outcome ? outputText(c.outcome.output) : "—"}</pre>
            <h2>Scores</h2>
            <table>
              <tbody>
                {Object.entries(c.scores).map(([metric, score]) => (
                  <tr key={metric}>
                    <td>{metric}</td>
                    <td>{num(score)}</td>
                    <td className="muted">{c.score_errors[metric] ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
        );
      })}
    </section>
  );
}
