import { ApiError } from "@/lib/api";

/** Loading, error and empty states shared by every screen (design D8). */
export function QueryState({
  isPending,
  error,
}: {
  isPending: boolean;
  error: unknown;
}) {
  if (error) {
    const message = error instanceof ApiError ? error.message : String(error);
    return (
      <div role="alert" className="banner error">
        {message}
      </div>
    );
  }
  return isPending ? <p className="muted">Carregando…</p> : null;
}
