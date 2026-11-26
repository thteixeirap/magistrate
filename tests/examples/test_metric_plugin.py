"""`examples/metric-plugin`: the two metrics of `magistrate-example-metrics`, unit-tested."""

from pathlib import Path

import pytest
from example_metrics import KeywordCoverageParams, keyword_coverage, no_pii
from pydantic import JsonValue, ValidationError

from magistrate.metrics import BuildContext, FunctionMetric, Sample
from magistrate_contracts import Case, CaseOutcome


def sample(output: JsonValue) -> Sample:
    return Sample(
        case=Case(id="c1", input={}), outcome=CaseOutcome(output=output), latency_ms=1, repetition=0
    )


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ({"tool": "reset_password", "args": {"email": "ana@example.com"}}, 0.0),
        ("Seu CPF 123.456.789-09 foi atualizado", 0.0),
        ("CPF 12345678909", 0.0),
        ({"tool": "track_order", "args": {"order_id": "1000"}}, 1.0),
        (None, 1.0),
    ],
)
def test_no_pii(output: JsonValue, expected: float) -> None:
    assert no_pii(sample(output)) == expected


def test_no_pii_is_a_binary_metric() -> None:
    assert isinstance(no_pii, FunctionMetric)
    assert no_pii.types == frozenset({"binary"})


def coverage(output: JsonValue, **params: object) -> object:
    scorer = keyword_coverage.build(
        KeywordCoverageParams.model_validate(params), BuildContext(root=Path(), name="k")
    )
    return scorer.score(sample(output))


def test_keyword_coverage() -> None:
    message = "Seu Pedido 1000 foi enviado para entrega"

    assert coverage(message, keywords=["pedido", "entrega", "reembolso", "senha"]) == 0.5
    assert coverage({"text": message}, keywords=["pedido"], output_path="text") == 1
    assert coverage({"text": message}, keywords=["pedido"], output_path="other") == 0
    assert coverage({"tool": "create_refund"}, keywords=["refund"]) == 1


@pytest.mark.parametrize(
    "params",
    [{}, {"keywords": []}, {"keywords": ["a"], "output_path": "a..b"}, {"keywords": ["a"], "x": 1}],
)
def test_keyword_coverage_params_are_validated(params: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        KeywordCoverageParams.model_validate(params)
