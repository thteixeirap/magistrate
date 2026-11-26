"""Resolving the metrics of a suite (design D4, spec "Definição resolvida" and "Validação")."""

from pathlib import Path

import pytest

from magistrate.metrics.registry import MetricRegistry
from magistrate.metrics.resolve import MetricConfigError
from magistrate_contracts import JudgeDefinition, MetricDefinition
from tests.metrics import plugins
from tests.metrics.helpers import entry_point, resolve, sample, score

PLUGINS = "tests.metrics.plugins"


def problems(*metrics: dict[str, object], registry: MetricRegistry | None = None) -> list[str]:
    with pytest.raises(MetricConfigError) as excinfo:
        resolve(*metrics, registry=registry)
    return [str(issue) for issue in excinfo.value.issues]


def test_defaults_of_the_kind() -> None:
    [cost] = resolve({"name": "cost", "kind": "builtin.cost"})

    assert cost.name == "cost"
    assert cost.definition == MetricDefinition(
        kind="builtin.cost", type="continuous", direction="lower_is_better", critical=False
    )


def test_type_overridden() -> None:
    [success] = resolve(
        {"name": "success", "kind": "builtin.field", "field": "tests_passed", "type": "binary"}
    )

    assert success.definition.type == "binary"
    assert success.definition.direction == "higher_is_better"


def test_direction_and_critical_from_the_config() -> None:
    [metric] = resolve(
        {
            "name": "iterations",
            "kind": "builtin.field",
            "field": "iterations",
            "direction": "lower_is_better",
            "critical": True,
        }
    )

    assert metric.definition.direction == "lower_is_better"
    assert metric.definition.critical is True


def test_type_not_accepted() -> None:
    assert problems({"name": "match", "kind": "builtin.exact_match", "type": "ordinal"}) == [
        "magistrate.yaml: metrics[0].type: metric 'match': type 'ordinal' is not accepted by "
        "builtin.exact_match (accepted: binary)"
    ]


def test_unknown_kind() -> None:
    [problem] = problems({"name": "exact", "kind": "builtin.exact_macth"})

    assert problem.startswith("magistrate.yaml: metrics[0].kind: metric 'exact': ")
    assert "'builtin.exact_macth'" in problem


def test_several_problems() -> None:
    found = problems(
        {"name": "ok", "kind": "builtin.cost"},
        {"name": "protocol", "kind": "builtin.regex", "pattern": "([a-z]"},
        {"name": "success", "kind": "builtin.field"},
    )

    assert len(found) == 2
    assert found[0].startswith("magistrate.yaml: metrics[1].pattern: metric 'protocol': ")
    assert found[1] == (
        "magistrate.yaml: metrics[2].field: metric 'success': missing required parameter"
    )


def test_unknown_parameter() -> None:
    assert problems(
        {"name": "c", "kind": "builtin.contains", "value": "x", "ignorecase": True}
    ) == ["magistrate.yaml: metrics[0].ignorecase: metric 'c': unknown parameter"]


def test_parameter_of_a_kind_without_parameters() -> None:
    [problem] = problems({"name": "cost", "kind": "builtin.cost", "field": "x"})

    assert problem == (
        "magistrate.yaml: metrics[0].field: metric 'cost': unknown parameter "
        "(builtin.cost takes no parameters)"
    )


def test_parameter_of_the_wrong_type() -> None:
    [problem] = problems({"name": "e", "kind": "builtin.exact_match", "ignore_case": "yes"})

    assert problem.startswith("magistrate.yaml: metrics[0].ignore_case: metric 'e': ")


def test_duplicated_reference() -> None:
    [problem] = problems(
        {"name": "e", "kind": "builtin.exact_match", "value": "x", "expected_path": "tool"}
    )

    assert "`value`" in problem
    assert "`expected_path`" in problem
    assert problem.startswith("magistrate.yaml: metrics[0]: metric 'e': ")


def test_malformed_path_parameter() -> None:
    [problem] = problems({"name": "e", "kind": "builtin.exact_match", "output_path": "args..id"})

    assert "metrics[0].output_path" in problem
    assert "empty segment" in problem


def test_plugin_with_parameters() -> None:
    registry = MetricRegistry([entry_point("acme.threshold", f"{PLUGINS}:threshold", "acme")])

    [metric] = resolve({"name": "t", "kind": "acme.threshold", "threshold": 0.5}, registry=registry)

    assert score(metric, sample(measurements={"value": 0.7})) == 1
    assert score(metric, sample(measurements={"value": 0.2})) == 0
    assert score(metric, sample()) is None


def test_plugin_parameters_are_validated() -> None:
    registry = MetricRegistry([entry_point("acme.threshold", f"{PLUGINS}:threshold", "acme")])

    found = problems(
        {"name": "t", "kind": "acme.threshold", "threshold": "high", "extra": 1},
        registry=registry,
    )

    assert [problem.split(": ")[1] for problem in found] == [
        "metrics[0].threshold",
        "metrics[0].extra",
    ]


