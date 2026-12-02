"""`builtin.tool_name`, `builtin.tool_args` and `builtin.tool_steps` (MET-05, spec `metrics`).

A tool call is an object with the tool name (`tool_key`, default `tool`) and, optionally, the
arguments (`args_key`, default `args`). The selected value is read as a list of calls: one call
is a list of one, `null` and a path that is not in the output are an empty list. Arguments that
are a JSON string (as in the OpenAI API) are not decoded: configure the keys of the format.
Arguments that are `null` or missing are `{}`; arguments of any other non-object shape keep the
call readable (its name still counts for `builtin.tool_name`), but never match in
`builtin.tool_args`.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, JsonValue

from magistrate.metrics.base import BuildContext, MetricParams, Sample, Scorer, ScoreValue
from magistrate.metrics.builtin._common import (
    BuiltinMetric,
    FunctionScorer,
    OutputParams,
    ReferenceParams,
    json_type,
)
from magistrate.metrics.paths import Missing
from magistrate.metrics.values import json_equal
from magistrate_contracts import MetricType

__all__ = ["TOOL_ARGS", "TOOL_NAME", "TOOL_STEPS", "ToolCall", "read_calls"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    args: dict[str, JsonValue] | None
    """`None` when the call has arguments that are not an object (they never match)."""


def read_calls(
    value: JsonValue | Missing, *, tool_key: str = "tool", args_key: str = "args"
) -> list[ToolCall] | None:
    """The tool calls in `value`, or `None` when it does not have the shape of calls."""
    if isinstance(value, Missing) or value is None:
        return []
    items = value if isinstance(value, list) else [value]
    calls: list[ToolCall] = []
    for item in items:
        if not isinstance(item, dict):
            return None
        name = item.get(tool_key)
        if not isinstance(name, str):
            return None
        args = item.get(args_key)
        if args is None:
            args = {}
        calls.append(ToolCall(name, args if isinstance(args, dict) else None))
    return calls


class _Keys(MetricParams):
    tool_key: str = Field(default="tool", min_length=1, description="Key of the tool name.")
    args_key: str = Field(default="args", min_length=1, description="Key of the arguments.")


class ToolOutputParams(OutputParams, _Keys):
    pass


class ToolNameParams(ReferenceParams, _Keys):
    order: Literal["strict", "any"] = "strict"


class ToolArgsParams(ReferenceParams, _Keys):
    args_match: Literal["exact", "subset"] = "exact"


def _expected_calls(
    params: ToolNameParams | ToolArgsParams, sample: Sample
) -> list[ToolCall] | None:
    """The expected calls; `None` when the case does not provide any (no score)."""
    reference = params.reference(sample.case)
    if isinstance(reference, Missing):
        return None
    calls = read_calls(reference, tool_key=params.tool_key, args_key=params.args_key)
    if calls is None or any(call.args is None for call in calls):
        msg = (
            "the reference from expected must be a tool call or a list of tool calls "
            f"(objects with {params.tool_key!r} and object {params.args_key!r}), "
            f"got {json_type(reference)}"
        )
        raise TypeError(msg)
    return calls


def _tool_name(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, ToolNameParams)

    def score(sample: Sample) -> ScoreValue:
        expected = _expected_calls(params, sample)
        if expected is None:
            return None
        got = read_calls(
            params.selected(sample), tool_key=params.tool_key, args_key=params.args_key
        )
        if got is None:
            return 0.0
        names, wanted = [call.name for call in got], [call.name for call in expected]
        if params.order == "any":
            return Counter(names) == Counter(wanted)
        return names == wanted

    return FunctionScorer(score)


def _args_match(
    got: dict[str, JsonValue] | None, wanted: dict[str, JsonValue] | None, mode: str
) -> bool:
    if got is None or wanted is None:
        return False
    if mode == "subset":
        return all(key in got and json_equal(got[key], value) for key, value in wanted.items())
    return json_equal(got, wanted)


def _tool_args(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, ToolArgsParams)

    def score(sample: Sample) -> ScoreValue:
        expected = _expected_calls(params, sample)
        if expected is None:
            return None
        got = read_calls(
            params.selected(sample), tool_key=params.tool_key, args_key=params.args_key
        )
        if got is None or len(got) != len(expected):
            return 0.0
        return all(
            call.name == want.name and _args_match(call.args, want.args, params.args_match)
            for call, want in zip(got, expected, strict=True)
        )

    return FunctionScorer(score)


def _tool_steps(params: BaseModel | None, context: BuildContext) -> Scorer:
    assert isinstance(params, ToolOutputParams)

    def score(sample: Sample) -> ScoreValue:
        value = params.selected(sample)
        calls = read_calls(value, tool_key=params.tool_key, args_key=params.args_key)
        if calls is None:
            msg = (
                f"the output must be a tool call or a list of tool calls "
                f"(objects with {params.tool_key!r}), got "
                f"{json_type(value) if not isinstance(value, Missing) else 'nothing'}"
            )
            raise TypeError(msg)
        return len(calls)

    return FunctionScorer(score)


_BINARY: frozenset[MetricType] = frozenset({"binary"})

TOOL_NAME = BuiltinMetric(_BINARY, "binary", "higher_is_better", ToolNameParams, _tool_name)
TOOL_ARGS = BuiltinMetric(_BINARY, "binary", "higher_is_better", ToolArgsParams, _tool_args)
TOOL_STEPS = BuiltinMetric(
    frozenset({"ordinal"}), "ordinal", "lower_is_better", ToolOutputParams, _tool_steps
)
