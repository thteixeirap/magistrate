import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import compareFixture from "../../../../tests/api/contract/compare.json";
import type { CompareResponse, RegressedCase } from "@/lib/api-types";
import { server } from "../../tests/server";
import { get, renderWithClient } from "../../tests/render";
import { CompareScreen } from "./compare-screen";

const base = compareFixture.base_run_id;
const head = compareFixture.head_run_id;
const fixture = compareFixture as unknown as CompareResponse;
const path = "/compare";

describe("CompareScreen", () => {
  it("shows the verdict, means, delta, interval and MDE of each metric", async () => {
    server.use(get(path, fixture));
    renderWithClient(<CompareScreen base={base} head={head} />);

    const row = (await screen.findByText("m")).closest("tr") as HTMLElement;
    expect(within(row).getByText("inconclusive")).toBeInTheDocument();
    expect(within(row).getByText("0.500")).toBeInTheDocument();
    expect(within(row).getByText("0.333")).toBeInTheDocument();
    expect(within(row).getByText("-0.167")).toBeInTheDocument();
    expect(within(row).getByText("[-1.000, +0.333]")).toBeInTheDocument();
    expect(within(row).getByText("2.365")).toBeInTheDocument();
    expect(within(row).getByText("crítica")).toBeInTheDocument();
  });

  it("highlights a critical regression", async () => {
    const regressed: CompareResponse = {
      ...fixture,
      critical_regressions: ["m"],
      metrics: fixture.metrics.map((m) => ({ ...m, verdict: "regressed" })),
    };
    server.use(get(path, regressed));
    renderWithClient(<CompareScreen base={base} head={head} />);

    const row = (await screen.findByText("regressão crítica", { selector: "span" })).closest("tr");
    expect(row).toHaveClass("critical-regression");
    expect(screen.getByRole("alert")).toHaveTextContent("Regressão crítica: m");
  });

  it("lists the cases that regressed most with deltas, diff and links to both runs", async () => {
    server.use(get(path, fixture));
    renderWithClient(<CompareScreen base={base} head={head} />);

    const card = (await screen.findByText("a", { selector: "strong" })).closest(".card") as HTMLElement;
    expect(within(card).getByText(/m: 1.000 → 0.000 \(-1.000\)/)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "base" })).toHaveAttribute("href", `/runs/${base}/cases/a`);
    expect(within(card).getByRole("link", { name: "head" })).toHaveAttribute("href", `/runs/${head}/cases/a`);
    expect(within(card).getByLabelText("diff de a")).toHaveTextContent('+"five"');
    expect(within(card).getByRole("link", { name: /head: chronicle a-0/ })).toHaveAttribute(
      "href",
      "http://localhost:3000/tasks/a-0",
    );
    expect(within(card).getByText("base: chronicle a-0").tagName).toBe("SPAN");
  });

  it("encodes the case id in the link", async () => {
    const odd: CompareResponse = {
      ...fixture,
      top_regressions: {
        total: 1,
        cases: [{ ...(fixture.top_regressions.cases[0] as RegressedCase), case_id: "a/b c" }],
      },
    };
    server.use(get(path, odd));
    renderWithClient(<CompareScreen base={base} head={head} />);
    expect(await screen.findByRole("link", { name: "head" })).toHaveAttribute(
      "href",
      `/runs/${head}/cases/a%2Fb%20c`,
    );
  });

  it("shows the message of the API when a run does not exist", async () => {
    server.use(get(path, { detail: `run ${head} not found` }, 404));
    renderWithClient(<CompareScreen base={base} head={head} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(`run ${head} not found`);
  });

  it("asks for two runs when the address has none", () => {
    renderWithClient(<CompareScreen base={null} head={null} />);
    expect(screen.getByText(/Escolha duas runs/)).toBeInTheDocument();
  });
});