def test_conflict_and_load_error_are_config_problems() -> None:
    registry = MetricRegistry(
        [
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "one"),
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "two"),
            entry_point("acme.broken", "tests.metrics.broken_plugin:metric", "acme"),
        ]
    )

    found = problems(
        {"name": "a", "kind": "acme.no_pii"},
        {"name": "b", "kind": "acme.broken"},
        registry=registry,
    )

    assert "metrics[0].kind" in found[0]
    assert "one, two" in found[0]
    assert "metrics[1].kind" in found[1]
    assert "ImportError" in found[1]


def test_plugin_that_fails_to_build() -> None:
    registry = MetricRegistry([entry_point("acme.x", f"{PLUGINS}:exploding", "acme")])

    [problem] = problems({"name": "x", "kind": "acme.x", "threshold": 1}, registry=registry)

    assert problem == (
        "magistrate.yaml: metrics[0]: metric 'x': acme.x failed to build: RuntimeError: boom"
    )


def test_order_of_the_config_is_kept() -> None:
    names = [
        m.name
        for m in resolve(
            {"name": "b", "kind": "builtin.cost"}, {"name": "a", "kind": "builtin.latency"}
        )
    ]

    assert names == ["b", "a"]


def test_error_needs_issues() -> None:
    with pytest.raises(ValueError, match="at least one issue"):
        MetricConfigError([])


def test_error_message_lists_the_issues() -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        resolve({"name": "x", "kind": "nope"}, {"name": "y", "kind": "nope"})

    assert str(excinfo.value).splitlines()[0] == "2 problems found"


def test_decorated_plugin_is_resolved(tmp_path: Path) -> None:
    registry = MetricRegistry([entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme")])

    [metric] = resolve({"name": "pii", "kind": "acme.no_pii"}, registry=registry)

    assert metric.definition.type == "binary"
    assert metric.definition.direction == "higher_is_better"
    assert score(metric, sample({"cpf": "123.456.789-09"})) == 0
    assert score(metric, sample({"cpf": "none"})) == 1
    assert plugins.no_pii.default_type == "binary"


def test_unknown_parameter_is_rejected_even_when_the_plugin_model_ignores_extras() -> None:
    registry = MetricRegistry([entry_point("acme.lenient", f"{PLUGINS}:lenient", "acme")])

    found = problems(
        {"name": "t", "kind": "acme.lenient", "threshold": 0.5, "treshold": 0.7},
        registry=registry,
    )

    assert found == ["magistrate.yaml: metrics[0].treshold: metric 't': unknown parameter"]


def test_aliased_parameter_is_accepted_only_by_its_alias() -> None:
    [metric] = resolve({"name": "s", "kind": "builtin.json_schema", "schema": True})
    assert metric.name == "s"

    found = problems({"name": "s", "kind": "builtin.json_schema", "inline_schema": True})

    assert any("metrics[0].inline_schema: metric 's': unknown parameter" in p for p in found)


class _JudgeLike:
    """A plugin whose scorer says which judge it is (llm-judge D13)."""

    types = frozenset({"ordinal"})
    default_type = "ordinal"
    default_direction = "higher_is_better"
    params = None

    def __init__(self, definition: object) -> None:
        self.definition = definition

    def build(self, params: object, context: object, /) -> object:
        scorer = type("S", (), {"score": lambda self, sample: 1})()
        scorer.judge_definition = self.definition
        return scorer


JUDGE = JudgeDefinition(
    provider="anthropic",
    model="claude-sonnet-5-5",
    temperature=0,
    max_tokens=1024,
    mode="fake",
    rubric_hash="sha256:" + "0" * 64,
    prompt_version=1,
)


def test_judge_definition_of_the_scorer_is_recorded() -> None:
    registry = MetricRegistry([], builtins={"builtin.j": _JudgeLike(JUDGE)})  # type: ignore[dict-item]

    [metric] = resolve({"name": "j", "kind": "builtin.j"}, registry=registry)

    assert metric.definition.judge == JUDGE


def test_other_judge_definition_values_are_ignored() -> None:
    registry = MetricRegistry([], builtins={"builtin.j": _JudgeLike("not a definition")})  # type: ignore[dict-item]

    [metric] = resolve({"name": "j", "kind": "builtin.j"}, registry=registry)

    assert metric.definition.judge is None


class _ClosablePlugin:
    types = frozenset({"binary"})
    default_type = "binary"
    default_direction = "higher_is_better"
    params = None

    def __init__(self) -> None:
        self.closed = False

    def build(self, params: object, context: object, /) -> object:
        plugin = self

        class Scorer:
            def score(self, sample: object) -> int:
                return 1

            async def aclose(self) -> None:
                plugin.closed = True

        return Scorer()


def test_built_scorers_are_closed_when_a_later_metric_fails() -> None:
    import asyncio

    from magistrate.runner.execute import run_suite
    from tests.runner.helpers import make_cases, make_suite

    plugin = _ClosablePlugin()
    registry = MetricRegistry([], builtins={"builtin.c": plugin})  # type: ignore[dict-item]
    suite = make_suite(
        make_cases(1),
        metrics=[{"name": "c", "kind": "builtin.c"}, {"name": "x", "kind": "builtin.nope"}],
    )

    with pytest.raises(MetricConfigError) as excinfo:
        asyncio.run(run_suite(suite, environ={}, registry=registry))

    assert [metric.name for metric in excinfo.value.built] == ["c"]
    assert plugin.closed
