"""Run artifact (`RunArtifact`, the `run.json`)."""

import copy
from importlib.metadata import version
from typing import Any

import pytest
from pydantic import ValidationError

from magistrate_contracts.protocol import ExecutionMode
from magistrate_contracts.run import RunArtifact
from tests.contracts.helpers import error_locations, load_example


@pytest.fixture
def run() -> dict[str, Any]:
    return load_example("run.v1.json")


def test_example_run_is_valid_and_round_trips(run: dict[str, Any]) -> None:
    artifact = RunArtifact.model_validate(run)

    assert artifact.mode is ExecutionMode.HYBRID
    assert artifact.cases[1].outcome is None
    assert artifact.cases[1].infra_error is not None
    assert RunArtifact.model_validate_json(artifact.model_dump_json()) == artifact


def test_contracts_version_defaults_to_the_installed_version(run: dict[str, Any]) -> None:
    del run["contracts_version"]

    assert RunArtifact.model_validate(run).contracts_version == version("magistrate-contracts")


def test_stored_contracts_version_is_kept(run: dict[str, Any]) -> None:
    run["contracts_version"] = "0.0.9"

    assert RunArtifact.model_validate(run).contracts_version == "0.0.9"


@pytest.mark.parametrize(
    ("path", "value", "location"),
    [
        (["created_at"], "2026-11-25T12:00:00", "created_at"),
        (["created_at"], "2026-11-25T09:00:00-03:00", "created_at"),
        (["dataset_hash"], "abc123", "dataset_hash"),
        (["run_id"], "not-a-ulid", "run_id"),
        (["derived_from"], "not-a-ulid", "derived_from"),
        (["totals", "error_rate"], 1.5, "totals.error_rate"),
        (["totals", "cost_usd"], -1, "totals.cost_usd"),
        (["cases", 0, "latency_ms"], -1, "cases.0.latency_ms"),
        (["cases", 0, "scores", "cost"], float("nan"), "cases.0.scores.cost"),
        (["git", "pr"], 0, "git.pr"),
        (["cases", 1, "infra_error", "kind"], "crash", "cases.1.infra_error.kind"),
    ],
)
def test_invalid_fields_are_pointed_at(
    run: dict[str, Any], path: list[str | int], value: object, location: str
) -> None:
    target: Any = run
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(ValidationError) as excinfo:
        RunArtifact.model_validate(run)

    assert error_locations(excinfo) == [location]


def test_repeated_case_repetition_is_rejected(run: dict[str, Any]) -> None:
    run["cases"].append(copy.deepcopy(run["cases"][0]))

    with pytest.raises(ValidationError, match="repeated case 'fizzbuzz-py-001' repetition 0"):
        RunArtifact.model_validate(run)


def test_same_case_with_other_repetition_is_fine(run: dict[str, Any]) -> None:
    extra = copy.deepcopy(run["cases"][0]) | {"repetition": 1}
    run["cases"].append(extra)

    assert len(RunArtifact.model_validate(run).cases) == 3


def test_inverted_confidence_interval_is_rejected(run: dict[str, Any]) -> None:
    run["aggregates"]["cost"]["ci"] = {"low": 0.2, "high": 0.1, "level": 0.95}

    with pytest.raises(ValidationError, match=r"low .* is greater than high"):
        RunArtifact.model_validate(run)


def test_unknown_fields_are_dropped(run: dict[str, Any]) -> None:
    run["totals"]["cache_hit_rate"] = 0.4
    run["new_top_level"] = True

    dumped = RunArtifact.model_validate(run).model_dump()

    assert "cache_hit_rate" not in dumped["totals"]
    assert "new_top_level" not in dumped


def test_artifact_is_immutable(run: dict[str, Any]) -> None:
    artifact = RunArtifact.model_validate(run)

    with pytest.raises(ValidationError):
        artifact.suite = "other"


def test_future_schema_version(run: dict[str, Any]) -> None:
    run["schema_version"] = 2

    with pytest.raises(ValidationError) as excinfo:
        RunArtifact.model_validate(run)

    message = str(excinfo.value)
    assert "RunArtifact" in message
    assert "unsupported schema_version 2" in message
    assert "supported versions: [1]" in message


def test_infra_error_kind(run: dict[str, Any]) -> None:
    run["cases"][1]["infra_error"]["kind"] = "infra_failure"

    artifact = RunArtifact.model_validate(run)

    infra_error = artifact.cases[1].infra_error
    assert infra_error is not None
    assert infra_error.kind == "infra_failure"


def test_infra_error_without_kind_from_older_runs(run: dict[str, Any]) -> None:
    run["cases"][1]["infra_error"].pop("kind", None)

    infra_error = RunArtifact.model_validate(run).cases[1].infra_error

    assert infra_error is not None
    assert infra_error.kind is None
