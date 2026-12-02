"""The cases that regressed the most (RPT-05, spec reports)."""

from collections.abc import Mapping

from magistrate.compare import compare_runs
from magistrate.regressions import DIFF_MAX_LINES, RegressionList, top_regressions
from magistrate_contracts import (
    CaseOutcome,
    CaseResult,
    InfraError,
    MetricDefinition,
    RunArtifact,
    StatsConfig,
    TraceRef,
)
from tests.report.helpers import make
from tests.stats.runs import HASH, definition

BASE_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"
HEAD_ID = "01M8EM30PKJ6Q6ADRG6YM7K93G"


def result(
    case_id: str,
    scores: Mapping[str, float],
    *,
    output: object = "x",
    repetition: int = 0,
    trace: str | None = None,
    infra: bool = False,
) -> CaseResult:
    ref = TraceRef(system="chronicle", id=trace) if trace else None
    return CaseResult(
        case_id=case_id,
        repetition=repetition,
        outcome=None if infra else CaseOutcome(output=output, trace_ref=ref),  # type: ignore[arg-type]
        scores=dict(scores),
        latency_ms=1,
        infra_error=InfraError(detail="boom", attempts=1, kind="timeout") if infra else None,
    )


def runs(
    base: list[CaseResult],
    head: list[CaseResult],
    metrics: Mapping[str, MetricDefinition] | None = None,
) -> tuple[RunArtifact, RunArtifact]:
    defs = dict(metrics) if metrics is not None else {"m": definition("continuous", critical=True)}
    base_run = make(base, run_id=BASE_ID).model_copy(update={"metrics": defs, "dataset_hash": HASH})
    head_run = make(head, run_id=HEAD_ID).model_copy(update={"metrics": defs})
    return base_run, head_run


def regress(base: RunArtifact, head: RunArtifact, limit: int = 5) -> RegressionList:
    return top_regressions(base, head, compare_runs(base, head, StatsConfig()), limit=limit)


def test_critical_metric_ranks_before_non_critical() -> None:
    metrics = {
        "crit": definition("continuous", critical=True),
        "soft": definition("continuous"),
    }
    base, head = runs(
        [
            result("a", {"crit": 1.0, "soft": 1.0}),
            result("b", {"crit": 1.0, "soft": 1.0}),
            result("c", {"crit": 0.0, "soft": 0.0}),
        ],
        [
            result("a", {"crit": 1.0, "soft": 0.0}),
            result("b", {"crit": 0.5, "soft": 1.0}),
            result("c", {"crit": 0.0, "soft": 0.0}),
        ],
        metrics,
    )

    listed = regress(base, head)

    assert [c.case_id for c in listed.cases] == ["b", "a"]
    assert listed.total == 2


def test_lower_is_better_regresses_when_it_grows() -> None:
    metrics = {"cost": definition("continuous", "lower_is_better")}
    base, head = runs(
        [result("a", {"cost": 1.0}), result("b", {"cost": 1.0})],
        [result("a", {"cost": 3.0}), result("b", {"cost": 1.0})],
        metrics,
    )

    listed = regress(base, head)

    assert [c.case_id for c in listed.cases] == ["a"]
    assert listed.cases[0].deltas[0].delta == 2.0


def test_improvement_alone_is_not_a_regression() -> None:
    base, head = runs(
        [result("a", {"m": 0.0}), result("b", {"m": 1.0})],
        [result("a", {"m": 1.0}), result("b", {"m": 1.0})],
    )

    assert regress(base, head) == RegressionList(cases=(), total=0)


def test_metric_without_range_is_ignored() -> None:
    base, head = runs([result("a", {"m": 0.5})], [result("a", {"m": 0.5})])

    assert regress(base, head).total == 0


def test_metric_that_was_not_compared_is_ignored() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}), result("b", {"m": 0.0})],
    )
    head = head.model_copy(update={"metrics": {"m": definition("binary", critical=True)}})

    assert regress(base, head).total == 0  # type changed: no comparison, no regression


