import type { TraceRef } from "@/lib/api-types";

/** A `trace_ref` with a url opens the run at its source system; without one it is plain text. */
export function TraceLink({ trace, label }: { trace: TraceRef | null | undefined; label?: string }) {
  if (!trace) return <span className="muted">—</span>;
  const text = `${label ? `${label}: ` : ""}${trace.system} ${trace.id}`;
  return trace.url ? (
    <a href={trace.url} target="_blank" rel="noreferrer" className="mono">
      {text}
    </a>
  ) : (
    <span className="mono">{text}</span>
  );
}
