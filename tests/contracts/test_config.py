"""Suite configuration (`SuiteConfig`, PRD §8)."""

from typing import Any

import pytest
from pydantic import ValidationError

from magistrate_contracts.config import HttpTarget, ShellTarget, SuiteConfig
from magistrate_contracts.protocol import ExecutionMode
from tests.contracts.helpers import error_locations, load_example


def minimal_config(**overrides: object) -> dict[str, Any]:
    return {
        "suite": "demo",
        "target": {"kind": "shell", "command": ["agent"]},
        "dataset": {"path": "cases.jsonl"},
        "metrics": [{"name": "exact", "kind": "builtin.exact_match"}],
    } | overrides


def test_prd_support_agent_config() -> None:
    config = SuiteConfig.model_validate(load_example("suite-config.v1.support-agent.json"))

    helpfulness = next(metric for metric in config.metrics if metric.name == "helpfulness")
    assert helpfulness.model_extra == {
        "rubric": "rubrics/helpfulness.yaml",
        "judge": {
            "provider": "anthropic",
            "model": "claude-sonnet-5-5",
            "temperature": 0,
            "mode": "live",
        },
    }
    assert config.metrics[0].critical is True
    assert config.dataset.sample is not None
    assert config.dataset.sample.n == 200


def test_prd_chronicle_config() -> None:
    config = SuiteConfig.model_validate(load_example("suite-config.v1.chronicle.json"))

    assert isinstance(config.target, ShellTarget)
    assert config.target.mode is ExecutionMode.HYBRID
    assert config.run.timeout_s == 900
    assert config.metrics[0].model_extra == {"field": "reviewer_score"}
    assert config.dataset.refs == ["input.fixture"]


def test_defaults() -> None:
    config = SuiteConfig.model_validate(minimal_config())

    assert config.run.timeout_s == 60
    assert config.run.concurrency == 4
    assert config.run.repetitions == 1
    assert config.run.max_cost_usd is None
    assert config.run.retries == 2
    assert config.run.rate_limit_per_s is None
    assert config.target.mode is ExecutionMode.LIVE
    assert config.stats.method == "auto"
    assert config.gate.fail_on == ["regressed_critical"]
    assert config.metrics[0].direction is None
    assert config.metrics[0].type is None


def test_http_target() -> None:
    config = SuiteConfig.model_validate(
        minimal_config(target={"kind": "http", "url": "http://localhost:8000"})
    )

    assert isinstance(config.target, HttpTarget)


