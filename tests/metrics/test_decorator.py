"""`@metric` (design D11, spec "Decorador de métrica no SDK")."""

import asyncio

import pytest

import magistrate
from magistrate.metrics import FunctionMetric, Sample, metric
from magistrate.metrics.base import BuildContext
from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.scoring import score_result
from magistrate_contracts import CaseResult
from tests.metrics import plugins
from tests.metrics.helpers import entry_point, one, sample


def test_decorated_function_is_a_plugin() -> None:
    assert isinstance(plugins.no_pii, FunctionMetric)
    assert plugins.no_pii.types == frozenset({"binary"})
    assert plugins.no_pii.default_type == "binary"
    assert plugins.no_pii.default_direction == "higher_is_better"
    assert plugins.no_pii.params is None


def test_direction_can_be_declared() -> None:
    assert plugins.slow_length.default_direction == "lower_is_better"


def test_function_is_still_callable() -> None:
    assert plugins.no_pii(sample("CPF 123.456.789-09")) == 0
    assert plugins.no_pii(sample("nada")) == 1
    assert plugins.no_pii.__name__ == "no_pii"
    assert "no_pii" in repr(plugins.no_pii)


def test_build_gives_a_scorer() -> None:
    from pathlib import Path

    scorer = plugins.no_pii.build(None, BuildContext(root=Path(), name="pii"))

    assert scorer.score(sample("x")) == 1


def test_async_scorer_is_awaited_by_the_engine() -> None:
    registry = MetricRegistry([entry_point("acme.len", "tests.metrics.plugins:slow_length", "a")])
    resolved = one({"kind": "acme.len"}, registry=registry)
    smp = sample("abcd")
    result = CaseResult(case_id="c1", repetition=0, outcome=smp.outcome, latency_ms=1)

    scored = asyncio.run(score_result(result, smp.case, [resolved]))

    assert scored.scores == {"m": 4.0}


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"type": "percent"}, "unknown metric type"),
        ({"type": "binary", "direction": "up"}, "unknown direction"),
    ],
)
def test_invalid_declarations(kwargs: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        metric(**kwargs)(lambda sample: 1.0)  # type: ignore[arg-type]


def test_sdk_surface() -> None:
    assert magistrate.metric is metric
    assert magistrate.Sample is Sample
    assert set(magistrate.__all__) >= {"metric", "Sample", "MetricType"}
