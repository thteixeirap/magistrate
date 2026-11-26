"""Scoring the pairs of a run (design D9, spec "Scores de cada par" and "Falha de um scorer")."""

import asyncio
from collections.abc import Awaitable

import pytest

from magistrate.metrics.base import Sample, ScoreValue
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import ResolvedMetric
from magistrate.metrics.scoring import MAX_ERROR_LENGTH, score_results
from magistrate_contracts import (
    Case,
    CaseError,
    CaseOutcome,
    CaseResult,
    InfraError,
    MetricDefinition,
    MetricType,
)
from tests.metrics.helpers import entry_point, resolve

PLUGINS = "tests.metrics.plugins"


def cases(count: int) -> dict[str, Case]:
    return {f"c{i:02}": Case(id=f"c{i:02}", input={}, expected={"tool": "x"}) for i in range(count)}


def executed(case_id: str, output: object, repetition: int = 0, **outcome: object) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        repetition=repetition,
        outcome=CaseOutcome(output=output, **outcome),  # type: ignore[arg-type]
        latency_ms=5,
    )


def failed(case_id: str) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        repetition=0,
        outcome=None,
        latency_ms=60000,
        infra_error=InfraError(detail="target exited with code 137", attempts=3),
    )


def run(
    results: list[CaseResult], by_id: dict[str, Case], metrics: tuple[ResolvedMetric, ...]
) -> list[CaseResult]:
    return asyncio.run(score_results(results, by_id, metrics))


TOOL = {
    "name": "tool",
    "kind": "builtin.exact_match",
    "output_path": "tool",
    "expected_path": "tool",
}
COST = {"name": "cost", "kind": "builtin.cost"}


def test_infra_error_has_null_scores_and_no_error() -> None:
    [result] = run([failed("c00")], cases(1), resolve(TOOL, COST))

    assert result.scores == {"tool": None, "cost": None}
    assert result.score_errors == {}
    assert result.infra_error is not None


def test_null_output_of_a_failed_agent_is_scored() -> None:
    error = CaseError(type="max_iterations", message="gave up")

    [result] = run([executed("c00", None, error=error)], cases(1), resolve(TOOL))

    assert result.scores == {"tool": 0.0}


def test_every_metric_has_a_key_in_config_order() -> None:
    [result] = run([executed("c00", {"tool": "x"})], cases(1), resolve(TOOL, COST))

    assert list(result.scores) == ["tool", "cost"]
    assert result.scores == {"tool": 1.0, "cost": None}


def test_plugin_exception_in_2_of_50_pairs() -> None:
    registry = MetricRegistry([entry_point("acme.picky", f"{PLUGINS}:picky", "acme")])
    metrics = resolve({"name": "picky", "kind": "acme.picky"}, TOOL, registry=registry)
    by_id = cases(50)
    results = [
        executed(case_id, {"tool": "x"} if i in (7, 31) else {"tool": "x", "text": "abc"})
        for i, case_id in enumerate(by_id)
    ]

    scored = run(results, by_id, metrics)

    broken = [result for result in scored if result.score_errors]
    assert [result.case_id for result in broken] == ["c07", "c31"]
    for result in broken:
        assert result.scores == {"picky": None, "tool": 1.0}
        assert result.score_errors["picky"].startswith("KeyError: 'text'")
    assert sum(1 for result in scored if result.scores["picky"] == 3.0) == 48


def test_results_are_sorted_whatever_the_input_order() -> None:
    by_id = cases(3)
    results = [
        executed("c02", 1),
        executed("c00", 1, repetition=1),
        executed("c00", 1),
        executed("c01", 1),
    ]

    scored = run(results, by_id, resolve(COST))

    assert [(r.case_id, r.repetition) for r in scored] == [
        ("c00", 0),
        ("c00", 1),
        ("c01", 0),
        ("c02", 0),
    ]


class _Scripted:
    def __init__(self, value: object) -> None:
        self.value = value

    def score(self, sample: Sample, /) -> ScoreValue | Awaitable[ScoreValue]:
        if isinstance(self.value, BaseException):
            raise self.value
        return self.value  # type: ignore[return-value]


def scripted(value: object, metric_type: MetricType = "continuous") -> ResolvedMetric:
    definition = MetricDefinition(
        kind="test.scripted", type=metric_type, direction="higher_is_better"
    )
    return ResolvedMetric(name="s", definition=definition, scorer=_Scripted(value))


def test_long_error_messages_are_truncated() -> None:
    [result] = run([executed("c00", 1)], cases(1), (scripted(ValueError("x" * 1000)),))

    message = result.score_errors["s"]
    assert len(message) == MAX_ERROR_LENGTH
    assert message.startswith("ValueError: xxx")
    assert message.endswith("…")


def test_exception_without_message() -> None:
    [result] = run([executed("c00", 1)], cases(1), (scripted(RuntimeError()),))

    assert result.score_errors == {"s": "RuntimeError"}


def test_value_outside_the_type_is_a_scoring_error() -> None:
    [result] = run([executed("c00", 1)], cases(1), (scripted("high"),))

    assert result.scores == {"s": None}
    assert result.score_errors["s"].startswith("ScoreTypeError: str 'high' is not a number")


@pytest.mark.parametrize("exc", [asyncio.CancelledError(), KeyboardInterrupt()])
def test_cancellation_is_not_swallowed(exc: BaseException) -> None:
    with pytest.raises(type(exc)):
        run([executed("c00", 1)], cases(1), (scripted(exc),))


def test_scores_do_not_depend_on_other_pairs() -> None:
    by_id = cases(4)
    results = [
        executed(case_id, {"tool": "x" if i % 2 else "y"}) for i, case_id in enumerate(by_id)
    ]
    metrics = resolve(TOOL)

    alone = [run([result], by_id, metrics)[0] for result in results]

    assert run(list(reversed(results)), by_id, metrics) == alone
