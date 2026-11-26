"""`builtin.field`, `builtin.cost`, `builtin.latency` and `builtin.no_error` (spec `metrics`)."""

import pytest

from magistrate.metrics.resolve import MetricConfigError
from magistrate_contracts import CaseError, Usage
from tests.metrics.helpers import one, resolve, sample, score, scored


def test_measurement_reported_by_chronicle() -> None:
    [metric] = resolve(
        {
            "name": "reviewer_score",
            "kind": "builtin.field",
            "field": "reviewer_score",
            "critical": True,
        }
    )

    assert metric.definition.critical is True
    assert score(metric, sample(measurements={"reviewer_score": 0.82, "iterations": 3})) == 0.82


def test_measurement_not_reported() -> None:
    result = scored(
        one({"kind": "builtin.field", "field": "iterations"}),
        sample(measurements={"reviewer_score": 0.82}),
    )

    assert result.scores == {"m": None}
    assert result.score_errors == {}


def test_binary_field_with_a_continuous_value() -> None:
    result = scored(
        one({"kind": "builtin.field", "field": "tests_passed", "type": "binary"}),
        sample(measurements={"tests_passed": 0.5}),
    )

    assert result.scores == {"m": None}
    assert result.score_errors == {"m": "ScoreTypeError: 0.5 is not a binary score (0 or 1)"}


def test_ordinal_field() -> None:
    metric = one({"kind": "builtin.field", "field": "iterations", "type": "ordinal"})

    assert score(metric, sample(measurements={"iterations": 4.0})) == 4


@pytest.mark.parametrize("metric", [{}, {"field": ""}, {"field": 3}])
def test_field_is_required(metric: dict[str, object]) -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.field"} | metric)

    assert excinfo.value.issues[0].field == "metrics[0].field"


def test_cost() -> None:
    metric = one({"kind": "builtin.cost"})

    assert score(metric, sample(usage=Usage(cost_usd=0.142))) == 0.142
    assert score(metric, sample()) is None


def test_latency_of_the_pair() -> None:
    metric = one({"kind": "builtin.latency"})

    assert score(metric, sample(latency_ms=1834.5)) == 1834.5
    assert metric.definition.direction == "lower_is_better"


def test_agent_failed() -> None:
    metric = one({"kind": "builtin.no_error"})
    error = CaseError(type="max_iterations", message="gave up after 10 iterations")

    assert score(metric, sample(error=error)) == 0
    assert score(metric, sample("ok")) == 1


@pytest.mark.parametrize("kind", ["builtin.cost", "builtin.latency", "builtin.no_error"])
def test_execution_metrics_take_no_parameters(kind: str) -> None:
    with pytest.raises(MetricConfigError, match="takes no parameters"):
        one({"kind": kind, "field": "x"})
