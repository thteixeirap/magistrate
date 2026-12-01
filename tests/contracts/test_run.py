"""Run artifact (`RunArtifact`, the `run.json`)."""

import copy
import json
from importlib.metadata import version
from typing import Any

import pytest
from pydantic import ValidationError

from magistrate_contracts.protocol import ExecutionMode
from magistrate_contracts.run import RunArtifact
from tests.contracts.helpers import FIXTURES_DIR, error_locations, load_example


@pytest.fixture
def run() -> dict[str, Any]:
    return load_example("run.v1.json")


def test_example_run_is_valid_and_round_trips(run: dict[str, Any]) -> None:
    artifact = RunArtifact.model_validate(run)

    assert artifact.mode is ExecutionMode.HYBRID
    assert artifact.cases[2].outcome is None
    assert artifact.cases[2].infra_error is not None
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
        (["cases", 2, "infra_error", "kind"], "crash", "cases.2.infra_error.kind"),
        (["metrics", "success", "type"], "percent", "metrics.success.type"),
        (["metrics", "success", "direction"], "up", "metrics.success.direction"),
        (["cases", 0, "score_errors", "success"], "", "cases.0.score_errors.success"),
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

    assert len(RunArtifact.model_validate(run).cases) == 4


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
    run["cases"][2]["infra_error"]["kind"] = "infra_failure"

    artifact = RunArtifact.model_validate(run)

    infra_error = artifact.cases[2].infra_error
    assert infra_error is not None
    assert infra_error.kind == "infra_failure"


def test_infra_error_without_kind_from_older_runs(run: dict[str, Any]) -> None:
    run["cases"][2]["infra_error"].pop("kind", None)

    infra_error = RunArtifact.model_validate(run).cases[2].infra_error

    assert infra_error is not None
    assert infra_error.kind is None


def test_metric_definitions() -> None:
    definition = {
        "kind": "builtin.field",
        "type": "continuous",
        "direction": "higher_is_better",
        "critical": True,
    }
    run = load_example("run.v1.json") | {"metrics": {"reviewer_score": definition}}

    artifact = RunArtifact.model_validate(run)

    assert artifact.metrics["reviewer_score"].model_dump(exclude={"judge"}) == definition
    assert artifact.metrics["reviewer_score"].judge is None


def test_run_written_before_metrics_is_still_valid() -> None:
    data = json.loads((FIXTURES_DIR / "run" / "v0.3.0" / "run.json").read_text(encoding="utf-8"))

    artifact = RunArtifact.model_validate(data)

    assert artifact.metrics == {}
    assert all(result.score_errors == {} for result in artifact.cases)


def test_score_error_is_kept(run: dict[str, Any]) -> None:
    run["cases"][0]["scores"]["no_pii"] = None
    run["cases"][0]["score_errors"] = {"no_pii": "KeyError: 'text'"}

    artifact = RunArtifact.model_validate(run)

    assert artifact.cases[0].scores["no_pii"] is None
    assert artifact.cases[0].score_errors == {"no_pii": "KeyError: 'text'"}


HASH = "sha256:" + "ab" * 32


def test_judge_definition() -> None:
    judge = {
        "provider": "anthropic",
        "model": "claude-sonnet-5-5",
        "temperature": 0,
        "max_tokens": 1024,
        "mode": "replay",
        "rubric_hash": HASH,
        "prompt_version": 1,
    }
    definition = {
        "kind": "builtin.judge",
        "type": "ordinal",
        "direction": "higher_is_better",
        "critical": False,
        "judge": judge,
    }
    run = load_example("run.v1.json") | {"metrics": {"helpfulness": definition}}

    artifact = RunArtifact.model_validate(run)

    stored = artifact.metrics["helpfulness"].judge
    assert stored is not None
    assert stored.model_dump() == judge


def test_score_detail_is_kept(run: dict[str, Any]) -> None:
    detail = {
        "rationale": "ok",
        "judge": {
            "request_hash": HASH,
            "model": "claude-sonnet-5-5",
            "source": "replay",
            "input_tokens": 812,
            "output_tokens": 64,
        },
    }
    run["cases"][1]["score_details"] = {"helpfulness": detail}

    artifact = RunArtifact.model_validate(run)

    assert artifact.cases[1].score_details["helpfulness"].model_dump() == detail


def test_run_written_before_the_judge_is_still_valid() -> None:
    data = json.loads((FIXTURES_DIR / "run" / "v0.4.0" / "run.json").read_text(encoding="utf-8"))

    artifact = RunArtifact.model_validate(data)

    assert all(definition.judge is None for definition in artifact.metrics.values())
    assert all(result.score_details == {} for result in artifact.cases)


def test_unknown_judge_source(run: dict[str, Any]) -> None:
    run["cases"][0]["score_details"]["patch_quality"]["judge"]["source"] = "cache"

    with pytest.raises(ValidationError) as excinfo:
        RunArtifact.model_validate(run)

    assert any(loc.endswith("judge.source") for loc in error_locations(excinfo))


def test_run_without_baseline_fields_is_valid(run: dict[str, Any]) -> None:
    artifact = RunArtifact.model_validate(run)

    assert artifact.baseline_run_id is None
    assert all(case.baseline_trace_ref is None for case in artifact.cases)


def test_baseline_fields_round_trip(run: dict[str, Any]) -> None:
    run["baseline_run_id"] = run["run_id"]
    run["cases"][0]["baseline_trace_ref"] = {"system": "chronicle", "id": "task-1"}

    artifact = RunArtifact.model_validate(run)

    assert artifact.cases[0].baseline_trace_ref is not None
    assert RunArtifact.model_validate_json(artifact.model_dump_json()) == artifact


@pytest.mark.parametrize(
    ("path", "value", "location"),
    [
        (["baseline_run_id"], "not-a-ulid", "baseline_run_id"),
        (
            ["cases", 0, "baseline_trace_ref"],
            {"system": "chronicle"},
            "cases.0.baseline_trace_ref.id",
        ),
    ],
)
def test_malformed_baseline_fields_are_pointed_at(
    run: dict[str, Any], path: list[str | int], value: object, location: str
) -> None:
    target: Any = run
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(ValidationError) as excinfo:
        RunArtifact.model_validate(run)

    assert error_locations(excinfo) == [location]


def test_run_written_before_the_cache_is_still_valid() -> None:
    data = json.loads((FIXTURES_DIR / "run" / "v0.7.0" / "run.json").read_text(encoding="utf-8"))

    artifact = RunArtifact.model_validate(data)

    assert all(result.cached is False for result in artifact.cases)


def test_cached_round_trips(run: dict[str, Any]) -> None:
    run["cases"][0]["cached"] = True

    artifact = RunArtifact.model_validate(run)

    assert artifact.cases[0].cached is True
    assert RunArtifact.model_validate_json(artifact.model_dump_json()) == artifact


def test_cached_must_be_a_boolean(run: dict[str, Any]) -> None:
    run["cases"][0]["cached"] = "yes"

    with pytest.raises(ValidationError) as excinfo:
        RunArtifact.model_validate(run)

    assert error_locations(excinfo) == ["cases.0.cached"]
