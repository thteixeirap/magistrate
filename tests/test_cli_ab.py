"""`magistrate ab` and `magistrate estimate` (spec cli)."""

import json
from pathlib import Path

import numpy as np
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate.cli_ab import parse_variant
from magistrate_contracts import RunArtifact
from tests.datasets.helpers import write
from tests.stats.runs import definition, make_run
from tests.test_cli import plain
from tests.test_cli_compare import save

runner = CliRunner()


def run_id(index: int) -> str:
    return f"01M8EM30PKJ6Q6ADRG6YM7K9{index:02d}"


def artifact(index: int, shift: float, *, suite: str = "demo", n: int = 30) -> RunArtifact:
    base = np.random.default_rng(1).normal(0.5, 0.05, n)
    metrics = {
        "quality": definition(critical=True),
        "cost": definition("continuous", "lower_is_better"),
    }
    scores = {
        f"c{i:02}": {"quality": [float(base[i] + shift)], "cost": [float(1 + i / 100)]}
        for i in range(n)
    }
    return make_run(run_id(index), scores, metrics=metrics, suite=suite)


def three(tmp_path: Path) -> list[str]:
    return [
        f"{label}={save(tmp_path / f'{label}.json', artifact(i, shift))}"
        for i, (label, shift) in enumerate((("a", 0.0), ("b", 0.1), ("c", 0.25)), start=1)
    ]


def test_parse_variant() -> None:
    assert parse_variant("v2=runs/x.json") == ("v2", "runs/x.json")
    assert parse_variant("runs/a=b/run.json") == (None, "runs/a=b/run.json")
    assert parse_variant("01M8EM30PKJ6Q6ADRG6YM7K900") == (None, "01M8EM30PKJ6Q6ADRG6YM7K900")
    assert parse_variant("=x") == (None, "=x")


def test_three_variants_table(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ab", *three(tmp_path)])

    assert result.exit_code == 0, result.output
    lines = plain(result.output).splitlines()
    assert lines[0] == "suite   demo"
    for pair in ("b vs a", "c vs a", "c vs b"):
        assert any(line.strip().startswith(pair) for line in lines)
    assert "decision metric: quality" in lines
    assert "winner: c" in lines
    assert "* critical metric" in lines


def test_json_output(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ab", *three(tmp_path), "--json", "--metric", "quality"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert [v["label"] for v in data["variants"]] == ["a", "b", "c"]
    assert data["stats"]["seed"] == 0
    assert data["decision_metric"] == "quality"
    assert data["winner"] == {"label": "c", "best": "c", "not_behind": ["c"]}
    quality = next(m for m in data["metrics"] if m["name"] == "quality")
    assert [(p["head"], p["base"]) for p in quality["pairs"]] == [
        ("b", "a"),
        ("c", "a"),
        ("c", "b"),
    ]
    for key in ("delta", "ci", "p_value", "p_holm", "verdict", "mde"):
        assert key in quality["pairs"][0]
    assert set(quality["pairs"][0]["ci"]) == {"low", "high", "level"}


def test_unlabelled_variants_use_the_run_id(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.1))

    result = runner.invoke(app, ["ab", str(a), str(b), "--json"])

    assert [v["label"] for v in json.loads(result.stdout)["variants"]] == [run_id(1), run_id(2)]


def test_a_single_variant_is_a_usage_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ab", three(tmp_path)[0]])

    assert result.exit_code == 2


def test_different_suites_fail(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.0, suite="other"))

    result = runner.invoke(app, ["ab", str(a), str(b)])

    assert result.exit_code == 1
    assert "different suites" in result.output


def test_repeated_label_run_and_unknown_metric_fail(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.0))

    label = runner.invoke(app, ["ab", f"v2={a}", f"v2={b}"])
    same = runner.invoke(app, ["ab", str(a), str(a)])
    metric = runner.invoke(app, ["ab", str(a), str(b), "--metric", "nope"])
    missing = runner.invoke(app, ["ab", str(a), str(tmp_path / "missing.json")])

    assert [r.exit_code for r in (label, same, metric, missing)] == [1, 1, 1, 1]
    assert "'v2'" in label.output
    assert "more than once" in same.output
    assert "'nope'" in metric.output


def test_invalid_config_fails(tmp_path: Path) -> None:
    config = write(tmp_path / "bad.yaml", "not: [a, suite")
    runs = three(tmp_path)

    assert runner.invoke(app, ["ab", *runs, "-c", str(config)]).exit_code == 1


def test_estimate_from_two_runs(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.1))

    result = runner.invoke(app, ["estimate", str(a), str(b), "--effect", "0.05"])

    assert result.exit_code == 0, result.output
    text = plain(result.output)
    assert "[paired, paired t]" in text
    assert "required n:" in text
    assert "power curve:" in text
    assert "one run of" in text


def test_estimate_json(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.1))

    result = runner.invoke(
        app,
        [
            "estimate",
            str(a),
            str(b),
            "--effect",
            "0.05",
            "--metric",
            "quality",
            "--variants",
            "4",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert (data["effect"], data["power"], data["variants"]) == (0.05, 0.8, 4)
    assert abs(data["confidence"] - (1 - 0.05 / 6)) < 1e-12
    [quality] = data["metrics"]
    assert quality["source"] == "paired"
    assert quality["required_n"] >= 2
    assert quality["curve"][0]["n"] <= quality["curve"][-1]["n"]


def test_estimate_usage_errors(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))

    assert runner.invoke(app, ["estimate", str(a)]).exit_code == 2
    assert runner.invoke(app, ["estimate", str(a), "--effect", "0"]).exit_code == 2
    assert (
        runner.invoke(app, ["estimate", str(a), "--effect", "0.1", "--power", "1"]).exit_code == 2
    )
    assert (
        runner.invoke(app, ["estimate", str(a), "--effect", "0.1", "--power", "0"]).exit_code == 2
    )
    assert (
        runner.invoke(app, ["estimate", str(a), "--effect", "0.1", "--variants", "1"]).exit_code
        == 2
    )


def test_estimate_data_errors(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    other = save(tmp_path / "o.json", artifact(2, 0.0, suite="other"))

    unknown = runner.invoke(app, ["estimate", str(a), "--effect", "0.1", "--metric", "nope"])
    suites = runner.invoke(app, ["estimate", str(a), str(other), "--effect", "0.1"])
    missing = runner.invoke(app, ["estimate", str(tmp_path / "x.json"), "--effect", "0.1"])

    assert [r.exit_code for r in (unknown, suites, missing)] == [1, 1, 1]


def test_estimate_takes_the_effect_from_the_config(tmp_path: Path) -> None:
    a = save(tmp_path / "a.json", artifact(1, 0.0))
    b = save(tmp_path / "b.json", artifact(2, 0.1))
    write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}}\n')
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\n"
        "target: {kind: shell, command: [agent]}\n"
        "dataset: {path: cases.jsonl}\n"
        "metrics: [{name: m, kind: builtin.no_error}]\n"
        "stats: {min_effect: 0.05}\n",
    )

    result = runner.invoke(app, ["estimate", str(a), str(b), "-c", str(config)])

    assert result.exit_code == 0, result.output
    assert "effect   0.05" in plain(result.output)
