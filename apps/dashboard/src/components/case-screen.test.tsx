import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import runFixture from "../../../../tests/api/contract/run.json";
import { server } from "../../tests/server";
import { get, renderWithClient } from "../../tests/render";
import { CaseScreen } from "./case-screen";

const id = runFixture.run_id;
const serve = (run: unknown) => server.use(get(`/runs/${id}`, run));

describe("CaseScreen", () => {
  it("shows output, scores, latency, cost and the link to the Chronicle task", async () => {
    serve(runFixture);
    renderWithClient(<CaseScreen runId={id} caseId="a" />);

    const rep = await screen.findByLabelText("repetição 0");
    expect(within(rep).getByText("five")).toBeInTheDocument();
    expect(within(rep).getByText("0.000")).toBeInTheDocument();
    expect(within(rep).getByText(/latência 15 ms/)).toBeInTheDocument();
    expect(within(rep).getByText(/custo \$0\.01/)).toBeInTheDocument();
    expect(within(rep).getByText(/não veio do cache/)).toBeInTheDocument();
    expect(within(rep).getByRole("link", { name: "chronicle a-0" })).toHaveAttribute(
      "href",
      "http://localhost:3000/tasks/a-0",
    );
  });

  it("links exactly the url the Chronicle sent", async () => {
    const [first, ...rest] = runFixture.cases;
    const withTask = {
      ...first,
      outcome: {
        ...first?.outcome,
        trace_ref: { system: "chronicle", id: "task_1", url: "http://localhost:3000/tasks/task_1" },
      },
    };
    serve({ ...runFixture, cases: [withTask, ...rest] });
    renderWithClient(<CaseScreen runId={id} caseId="a" />);
    expect(await screen.findByRole("link", { name: "chronicle task_1" })).toHaveAttribute(
      "href",
      "http://localhost:3000/tasks/task_1",
    );
  });

  it("shows system and id without a link when the trace_ref has no url", async () => {
    const [first, ...rest] = runFixture.cases;
    const bare = {
      ...first,
      outcome: { ...first?.outcome, trace_ref: { system: "chronicle", id: "task_2", url: null } },
    };
    serve({ ...runFixture, cases: [bare, ...rest] });
    renderWithClient(<CaseScreen runId={id} caseId="a" />);
    expect(await screen.findByText("chronicle task_2")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "chronicle task_2" })).not.toBeInTheDocument();
  });

  it("shows the baseline_trace_ref of a hybrid run and every repetition", async () => {
    const [first, ...rest] = runFixture.cases;
    const baseline = { system: "chronicle", id: "task_0", url: "http://localhost:3000/tasks/task_0" };
    serve({
      ...runFixture,
      cases: [
        { ...first, baseline_trace_ref: baseline },
        { ...first, repetition: 1, cached: true },
        ...rest,
      ],
    });
    renderWithClient(<CaseScreen runId={id} caseId="a" />);
    expect(await screen.findByRole("link", { name: "chronicle task_0" })).toHaveAttribute(
      "href",
      baseline.url,
    );
    expect(screen.getByLabelText("repetição 1")).toHaveTextContent("veio do cache");
  });

  it("shows infra errors and scorer errors", async () => {
    const [first, ...rest] = runFixture.cases;
    serve({
      ...runFixture,
      cases: [
        {
          ...first,
          outcome: null,
          infra_error: { detail: "boom", attempts: 2, kind: "timeout" },
          scores: { m: null },
          score_errors: { m: "judge failed" },
        },
        ...rest,
      ],
    });
    renderWithClient(<CaseScreen runId={id} caseId="a" />);
    expect(await screen.findByText(/Erro de infraestrutura \(timeout\): boom/)).toBeInTheDocument();
    expect(screen.getByText("judge failed")).toBeInTheDocument();
  });

  it("says the case does not exist in the run", async () => {
    serve(runFixture);
    renderWithClient(<CaseScreen runId={id} caseId="zzz" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("O caso zzz não existe nessa run.");
  });
});
