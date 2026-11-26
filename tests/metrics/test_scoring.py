"""Scoring the pairs of a run (design D9, spec "Scores de cada par" and "Falha de um scorer")."""

import asyncio
import random
from collections.abc import Awaitable

import pytest

from magistrate.metrics.base import Sample, Scored, ScoreValue
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import ResolvedMetric
from magistrate.metrics.scoring import MAX_ERROR_LENGTH, close_scorers, score_results
from magistrate_contracts import (
    Case,
    CaseError,
    CaseOutcome,
    CaseResult,
    InfraError,
    JudgeCall,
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


# ---------------------------------------------------------------- details (llm-judge D11)

HASH = "sha256:" + "cd" * 32


def test_plugin_with_rationale() -> None:
    metric = scripted(Scored(1, rationale="sem PII"), metric_type="binary")

    [result] = run([executed("c00", "texto")], cases(1), (metric,))

    assert result.scores == {"s": 1.0}
    assert result.score_details["s"].rationale == "sem PII"
    assert result.score_details["s"].judge is None


def test_judge_call_is_recorded() -> None:
    call = JudgeCall(request_hash=HASH, model="m", source="fake", input_tokens=3)

    [result] = run([executed("c00", 1)], cases(1), (scripted(Scored(4, judge=call), "ordinal"),))

    assert result.scores == {"s": 4}
    assert result.score_details["s"].judge == call


def test_builtin_metrics_have_no_details() -> None:
    scored = run([executed("c00", {"tool": "x"}), failed("c01")], cases(2), resolve(TOOL, COST))

    assert all(result.score_details == {} for result in scored)


def test_scored_without_detail_writes_none() -> None:
    [result] = run([executed("c00", 1)], cases(1), (scripted(Scored(0.5)),))

    assert result.scores == {"s": 0.5}
    assert result.score_details == {}


def test_rejected_value_writes_no_detail() -> None:
    metric = scripted(Scored(0.5, rationale="meh"), metric_type="binary")

    [result] = run([executed("c00", 1)], cases(1), (metric,))

    assert result.scores == {"s": None}
    assert result.score_errors["s"].startswith("ScoreTypeError")
    assert result.score_details == {}


# ---------------------------------------------------------------- concurrency (llm-judge D12)


class _Slow:
    """An async scorer that records how many pairs are being scored at once."""

    def __init__(self, seed: int) -> None:
        self.active = 0
        self.peak = 0
        self.rng = random.Random(seed)

    async def score(self, sample: Sample, /) -> ScoreValue:
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(self.rng.uniform(0, 0.005))
        self.active -= 1
        return int(sample.case.id[1:])


def slow(seed: int = 0) -> tuple[ResolvedMetric, _Slow]:
    scorer = _Slow(seed)
    definition = MetricDefinition(kind="test.slow", type="ordinal", direction="higher_is_better")
    return ResolvedMetric(name="slow", definition=definition, scorer=scorer), scorer


def test_concurrent_scoring_is_bounded_and_ordered() -> None:
    by_id = cases(20)
    metric, scorer = slow()
    results = [executed(case_id, 1) for case_id in reversed(list(by_id))]

    scored = asyncio.run(score_results(results, by_id, (metric,), concurrency=4))

    assert scorer.peak == 4
    assert [result.case_id for result in scored] == sorted(by_id)
    assert [result.scores["slow"] for result in scored] == list(range(20))


def test_completion_order_does_not_change_the_result() -> None:
    by_id = cases(20)
    results = [executed(case_id, 1) for case_id in by_id]

    first = asyncio.run(score_results(results, by_id, (slow(1)[0],), concurrency=8))
    second = asyncio.run(score_results(results, by_id, (slow(2)[0],), concurrency=8))

    assert first == second


def test_concurrency_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        asyncio.run(score_results([], {}, (), concurrency=0))


def test_cancellation_propagates_with_concurrency() -> None:
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            score_results(
                [executed("c00", 1), executed("c01", 1)],
                cases(2),
                (scripted(asyncio.CancelledError()),),
                concurrency=2,
            )
        )


class _Closable:
    def __init__(self) -> None:
        self.closed = 0

    def score(self, sample: Sample, /) -> ScoreValue:
        return 1

    async def aclose(self) -> None:
        self.closed += 1


def test_close_scorers_calls_optional_aclose() -> None:
    closable = _Closable()
    definition = MetricDefinition(kind="test.c", type="binary", direction="higher_is_better")
    metrics = (
        ResolvedMetric(name="c", definition=definition, scorer=closable),
        scripted(1),
    )

    asyncio.run(close_scorers(metrics))

    assert closable.closed == 1


def test_empty_rationale_writes_no_detail() -> None:
    [result] = run([executed("c00", 1)], cases(1), (scripted(Scored(1, rationale="")),))

    assert result.score_details == {}


def test_unknown_case_id_raises_key_error_not_a_group() -> None:
    with pytest.raises(KeyError):
        asyncio.run(score_results([executed("zz", 1)], {}, (scripted(1),), concurrency=2))


class _BadClose(_Closable):
    async def aclose(self) -> None:
        self.closed += 1
        msg = "socket already closed"
        raise RuntimeError(msg)


def test_close_scorers_closes_all_and_reports_failures() -> None:
    bad, good = _BadClose(), _Closable()
    definition = MetricDefinition(kind="test.c", type="binary", direction="higher_is_better")
    metrics = (
        ResolvedMetric(name="bad", definition=definition, scorer=bad),
        ResolvedMetric(name="good", definition=definition, scorer=good),
    )

    failures = asyncio.run(close_scorers(metrics))

    assert (bad.closed, good.closed) == (1, 1)
    assert failures == ["metric bad: RuntimeError: socket already closed"]
