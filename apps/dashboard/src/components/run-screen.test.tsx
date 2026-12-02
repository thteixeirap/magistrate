import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import runFixture from "../../../../tests/api/contract/run.json";
import { server } from "../../tests/server";
import { get, renderWithClient } from "../../tests/render";
import { RunScreen } from "./run-screen";

const id = runFixture.run_id;

describe("RunScreen", () => {
  it("summarises the run and lists the cases with scores, latency, cost, cache and trace_ref", async () => {
    server.use(get(`/runs/${id}`, runFixture));
    renderWithClient(<RunScreen runId={id} />);

    const row = (await screen.findByRole("link", { name: "c" })).closest("tr") as HTMLElement;
    expect(within(row).getByText("ok")).toBeInTheDocument();
    expect(within(row).getByText("0.500")).toBeInTheDocument();
    expect(within(row).getByText("90 ms")).toBeInTheDocument();
    expect(within(row).getByText("$0.01")).toBeInTheDocument();
    expect(within(row).getByText("não")).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "chronicle c-0" })).toHaveAttribute(
      "href",
      "http://localhost:3000/tasks/c-0",
    );
    expect(within(row).getByRole("link", { name: "c" })).toHaveAttribute("href", `/runs/${id}/cases/c`);
    expect(screen.getByText(/1\.2\.3/)).toBeInTheDocument();
  });

  it("flags a case that failed", async () => {
    const [first, ...rest] = runFixture.cases;
    const broken = { ...first, outcome: null, infra_error: { detail: "boom", attempts: 1, kind: "timeout" } };
    server.use(get(`/runs/${id}`, { ...runFixture, cases: [broken, ...rest] }));
    renderWithClient(<RunScreen runId={id} />);
    const row = (await screen.findByRole("link", { name: "a" })).closest("tr") as HTMLElement;
    expect(within(row).getByText("erro")).toBeInTheDocument();
  });

  it("shows the API error", async () => {
    server.use(get(`/runs/${id}`, { detail: `run ${id} not found` }, 404));
    renderWithClient(<RunScreen runId={id} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("not found");
  });
});
