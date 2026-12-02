"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { QueryState } from "@/components/query-state";
import { TraceLink } from "@/components/trace-link";
import { api } from "@/lib/api";
import { caseHref, num, shortId, signed } from "@/lib/format";

export function CompareScreen({ base, head }: { base: string | null; head: string | null }) {
  const compare = useQuery({
    queryKey: ["compare", base, head],
    queryFn: () => api.compare(base as string, head as string),
    enabled: Boolean(base && head),
  });
  const data = compare.data;

  if (!base || !head) {
    return (
      <section>
        <h1>Comparação</h1>
        <p className="muted">Escolha duas runs na página de uma suíte.</p>
      </section>
    );
  }

  return (
    <section>
      <h1>Comparação</h1>
      <p className="muted">
        base <Link href={`/runs/${base}`} className="mono">{shortId(base)}</Link> contra head{" "}
        <Link href={`/runs/${head}`} className="mono">{shortId(head)}</Link>
        {data ? <> · suíte <Link href={`/suites/${encodeURIComponent(data.suite)}`}>{data.suite}</Link></> : null}
      </p>
      <QueryState isPending={compare.isPending && compare.fetchStatus !== "idle"} error={compare.error} />
      {data ? (
        <>
          {data.dataset_changed ? (
            <div className="banner">O dataset mudou entre as runs; só os casos em comum foram pareados.</div>
          ) : null}
          {data.critical_regressions.length > 0 ? (
            <div role="alert" className="banner error">
              Regressão crítica: {data.critical_regressions.join(", ")}
            </div>
          ) : null}
          <h2>Métricas</h2>
          <table>
            <thead>
              <tr>
                <th>Métrica</th>
                <th>Veredito</th>
                <th>Base</th>
                <th>Head</th>
                <th>Delta</th>
                <th>Intervalo</th>
                <th>MDE</th>
                <th>Crítica</th>
              </tr>
            </thead>
            <tbody>
              {data.metrics.map((m) => {
                const criticalRegression = m.critical && m.verdict === "regressed";
                return (
                  <tr key={m.name} className={criticalRegression ? "critical-regression" : undefined}>
                    <td>{m.name}</td>
                    <td>
                      {m.verdict ? (
                        <span className={`badge ${m.verdict}`}>{m.verdict}</span>
                      ) : (
                        <span className="muted">{m.problem ?? "sem comparação"}</span>
                      )}
                    </td>
                    <td>{num(m.base_mean)}</td>
                    <td>{num(m.head_mean)}</td>
                    <td>{signed(m.delta)}</td>
                    <td className="mono">
                      {m.ci ? `[${signed(m.ci.low)}, ${signed(m.ci.high)}]` : "—"}
                    </td>
                    <td>{num(m.mde)}</td>
                    <td>
                      {criticalRegression ? (
                        <span className="badge regressed">regressão crítica</span>
                      ) : m.critical ? (
                        <span className="badge critical">crítica</span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <h2>
            Casos que mais regrediram{" "}
            <span className="muted">
              ({data.top_regressions.cases.length} de {data.top_regressions.total})
            </span>
          </h2>
          {data.top_regressions.cases.length === 0 ? (
            <p className="muted">Nenhum caso regrediu.</p>
          ) : null}
          {data.top_regressions.cases.map((c) => (
            <div key={c.case_id} className="card">
              <strong className="mono">{c.case_id}</strong>{" "}
              <Link href={caseHref(base, c.case_id)}>base</Link>{" · "}
              <Link href={caseHref(head, c.case_id)}>head</Link>
              <ul>
                {c.deltas.map((d) => (
                  <li key={d.metric}>
                    {d.metric}: {num(d.base)} → {num(d.head)} ({signed(d.delta)})
                  </li>
                ))}
              </ul>
              <p>
                <TraceLink trace={c.base_trace_ref} label="base" />{" "}
                <TraceLink trace={c.head_trace_ref} label="head" />
              </p>
              {c.diff.length > 0 ? (
                <pre className="diff" aria-label={`diff de ${c.case_id}`}>
                  {c.diff.map((line, i) => (
                    <div
                      key={i}
                      className={line.startsWith("+") && !line.startsWith("+++") ? "add" : line.startsWith("-") && !line.startsWith("---") ? "del" : undefined}
                    >
                      {line}
                    </div>
                  ))}
                  {c.diff_lines_cut > 0 ? <div className="muted">… {c.diff_lines_cut} linhas omitidas</div> : null}
                </pre>
              ) : null}
            </div>
          ))}
        </>
      ) : null}
    </section>
  );
}
