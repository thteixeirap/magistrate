"""`builtin.tool_name`, `builtin.tool_args` and `builtin.tool_steps` (MET-05)."""

import pytest
from pydantic import JsonValue

from magistrate.metrics.builtin.tools import ToolCall, read_calls
from magistrate.metrics.paths import MISSING
from magistrate.metrics.resolve import MetricConfigError
from tests.metrics.helpers import one, sample, score, scored

REFUND: JsonValue = {"tool": "create_refund", "args": {"order_id": "1000"}}


# ------------------------------------------------------------------ reading calls


def test_single_call() -> None:
    assert read_calls(REFUND) == [ToolCall("create_refund", {"order_id": "1000"})]


def test_list_of_calls_and_missing_args() -> None:
    calls = read_calls([{"tool": "a"}, {"tool": "b", "args": {"x": 1}}])

    assert calls == [ToolCall("a", {}), ToolCall("b", {"x": 1})]


def test_null_and_missing_path_are_no_calls() -> None:
    assert read_calls(None) == []
    assert read_calls(MISSING) == []


@pytest.mark.parametrize(
    "value",
    ["não sei", 3, [1], {"name": "x"}, {"tool": 1}, [{"tool": "a"}, 2]],
)
def test_invalid_shapes(value: JsonValue) -> None:
    assert read_calls(value) is None


def test_null_args_are_empty_and_other_args_keep_the_call() -> None:
    assert read_calls({"tool": "a", "args": None}) == [ToolCall("a", {})]
    assert read_calls({"tool": "a", "args": '{"x": 1}'}) == [ToolCall("a", None)]


def test_tool_name_ignores_the_shape_of_the_arguments() -> None:
    metric = one({"kind": "builtin.tool_name"})
    expected: JsonValue = {"tool": "talk_to_human"}

    assert score(metric, sample({"tool": "talk_to_human", "args": None}, expected=expected)) == 1
    assert score(metric, sample({"tool": "talk_to_human", "args": "{}"}, expected=expected)) == 1


def test_tool_args_null_matches_empty_and_string_never_matches() -> None:
    metric = one({"kind": "builtin.tool_args"})
    expected: JsonValue = {"tool": "talk_to_human"}

    assert score(metric, sample({"tool": "talk_to_human", "args": None}, expected=expected)) == 1
    assert score(metric, sample({"tool": "talk_to_human", "args": "{}"}, expected=expected)) == 0


def test_configured_keys() -> None:
    value: JsonValue = [{"name": "search", "arguments": {"q": "x"}}]

    assert read_calls(value, tool_key="name", args_key="arguments") == [
        ToolCall("search", {"q": "x"})
    ]


# ------------------------------------------------------------------ tool_name


def test_tool_name_right_and_wrong() -> None:
    metric = one({"kind": "builtin.tool_name"})

    assert score(metric, sample(REFUND, expected=REFUND)) == 1
    assert score(metric, sample({"tool": "cancel_order"}, expected=REFUND)) == 0


def test_tool_name_ignores_the_arguments() -> None:
    metric = one({"kind": "builtin.tool_name"})

    assert score(metric, sample({"tool": "create_refund", "args": {}}, expected=REFUND)) == 1


def test_tool_name_with_chosen_keys() -> None:
    metric = one({"kind": "builtin.tool_name", "output_path": "calls", "tool_key": "name"})
    output: JsonValue = {"calls": [{"name": "search", "arguments": {"q": "x"}}]}

    assert score(metric, sample(output, expected=[{"name": "search"}])) == 1


def test_tool_name_order() -> None:
    output: JsonValue = [{"tool": "search"}, {"tool": "answer"}]
    expected: JsonValue = [{"tool": "answer"}, {"tool": "search"}]

    assert score(one({"kind": "builtin.tool_name"}), sample(output, expected=expected)) == 0
    metric = one({"kind": "builtin.tool_name", "order": "any"})
    assert score(metric, sample(output, expected=expected)) == 1
    assert score(metric, sample([{"tool": "search"}] * 2, expected=expected)) == 0


