import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import historyFixture from "../../../../tests/api/contract/history.json";
import runFixture from "../../../../tests/api/contract/run.json";
import type { HistoryEntry } from "@/lib/api-types";
import { server } from "../../tests/server";
import { get, renderWithClient } from "../../tests/render";
import { SuiteScreen } from "./suite-screen";

const template = historyFixture.runs[0] as HistoryEntry;

function entry(i: number, version: string | null, mean: number | null): HistoryEntry {
  return {
    ...template,
    run_id: `RUN${i}`,
    created_at: `2026-11-0${i}T12:00:00Z`,
    target_version: version,
    git: { commit: "abc1234def", branch: "main", pr: null },
    metrics: { m: { mean, ci: mean === null ? null : { low: mean - 0.1, high: mean + 0.1, level: 0.95 }, n: 3 } },
  };
}

/** The native tooltip text of each point (testing-library does not match nested SVG titles). */
function tooltips(chart: HTMLElement): string[] {
  return [...chart.querySelectorAll("circle > title")].map((t) => t.textContent ?? "");
}

function serve(runs: HistoryEntry[]) {
  server.use(
    get("/suites/demo/history", { suite: "demo", runs }),
    get(`/runs/${runs.at(-1)?.run_id}`, runFixture),
  );
}

describe("SuiteScreen", () => {
  it("draws a point per version in chronological order, labelled by version", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", 0.6), entry(3, "1.2", 0.7)]);

    renderWithClient(<SuiteScreen name="demo" />);

    const chart = await screen.findByRole("img", { name: /^m/ });
    const labels = within(chart)
      .getAllByText(/^1\.\d$/)
      .map((n) => n.textContent);
    expect(labels).toEqual(["1.0", "1.1", "1.2"]);
    expect(tooltips(chart)).toHaveLength(3);
  });

  it("marks the critical metrics from the newest run", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", 0.6)]);
    renderWithClient(<SuiteScreen name="demo" />);
    expect(await screen.findByRole("img", { name: "m (crítica)" })).toBeInTheDocument();
  });

  it("labels a run without version by its short commit", async () => {
    serve([entry(1, null, 0.5), entry(2, null, 0.6)]);
    renderWithClient(<SuiteScreen name="demo" />);
    const chart = await screen.findByRole("img", { name: /^m/ });
    expect(within(chart).getAllByText("abc1234")).toHaveLength(2);
  });

  it("leaves a gap, not a zero, where a metric has no mean", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", null), entry(3, "1.2", 0.7)]);
    renderWithClient(<SuiteScreen name="demo" />);
    const chart = await screen.findByRole("img", { name: /^m/ });
    expect(tooltips(chart)).toHaveLength(2);
    expect(chart.querySelectorAll("polyline")).toHaveLength(0);
    expect(tooltips(chart).some((t) => t.startsWith("1.1:"))).toBe(false);
  });

  it("shows cost and latency series and the table of runs", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", 0.6), entry(3, "1.2", 0.7)]);
    renderWithClient(<SuiteScreen name="demo" />);
    expect(await screen.findByRole("img", { name: "Custo por run (USD)" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Latência por caso (ms)" })).toBeInTheDocument();
    const row = screen.getByRole("link", { name: "1.1" }).closest("tr") as HTMLElement;
    expect(within(row).getByText("main")).toBeInTheDocument();
    expect(within(row).getByText("abc1234")).toBeInTheDocument();
    expect(within(row).getByText("live")).toBeInTheDocument();
    expect(within(row).getByText("20 ms / 29 ms")).toBeInTheDocument();
  });

  it("compares the two most recent runs by default", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", 0.6), entry(3, "1.2", 0.7)]);
    renderWithClient(<SuiteScreen name="demo" />);
    const link = await screen.findByRole("link", { name: "Comparar" });
    expect(link).toHaveAttribute("href", "/compare?base=RUN2&head=RUN3");
  });

  it("lets the user pick any two runs and blocks the same run twice", async () => {
    serve([entry(1, "1.0", 0.5), entry(2, "1.1", 0.6), entry(3, "1.2", 0.7)]);
    renderWithClient(<SuiteScreen name="demo" />);
    await screen.findByRole("link", { name: "Comparar" });

    await userEvent.click(screen.getByRole("radio", { name: "base 1.0" }));
    expect(screen.getByRole("link", { name: "Comparar" })).toHaveAttribute(
      "href",
      "/compare?base=RUN1&head=RUN3",
    );

    await userEvent.click(screen.getByRole("radio", { name: "head 1.0" }));
    expect(screen.getByRole("button", { name: "Comparar" })).toBeDisabled();
  });

  it("shows the API error for an unknown suite", async () => {
    server.use(get("/suites/nope/history", { detail: "suite nope has no runs" }, 404));
    renderWithClient(<SuiteScreen name="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("suite nope has no runs");
  });
});
