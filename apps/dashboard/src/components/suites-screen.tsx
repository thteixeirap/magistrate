"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { QueryState } from "@/components/query-state";
import { api } from "@/lib/api";
import { when } from "@/lib/format";

export function SuitesScreen() {
  const suites = useQuery({ queryKey: ["suites"], queryFn: api.listSuites });
  const rows = suites.data?.suites ?? [];

  return (
    <section>
      <h1>Suítes</h1>
      <QueryState isPending={suites.isPending} error={suites.error} />
      {suites.data && rows.length === 0 ? <p className="muted">Nenhuma run ainda.</p> : null}
      {rows.length > 0 ? (
        <table>
          <thead>
            <tr>
              <th>Suíte</th>
              <th>Runs</th>
              <th>Última run</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.name}>
                <td>
                  <Link href={`/suites/${encodeURIComponent(s.name)}`}>{s.name}</Link>
                </td>
                <td>{s.run_count}</td>
                <td>{when(s.last_run_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
