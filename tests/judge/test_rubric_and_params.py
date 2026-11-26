"""Rubric loading and judge parameters (llm-judge D3, D4; spec "Rubrica", "Juiz fixado")."""

from pathlib import Path

import pytest

from magistrate.judge.rubric import load_rubric
from magistrate.metrics.base import MetricParamError
from magistrate.metrics.resolve import MetricConfigError
from tests.judge.helpers import RUBRIC_YAML, judge_metric, resolve_in, write_rubric


def problems(root: Path, *metrics: dict[str, object]) -> list[str]:
    with pytest.raises(MetricConfigError) as excinfo:
        resolve_in(root, *metrics)
    return [str(issue) for issue in excinfo.value.issues]


def test_rubric_loads_with_hash(tmp_path: Path) -> None:
    loaded = load_rubric(tmp_path, write_rubric(tmp_path))

    assert loaded.rubric.scale.max == 5
    assert loaded.hash.startswith("sha256:")
    assert len(loaded.hash) == len("sha256:") + 64


def test_reformatted_yaml_keeps_the_hash(tmp_path: Path) -> None:
    first = load_rubric(tmp_path, write_rubric(tmp_path))
    reformatted = "# a comment\n" + RUBRIC_YAML.replace("{min: 1, max: 5}", "\n  min: 1\n  max: 5")
    second = load_rubric(tmp_path, write_rubric(tmp_path, reformatted, "other.yaml"))

    assert first.hash == second.hash


def test_changed_criteria_changes_the_hash(tmp_path: Path) -> None:
    first = load_rubric(tmp_path, write_rubric(tmp_path))
    changed = RUBRIC_YAML.replace("right tool", "best tool")
    second = load_rubric(tmp_path, write_rubric(tmp_path, changed, "other.yaml"))

    assert first.hash != second.hash


def test_missing_rubric(tmp_path: Path) -> None:
    [problem] = problems(tmp_path, judge_metric())

    assert "metrics[0].rubric" in problem
    assert "'quality'" in problem
    assert "not found" in problem


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("criteria: x\nscale: {min: 5, max: 1}\n", "scale: scale min (5) must be less than max"),
        (
            "criteria: x\nscale: {min: 1, max: 5}\nanchors: [{score: 7, description: x}]\n",
            "anchors [7] are outside the scale 1..5",
        ),
        ("criteria: x\nscale: {min: 1, max: 5}\ncriterias: y\n", "criterias: Extra inputs"),
        ("criteria: [unclosed\n", "rubric.yaml:"),
    ],
)
def test_invalid_rubric_is_located(tmp_path: Path, text: str, fragment: str) -> None:
    write_rubric(tmp_path, text)

    [problem] = problems(tmp_path, judge_metric())

    assert "metrics[0].rubric" in problem
    assert "rubric.yaml" in problem
    assert fragment in problem


def test_rubric_outside_the_config_directory(tmp_path: Path) -> None:
    root = tmp_path / "suite"
    root.mkdir()
    write_rubric(tmp_path)

    [problem] = problems(root, judge_metric(rubric="../rubric.yaml"))

    assert "outside the config directory" in problem


def test_rubric_must_be_yaml_or_json(tmp_path: Path) -> None:
    (tmp_path / "rubric.txt").write_text("x", encoding="utf-8")

    [problem] = problems(tmp_path, judge_metric(rubric="rubric.txt"))

    assert "must be a .yaml, .yml or .json file" in problem


def test_json_rubric(tmp_path: Path) -> None:
    (tmp_path / "rubric.json").write_text(
        '{"criteria": "x", "scale": {"min": 0, "max": 1}}', encoding="utf-8"
    )

    assert load_rubric(tmp_path, "rubric.json").rubric.scale.min == 0


def test_moving_model_alias_is_refused(tmp_path: Path) -> None:
    write_rubric(tmp_path)

    [problem] = problems(tmp_path, judge_metric(judge={"model": "claude-sonnet-latest"}))

    assert "metrics[0].judge.model" in problem
    assert "moving alias" in problem


def test_unknown_judge_parameter(tmp_path: Path) -> None:
    write_rubric(tmp_path)

    [problem] = problems(tmp_path, judge_metric(judge={"temprature": 0}))

    assert "metrics[0].judge.temprature: metric 'quality': unknown parameter" in problem


def test_provider_and_model_are_required(tmp_path: Path) -> None:
    write_rubric(tmp_path)
    metric = judge_metric()
    metric["judge"] = {"mode": "fake"}

    found = problems(tmp_path, metric)

    assert any("judge.provider" in problem for problem in found)
    assert any("judge.model" in problem for problem in found)


def test_unknown_provider(tmp_path: Path) -> None:
    write_rubric(tmp_path)

    [problem] = problems(tmp_path, judge_metric(judge={"provider": "acme", "model": "m1"}))

    assert "metrics[0].judge.provider" in problem
    assert "available: anthropic" in problem


def test_binary_needs_a_zero_to_one_scale(tmp_path: Path) -> None:
    write_rubric(tmp_path)

    [problem] = problems(tmp_path, judge_metric(type="binary", judge={"mode": "fake"}))

    assert "metrics[0].type" in problem
    assert "needs a rubric scale of 0..1" in problem
    assert "1..5" in problem


def test_binary_with_a_zero_to_one_scale(tmp_path: Path) -> None:
    write_rubric(tmp_path, "criteria: no PII?\nscale: {min: 0, max: 1}\n")

    [metric] = resolve_in(tmp_path, judge_metric(type="binary", judge={"mode": "fake"}))

    assert metric.definition.type == "binary"


def test_defaults_of_the_judge(tmp_path: Path) -> None:
    write_rubric(tmp_path)

    [metric] = resolve_in(tmp_path, judge_metric(judge={"mode": "fake"}))

    assert metric.definition.type == "ordinal"
    assert metric.definition.direction == "higher_is_better"
    judge = metric.definition.judge
    assert judge is not None
    assert (judge.temperature, judge.max_tokens, judge.mode) == (0, 1024, "fake")
    assert judge.rubric_hash == load_rubric(tmp_path.resolve(), "rubric.yaml").hash


def test_load_rubric_error_type(tmp_path: Path) -> None:
    with pytest.raises(MetricParamError) as excinfo:
        load_rubric(tmp_path, "missing.yaml")

    assert excinfo.value.param == "rubric"
