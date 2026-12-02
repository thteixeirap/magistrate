import { API_BASE } from "./config";
import type {
  CompareResponse,
  HistoryResponse,
  RunResponse,
  SuitesResponse,
} from "./api-types";

/** A failed API call. `status` 0 means the API was not reachable at all. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get unreachable(): boolean {
    return this.status === 0;
  }
}

type Query = Record<string, string | number | undefined | null>;

function url(path: string, query?: Query): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const qs = search.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

function detailOf(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined;
    const where = first?.loc?.slice(1).join(".");
    return first?.msg ? `${where ? `${where}: ` : ""}${first.msg}` : "invalid request";
  }
  return "request rejected";
}

/** Every call is a GET: the dashboard never changes data (design D8). */
async function get<T>(path: string, query?: Query): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url(path, query), { method: "GET" });
  } catch (error) {
    throw new ApiError(0, `API fora do ar em ${API_BASE} (${String(error)})`);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, detailOf(body));
  return body as T;
}

export const api = {
  listSuites: () => get<SuitesResponse>("/suites"),
  history: (suite: string, limit = 200) =>
    get<HistoryResponse>(`/suites/${encodeURIComponent(suite)}/history`, { limit }),
  compare: (base: string, head: string) => get<CompareResponse>("/compare", { base, head }),
  getRun: (id: string) => get<RunResponse>(`/runs/${encodeURIComponent(id)}`),
};
