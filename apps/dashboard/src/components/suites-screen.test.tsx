import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import suitesFixture from "../../../../tests/api/contract/suites.json";
import { server } from "../../tests/server";
import { API, get, renderWithClient } from "../../tests/render";
import { SuitesScreen } from "./suites-screen";

describe("SuitesScreen", () => {
  it("lists the suites with the run count and links to each", async () => {
    server.use(
      get("/suites", {
        suites: [
          { name: "chronicle", run_count: 4, last_run_at: "2026-11-02T10:00:00Z" },
          { name: "demo", run_count: 2, last_run_at: "2026-11-01T10:00:00Z" },
        ],
      }),
    );

    renderWithClient(<SuitesScreen />);

    const row = (await screen.findByRole("link", { name: "chronicle" })).closest("tr") as HTMLElement;
    expect(within(row).getByText("4")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "demo" })).toHaveAttribute("href", "/suites/demo");
  });

  it("renders the recorded contract response", async () => {
    server.use(get("/suites", suitesFixture));
    renderWithClient(<SuitesScreen />);
    expect(await screen.findByRole("link", { name: "demo" })).toBeInTheDocument();
  });

  it("says there are no runs when the API answers an empty list", async () => {
    server.use(get("/suites", { suites: [] }));
    renderWithClient(<SuitesScreen />);
    expect(await screen.findByText("Nenhuma run ainda.")).toBeInTheDocument();
  });

  it("says the API is down and where it was looked for", async () => {
    server.use(http.get(`${API}/suites`, () => HttpResponse.error()));
    renderWithClient(<SuitesScreen />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("API fora do ar");
    expect(alert).toHaveTextContent(API);
    expect(screen.queryByText("Nenhuma run ainda.")).not.toBeInTheDocument();
  });
});
