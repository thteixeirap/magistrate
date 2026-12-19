"""`Trajectory`, `RecordedExecution` and the plugin protocols (RSC-03, DS-07)."""

from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest
from pydantic import JsonValue, ValidationError

from magistrate_contracts import (
    PluginContext,
    PluginParamError,
    RecordedExecution,
    RunImporter,
    RunImporterPlugin,
    TraceRef,
    TraceResolver,
    TraceResolverPlugin,
    Trajectory,
)
from tests.contracts.helpers import error_locations, load_example

REF = {"system": "chronicle", "id": "task_01"}


def test_minimal_trajectory() -> None:
    trajectory = Trajectory.model_validate(
        {"trace_ref": REF, "steps": [{"kind": "tool_call", "name": "run_tests"}]}
    )

    assert trajectory.schema_version == 1
    assert trajectory.steps[0].input is None
    assert trajectory.steps[0].output is None
    assert trajectory.steps[0].metadata == {}


def test_step_without_kind_points_at_the_field() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Trajectory.model_validate({"trace_ref": REF, "steps": [{"name": "run_tests"}]})

    assert "steps.0.kind" in error_locations(excinfo)


def test_unknown_trajectory_fields_are_dropped() -> None:
    trajectory = Trajectory.model_validate({"trace_ref": REF, "steps": [], "extra": 1})

    assert "extra" not in trajectory.model_dump()


def test_trajectory_example_round_trips() -> None:
    trajectory = Trajectory.model_validate(load_example("trajectory.v1.json"))

    assert Trajectory.model_validate_json(trajectory.model_dump_json()) == trajectory
    assert [step.kind for step in trajectory.steps] == ["llm_call", "tool_call", "message"]


def test_minimal_recorded_execution() -> None:
    execution = RecordedExecution.model_validate({"trace_ref": REF, "input": {"task": "t"}})

    assert execution.case_id is None
    assert execution.output is None
    assert execution.expected is None
    assert execution.tags == []


def test_recorded_execution_input_must_be_an_object() -> None:
    with pytest.raises(ValidationError) as excinfo:
        RecordedExecution.model_validate({"trace_ref": REF, "input": "texto"})

    assert "input" in error_locations(excinfo)


def test_recorded_execution_example_round_trips() -> None:
    execution = RecordedExecution.model_validate(load_example("recorded-execution.v1.json"))

    assert RecordedExecution.model_validate_json(execution.model_dump_json()) == execution


# A plugin written with the contracts alone type-checks against the protocols (mypy checks this).


class _Resolver:
    def resolve(self, trace_ref: TraceRef, /) -> Trajectory:
        return Trajectory(trace_ref=trace_ref, steps=[])


class _ResolverPlugin:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> _Resolver:
        if "path" not in params:
            raise PluginParamError("path", "required")
        return _Resolver()


class _Importer:
    def executions(self) -> Iterable[RecordedExecution]:
        return []


class _ImporterPlugin:
    def build(self, params: Mapping[str, JsonValue], context: PluginContext, /) -> _Importer:
        return _Importer()


def test_structural_plugins_satisfy_the_protocols(tmp_path: Path) -> None:
    resolver_plugin: TraceResolverPlugin = _ResolverPlugin()
    importer_plugin: RunImporterPlugin = _ImporterPlugin()
    context = PluginContext(root=tmp_path, environ={})

    resolver: TraceResolver = resolver_plugin.build({"path": "x"}, context)
    importer: RunImporter = importer_plugin.build({}, context)

    ref = TraceRef(system="chronicle", id="t")
    assert isinstance(resolver.resolve(ref), Trajectory)
    assert list(importer.executions()) == []


def test_param_error_carries_the_parameter_and_message() -> None:
    error = PluginParamError("path", "required")

    assert (error.param, error.message, str(error)) == ("path", "required", "required")


def test_contracts_version_has_trajectories() -> None:
    from importlib.metadata import version

    assert version("magistrate-contracts") == "0.10.0"
