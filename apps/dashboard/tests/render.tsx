import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactElement } from "react";

export const API = "http://127.0.0.1:8000";

/** A QueryClient without retries, so a failing request fails the test at once. */
export function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 0, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

/** A GET handler of the simulated API. */
export function get(path: string, body: unknown, status = 200) {
  return http.get(`${API}${path}`, () => HttpResponse.json(body as never, { status }));
}