def test_repetitions_are_averaged() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}), result("a", {"m": 1.0}, repetition=1), result("b", {"m": 0.0})],
        [result("a", {"m": 1.0}), result("a", {"m": 0.0}, repetition=1), result("b", {"m": 0.0})],
    )

    listed = regress(base, head)

    assert listed.cases[0].deltas[0].head == 0.5


def test_output_diff_and_traces() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}, output={"answer": "42"}, trace="t1"), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}, output={"answer": "41"}, trace="t2"), result("b", {"m": 0.0})],
    )

    case = regress(base, head).cases[0]

    assert '-  "answer": "42"' in case.diff
    assert '+  "answer": "41"' in case.diff
    assert case.diff[0] == "--- base/a"
    assert case.diff[1] == "+++ head/a"
    assert case.base_trace is not None
    assert case.base_trace.id == "t1"
    assert case.head_trace is not None
    assert case.head_trace.id == "t2"


def test_missing_outcome_shows_the_infrastructure_error() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}, output="ok"), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}, infra=True), result("b", {"m": 0.0})],
    )

    case = regress(base, head).cases[0]

    assert "+infrastructure error (timeout): boom" in case.diff
    assert case.head_trace is None


def test_no_outcome_and_no_error() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}), result("b", {"m": 0.0})],
    )
    base_cases = [c.model_copy(update={"outcome": None}) for c in base.cases]
    base = base.model_copy(update={"cases": base_cases})

    assert "-no outcome" in regress(base, head).cases[0].diff


def test_long_diff_is_cut() -> None:
    long_output = {f"k{i:03}": i for i in range(100)}
    changed = {f"k{i:03}": -i for i in range(100)}
    base, head = runs(
        [result("a", {"m": 1.0}, output=long_output), result("b", {"m": 0.0})],
        [result("a", {"m": 0.0}, output=changed), result("b", {"m": 0.0})],
    )

    case = regress(base, head).cases[0]

    assert len(case.diff) == DIFF_MAX_LINES
    assert case.diff_cut > 0


def test_limit_and_total() -> None:
    base, head = runs(
        [result(f"c{i}", {"m": 1.0}) for i in range(4)] + [result("z", {"m": 0.0})],
        [result(f"c{i}", {"m": 1.0 - 0.1 * (i + 1)}) for i in range(4)] + [result("z", {"m": 0.0})],
    )

    listed = regress(base, head, limit=2)

    assert [c.case_id for c in listed.cases] == ["c3", "c2"]
    assert listed.total == 4
    assert regress(base, head, limit=0).cases == ()


def test_case_scored_in_base_but_not_in_head_is_the_worst_regression() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}), result("b", {"m": 0.5}), result("c", {"m": 0.0})],
        [result("a", {}, infra=True), result("b", {"m": 0.0}), result("c", {"m": 0.0})],
    )

    listed = regress(base, head)

    assert [c.case_id for c in listed.cases] == ["a", "b"]
    lost = listed.cases[0].deltas[0]
    assert (lost.base, lost.head, lost.delta, lost.worsening) == (1.0, None, None, -1.0)
    assert "+infrastructure error (timeout): boom" in listed.cases[0].diff


def test_lost_score_counts_even_without_a_range() -> None:
    base, head = runs(
        [result("a", {"m": 0.5}), result("b", {"m": 0.5})],
        [result("a", {}, infra=True), result("b", {"m": 0.5})],
    )

    listed = regress(base, head)

    assert [c.case_id for c in listed.cases] == ["a"]
    assert listed.cases[0].deltas[0].worsening == -1.0


def test_case_absent_from_head_is_not_a_regression() -> None:
    base, head = runs(
        [result("a", {"m": 1.0}), result("b", {"m": 0.0})],
        [result("b", {"m": 0.0})],
    )

    assert regress(base, head).total == 0


def test_lost_score_is_rendered_as_a_dash() -> None:
    from magistrate.report.model import _regression_row

    base, head = runs(
        [result("a", {"m": 1.0}), result("b", {"m": 0.0})],
        [result("a", {}, infra=True), result("b", {"m": 0.0})],
    )

    row = _regression_row(regress(base, head).cases[0])

    assert (row.deltas[0].head, row.deltas[0].delta) == ("-", "-")