@pytest.mark.parametrize(
    ("overrides", "location"),
    [
        ({"target": {"kind": "shell", "command": []}}, "target.shell.command"),
        ({"target": {"kind": "http", "url": "localhost:8000"}}, "target.http.url"),
        ({"target": {"kind": "python", "entrypoint": "my_agent.app"}}, "target.python.entrypoint"),
        ({"target": {"kind": "grpc"}}, "target"),
        ({"run": {"concurrency": 0}}, "run.concurrency"),
        ({"run": {"repetitions": -1}}, "run.repetitions"),
        ({"run": {"timeout_s": 0}}, "run.timeout_s"),
        ({"run": {"max_cost_usd": 0}}, "run.max_cost_usd"),
        ({"run": {"retries": -1}}, "run.retries"),
        ({"run": {"retries": 1.5}}, "run.retries"),
        ({"run": {"rate_limit_per_s": 0}}, "run.rate_limit_per_s"),
        ({"run": {"rate_limit_per_s": True}}, "run.rate_limit_per_s"),
        ({"run": {"concurrency": "16"}}, "run.concurrency"),
        ({"stats": {"confidence": 1}}, "stats.confidence"),
        ({"metrics": []}, "metrics"),
        ({"metrics": [{"name": "x", "kind": "k", "critical": "yes"}]}, "metrics.0.critical"),
        ({"metrics": [{"name": "x", "kind": "k", "direction": "up"}]}, "metrics.0.direction"),
        ({"suite": "my suite"}, "suite"),
    ],
)
def test_invalid_fields_are_pointed_at(overrides: dict[str, Any], location: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(minimal_config(**overrides))

    assert error_locations(excinfo) == [location]


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"target": {"kind": "shell", "command": ["a"], "entrypoint": "m:f"}}, "entrypoint"),
        ({"target": {"kind": "shell", "command": ["agent"], "timeout_s": 900}}, "timeout_s"),
        ({"run": {"concurency": 16}}, "concurency"),
        ({"stats": {"resampels": 10}}, "resampels"),
        ({"timeout_s": 60}, "timeout_s"),
    ],
)
def test_unknown_fields_outside_metrics_are_rejected(overrides: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(minimal_config(**overrides))

    assert error_locations(excinfo)[-1].endswith(field)
    assert excinfo.value.errors()[0]["type"] == "extra_forbidden"


def test_repeated_metric_name_is_rejected_by_name() -> None:
    metrics = [{"name": "cost", "kind": "builtin.cost"}, {"name": "cost", "kind": "builtin.cost"}]

    with pytest.raises(ValidationError, match="repeated metric name 'cost'"):
        SuiteConfig.model_validate(minimal_config(metrics=metrics))


def test_future_schema_version() -> None:
    with pytest.raises(ValidationError, match=r"SuiteConfig: unsupported schema_version 2"):
        SuiteConfig.model_validate(minimal_config(schema_version=2))


def test_refs_default_to_empty() -> None:
    config = SuiteConfig.model_validate(minimal_config())

    assert config.dataset.refs == []


@pytest.mark.parametrize(
    "ref",
    [
        "input.fixture",
        "input.attachments[]",
        "input.docs[].path",
        "expected",
        "metadata.source file",
    ],
)
def test_valid_refs(ref: str) -> None:
    config = SuiteConfig.model_validate(
        minimal_config(dataset={"path": "cases.jsonl", "refs": [ref]})
    )

    assert config.dataset.refs == [ref]


@pytest.mark.parametrize(
    "ref",
    [
        "input..fixture",
        "fixture",
        "id",
        "tags",
        "input.",
        ".input",
        "input.[]",
        "input.a]",
        "input.m[][]",
        "",
    ],
)
def test_malformed_ref_is_rejected(ref: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(minimal_config(dataset={"path": "cases.jsonl", "refs": [ref]}))

    assert error_locations(excinfo) == ["dataset.refs.0"]


def test_repeated_ref_is_rejected_by_name() -> None:
    dataset = {"path": "cases.jsonl", "refs": ["input.fixture", "input.fixture"]}

    with pytest.raises(ValidationError, match=r"repeated values: \['input.fixture'\]") as excinfo:
        SuiteConfig.model_validate(minimal_config(dataset=dataset))

    assert error_locations(excinfo) == ["dataset.refs"]


def test_retry_and_rate_limit_policy() -> None:
    config = SuiteConfig.model_validate(minimal_config(run={"retries": 0, "rate_limit_per_s": 2.5}))

    assert config.run.retries == 0
    assert config.run.rate_limit_per_s == 2.5


def test_metric_type_and_direction() -> None:
    metric = {
        "name": "success",
        "kind": "builtin.field",
        "field": "tests_passed",
        "type": "binary",
        "direction": "higher_is_better",
    }

    config = SuiteConfig.model_validate(minimal_config(metrics=[metric]))

    assert config.metrics[0].type == "binary"
    assert config.metrics[0].direction == "higher_is_better"
    assert config.metrics[0].model_extra == {"field": "tests_passed"}


def test_metric_type_and_direction_omitted() -> None:
    config = SuiteConfig.model_validate(
        minimal_config(metrics=[{"name": "cost", "kind": "builtin.cost"}])
    )

    assert config.metrics[0].type is None
    assert config.metrics[0].direction is None
    assert "type" not in (config.metrics[0].model_extra or {})


def test_unknown_metric_type_is_pointed_at() -> None:
    metric = {"name": "x", "kind": "builtin.field", "field": "f", "type": "percent"}

    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(minimal_config(metrics=[metric]))

    assert error_locations(excinfo) == ["metrics.0.type"]


def test_target_modes_default_to_empty_and_live_is_always_supported() -> None:
    config = SuiteConfig.model_validate(minimal_config())

    assert config.target.modes == []
    assert config.target.supports(ExecutionMode.LIVE)
    assert not config.target.supports(ExecutionMode.REPLAY)


def test_target_modes_declared() -> None:
    target = {"kind": "shell", "command": ["agent"], "modes": ["replay", "hybrid"]}
    config = SuiteConfig.model_validate(minimal_config(target=target))

    assert config.target.modes == [ExecutionMode.REPLAY, ExecutionMode.HYBRID]
    assert config.target.supports(ExecutionMode.HYBRID)
    assert not config.target.supports(ExecutionMode.FAKE)


def test_configured_mode_is_supported_without_modes() -> None:
    target = {"kind": "shell", "command": ["agent"], "mode": "replay"}
    config = SuiteConfig.model_validate(minimal_config(target=target))

    assert config.target.supports(ExecutionMode.REPLAY)


@pytest.mark.parametrize("modes", [["record"], ["replay", "replay"], "replay"])
def test_invalid_target_modes_are_pointed_at(modes: object) -> None:
    target = {"kind": "shell", "command": ["agent"], "modes": modes}

    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(minimal_config(target=target))

    assert all(location.startswith("target.shell.modes") for location in error_locations(excinfo))


def test_trace_resolver_configured() -> None:
    config = SuiteConfig.model_validate(
        minimal_config(
            trace_resolvers={"chronicle": {"kind": "builtin.directory", "params": {"path": "t"}}}
        )
    )

    assert config.trace_resolvers["chronicle"].kind == "builtin.directory"
    assert config.trace_resolvers["chronicle"].params == {"path": "t"}


def test_trace_resolvers_default_to_empty() -> None:
    assert SuiteConfig.model_validate(minimal_config()).trace_resolvers == {}


def test_unknown_field_in_a_trace_resolver_is_an_error() -> None:
    with pytest.raises(ValidationError) as excinfo:
        SuiteConfig.model_validate(
            minimal_config(trace_resolvers={"chronicle": {"kind": "x", "path": "t"}})
        )

    assert "trace_resolvers.chronicle.path" in error_locations(excinfo)
