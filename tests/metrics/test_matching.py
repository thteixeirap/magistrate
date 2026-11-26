"""`builtin.exact_match`, `builtin.contains` and `builtin.regex` (spec `metrics`)."""

import pytest
from pydantic import JsonValue

from magistrate.metrics.resolve import MetricConfigError
from tests.metrics.helpers import one, sample, score, scored

REFUND: JsonValue = {"tool": "create_refund", "args": {"order_id": "123"}}


# ------------------------------------------------------------------ exact_match


def test_whole_output_equal() -> None:
    metric = one({"kind": "builtin.exact_match"})
    output: JsonValue = {"args": {"order_id": "123"}, "tool": "create_refund"}

    assert score(metric, sample(output, expected=REFUND)) == 1
    assert score(metric, sample({"tool": "other"}, expected=REFUND)) == 0


def test_output_field_against_expected_field() -> None:
    metric = one(
        {
            "kind": "builtin.exact_match",
            "output_path": "args.order_id",
            "expected_path": "args.order_id",
        }
    )

    assert score(metric, sample(REFUND, expected=REFUND)) == 1


def test_number_and_boolean() -> None:
    metric = one({"kind": "builtin.exact_match", "value": 1})

    assert score(metric, sample(True)) == 0
    assert score(metric, sample(1.0)) == 1


def test_case_insensitive() -> None:
    metric = one({"kind": "builtin.exact_match", "value": "create_refund", "ignore_case": True})

    assert score(metric, sample("Create_Refund")) == 1
    assert (
        score(
            one({"kind": "builtin.exact_match", "value": "create_refund"}), sample("Create_Refund")
        )
        == 0
    )


def test_missing_field_in_the_output() -> None:
    metric = one({"kind": "builtin.exact_match", "output_path": "args.order_id", "value": "123"})

    assert score(metric, sample({"tool": "create_refund"})) == 0


def test_case_without_expected() -> None:
    result = scored(one({"kind": "builtin.exact_match"}), sample(REFUND))

    assert result.scores == {"m": None}
    assert result.score_errors == {}


def test_expected_path_that_does_not_exist() -> None:
    metric = one({"kind": "builtin.exact_match", "output_path": "tool", "expected_path": "name"})

    assert score(metric, sample(REFUND, expected=REFUND)) is None


def test_null_literal_value() -> None:
    metric = one({"kind": "builtin.exact_match", "value": None})

    assert score(metric, sample(None)) == 1
    assert score(metric, sample("x")) == 0


def test_failed_agent_with_null_output() -> None:
    from magistrate_contracts import CaseError

    metric = one({"kind": "builtin.exact_match"})
    error = CaseError(type="max_iterations", message="gave up")

    assert score(metric, sample(None, expected=REFUND, error=error)) == 0


# ------------------------------------------------------------------ contains


def test_snippet_present() -> None:
    metric = one({"kind": "builtin.contains", "value": "pedido 123"})

    assert score(metric, sample("Seu reembolso do pedido 123 foi aprovado")) == 1
    assert score(metric, sample("Seu reembolso do pedido 124 foi aprovado")) == 0


def test_contains_ignore_case() -> None:
    metric = one({"kind": "builtin.contains", "value": "PEDIDO 123", "ignore_case": True})

    assert score(metric, sample("Seu reembolso do pedido 123")) == 1


def test_output_not_textual() -> None:
    metric = one({"kind": "builtin.contains", "value": "create_refund"})

    assert score(metric, sample({"tool": "create_refund"})) == 0


def test_reference_from_expected() -> None:
    metric = one({"kind": "builtin.contains", "expected_path": "snippet"})

    assert score(metric, sample("o pedido 123", expected={"snippet": "pedido"})) == 1


def test_non_textual_reference_from_expected_is_a_scoring_error() -> None:
    result = scored(one({"kind": "builtin.contains"}), sample("x", expected={"a": 1}))

    assert result.scores == {"m": None}
    assert result.score_errors["m"].startswith("TypeError: the reference from expected")


def test_non_textual_value_is_a_config_error() -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.contains", "value": 123})

    [issue] = excinfo.value.issues
    assert issue.field == "metrics[0].value"
    assert "must be a string, got a number" in issue.message


# ------------------------------------------------------------------ regex

PROTOCOL = r"[A-Z]{3}-\d{4}"


def test_partial_match() -> None:
    metric = one({"kind": "builtin.regex", "pattern": PROTOCOL})

    assert score(metric, sample("Protocolo ABC-1234 aberto")) == 1
    assert score(metric, sample("Protocolo abc-1234 aberto")) == 0


def test_full_match() -> None:
    metric = one({"kind": "builtin.regex", "pattern": PROTOCOL, "full_match": True})

    assert score(metric, sample("Protocolo ABC-1234 aberto")) == 0
    assert score(metric, sample("ABC-1234")) == 1


def test_regex_ignore_case() -> None:
    metric = one({"kind": "builtin.regex", "pattern": PROTOCOL, "ignore_case": True})

    assert score(metric, sample("protocolo abc-1234")) == 1


def test_regex_on_a_field_and_on_non_text() -> None:
    metric = one({"kind": "builtin.regex", "pattern": r"^\d+$", "output_path": "args.order_id"})

    assert score(metric, sample(REFUND)) == 1
    assert score(metric, sample({"args": {"order_id": 123}})) == 0
    assert score(metric, sample({})) == 0


def test_pattern_that_does_not_compile() -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.regex", "pattern": "([a-z]"})

    [issue] = excinfo.value.issues
    assert issue.field == "metrics[0].pattern"
    assert "invalid regular expression" in issue.message


def test_pattern_is_required() -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.regex"})

    assert excinfo.value.issues[0].field == "metrics[0].pattern"