def test_tool_name_output_without_a_call_scores_zero() -> None:
    metric = one({"kind": "builtin.tool_name"})

    assert score(metric, sample("não sei", expected=REFUND)) == 0


def test_tool_name_without_expected_has_no_score() -> None:
    assert score(one({"kind": "builtin.tool_name"}), sample(REFUND)) is None


def test_tool_name_malformed_expected_is_a_scoring_error() -> None:
    result = scored(one({"kind": "builtin.tool_name"}), sample(REFUND, expected="create_refund"))

    assert result.scores["m"] is None
    assert result.score_errors["m"].startswith("TypeError")


# ------------------------------------------------------------------ tool_args


def test_tool_args_wrong_argument() -> None:
    metric = one({"kind": "builtin.tool_args"})
    wrong: JsonValue = {"tool": "create_refund", "args": {"order_id": "1001"}}

    assert score(metric, sample(REFUND, expected=REFUND)) == 1
    assert score(metric, sample(wrong, expected=REFUND)) == 0


def test_tool_args_extra_argument_exact_and_subset() -> None:
    extra: JsonValue = {"tool": "create_refund", "args": {"order_id": "1000", "reason": "x"}}

    assert score(one({"kind": "builtin.tool_args"}), sample(extra, expected=REFUND)) == 0
    subset = one({"kind": "builtin.tool_args", "args_match": "subset"})
    assert score(subset, sample(extra, expected=REFUND)) == 1
    assert score(subset, sample({"tool": "create_refund"}, expected=REFUND)) == 0


def test_tool_args_wrong_tool_and_count() -> None:
    metric = one({"kind": "builtin.tool_args", "args_match": "subset"})

    assert (
        score(metric, sample({"tool": "other", "args": {"order_id": "1000"}}, expected=REFUND)) == 0
    )
    assert score(metric, sample([REFUND, REFUND], expected=REFUND)) == 0
    assert score(metric, sample([REFUND], expected=REFUND)) == 1


def test_tool_args_number_equality_is_json() -> None:
    metric = one({"kind": "builtin.tool_args"})

    assert (
        score(
            metric,
            sample({"tool": "t", "args": {"n": 1.0}}, expected={"tool": "t", "args": {"n": 1}}),
        )
        == 1
    )


def test_tool_args_without_expected_has_no_score() -> None:
    assert score(one({"kind": "builtin.tool_args"}), sample(REFUND)) is None


def test_tool_args_malformed_expected_is_a_scoring_error() -> None:
    result = scored(one({"kind": "builtin.tool_args"}), sample(REFUND, expected=[1, 2]))

    assert result.score_errors["m"].startswith("TypeError")


# ------------------------------------------------------------------ tool_steps


def test_tool_steps_counts_calls() -> None:
    metric = one({"kind": "builtin.tool_steps", "output_path": "calls"})
    output: JsonValue = {"calls": [{"tool": "a"}, {"tool": "b"}, {"tool": "c"}]}

    assert score(metric, sample(output)) == 3


def test_tool_steps_single_null_and_missing() -> None:
    metric = one({"kind": "builtin.tool_steps"})

    assert score(metric, sample(REFUND)) == 1
    assert score(metric, sample(None)) == 0
    assert score(one({"kind": "builtin.tool_steps", "output_path": "nope"}), sample(REFUND)) == 0


def test_tool_steps_defaults() -> None:
    metric = one({"kind": "builtin.tool_steps"})

    assert metric.definition.type == "ordinal"
    assert metric.definition.direction == "lower_is_better"


def test_tool_steps_invalid_output_is_a_scoring_error() -> None:
    result = scored(one({"kind": "builtin.tool_steps"}), sample("texto"))

    assert result.scores["m"] is None
    assert result.score_errors["m"].startswith("TypeError")


def test_unknown_parameter_is_refused() -> None:
    with pytest.raises(MetricConfigError):
        one({"kind": "builtin.tool_name", "args_match": "subset"})
