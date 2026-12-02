"""`magistrate compare` (spec cli, "Comparação de runs pela CLI")."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import ExecutionMode, MetricDefinition, RunArtifact, TraceRef
from tests.datasets.helpers import write
from tests.stats.runs import OTHER_HASH, definition, make_run
from tests.test_cli import plain

runner = CliRunner()

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "simple-agent"
BASE_ID = "01M8EM30PKJ6Q6ADRG6YM7K93F"
HEAD_ID = "01M8EM31Q91XSQ9NGZPGQ48JPX"


def save(path: Path, artifact: RunArtifact) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(artifact.model_dump_json(), encoding="utf-8")
    return path


def runs(tmp_path: Path) -> tuple[Path, Path]:
    metrics = {
        "success": definition("binary", critical=True),
        "latency": definition("continuous", "lower_is_better"),
    }
    base_scores = {f"c{i:02}": {"success": [1.0], "latency": [1.0 + i / 100]} for i in range(30)}
    head_scores = {
        f"c{i:02}": {"success": [0.0 if i < 12 else 1.0], "latency": [1.5 + i / 100]}
        for i in range(30)
    }
    return (
        save(tmp_path / "base.json", make_run(BASE_ID, base_scores, metrics=metrics)),
        save(tmp_path / "head.json", make_run(HEAD_ID, head_scores, metrics=metrics)),
    )


def test_table_has_a_verdict_per_metric(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head)])

    assert result.exit_code == 0, result.output
    lines = plain(result.output).splitlines()
    assert lines[:3] == ["suite   demo", f"base    {BASE_ID}", f"head    {HEAD_ID}"]
    success = next(line for line in lines if line.startswith("success *"))
    latency = next(line for line in lines if line.startswith("latency"))
    assert "regressed" in success.split()
    assert success.endswith("mcnemar")
    assert "regressed" in latency
    assert "paired_bootstrap" in latency
    assert "* critical metric" in lines


def test_json_output(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["stats"] == {
        "method": "auto",
        "confidence": 0.95,
        "resamples": 10000,
        "min_effect": 0,
        "seed": 0,
    }
    success, latency = data["metrics"]
    assert success["verdict"] == "regressed"
    assert success["counts"] == {"both": 18, "base_only": 12, "head_only": 0, "neither": 0}
    assert success["delta"] == pytest.approx(-0.4)
    for key in ("name", "verdict", "method", "n", "delta", "ci", "mde", "required_n"):
        assert key in latency
    assert latency["ci"]["level"] == 0.95


def test_json_is_reproducible_byte_for_byte(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    first = runner.invoke(app, ["compare", str(base), str(head), "--json"])
    second = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    assert first.stdout == second.stdout


def test_stats_from_the_config(tmp_path: Path) -> None:
    base, head = runs(tmp_path)
    write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}}\n')
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\n"
        "target: {kind: shell, command: [agent]}\n"
        "dataset: {path: cases.jsonl}\n"
        "metrics: [{name: success, kind: builtin.no_error}]\n"
        "stats: {min_effect: 0.6, seed: 7, confidence: 0.9}\n",
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["stats"]["seed"] == 7
    success = data["metrics"][0]
    assert success["verdict"] == "inconclusive"
    assert success["ci"]["level"] == 0.9
    assert success["required_n"] is not None


def test_inconclusive_line_shows_mde_and_required_n(tmp_path: Path) -> None:
    scores = {f"c{i}": {"m": [0.1 * (i % 7)]} for i in range(10)}
    noisy = {f"c{i}": {"m": [0.1 * ((i * 3) % 7)]} for i in range(10)}
    base = save(tmp_path / "a.json", make_run(BASE_ID, scores))
    head = save(tmp_path / "b.json", make_run(HEAD_ID, noisy))
    write(tmp_path / "cases.jsonl", '{"id": "a", "input": {}}\n')
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\ntarget: {kind: shell, command: [agent]}\ndataset: {path: cases.jsonl}\n"
        "metrics: [{name: m, kind: builtin.no_error}]\nstats: {min_effect: 0.05}\n",
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config)])

    assert result.exit_code == 0, result.output
    [line] = [line for line in plain(result.output).splitlines() if line.startswith("m: ")]
    assert line.startswith("m: inconclusive; detectable with n=10: ")
    assert "cases would detect 0.05" in line


def test_problems_and_notes_are_listed(tmp_path: Path) -> None:
    base = save(tmp_path / "a.json", make_run(BASE_ID, {"A": {"m": [1.0]}, "X": {"m": [1.0]}}))
    head = save(
        tmp_path / "b.json",
        make_run(
            HEAD_ID,
            {"A": {"m": [1.0], "new": [0.5]}, "B": {"m": [0.0], "new": [0.5]}},
            dataset_hash=OTHER_HASH,
        ),
    )

    result = runner.invoke(app, ["compare", str(base), str(head)])

    output = plain(result.output)
    assert result.exit_code == 0, output
    assert "note    the dataset changed between the runs" in output
    assert "new: not in the base run" in output
    assert "m: 1 case(s) only in base, 1 only in head, left out of the pairing" in output


def test_runs_by_directory_and_run_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base, head = runs(tmp_path)
    monkeypatch.chdir(tmp_path)
    by_id = tmp_path / ".magistrate" / "runs" / BASE_ID / "run.json"
    by_id.parent.mkdir(parents=True)
    by_id.write_bytes(base.read_bytes())
    folder = tmp_path / "head-run"
    folder.mkdir()
    (folder / "run.json").write_bytes(head.read_bytes())

    result = runner.invoke(app, ["compare", BASE_ID, "head-run", "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert (data["base_run_id"], data["head_run_id"]) == (BASE_ID, HEAD_ID)


def test_missing_run(tmp_path: Path) -> None:
    base, _ = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(tmp_path / "nope.json")])

    assert result.exit_code == 1
    assert "no run found at" in plain(result.stderr)


def test_invalid_run_json(tmp_path: Path) -> None:
    base, _ = runs(tmp_path)
    broken = write(tmp_path / "broken.json", '{"run_id": "x"}')

    result = runner.invoke(app, ["compare", str(base), str(broken)])

    assert result.exit_code == 1
    assert "is not a valid run.json" in plain(result.stderr)


def test_invalid_config(tmp_path: Path) -> None:
    base, head = runs(tmp_path)
    config = write(tmp_path / "magistrate.yaml", "suite: demo\n")

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config)])

    assert result.exit_code == 1
    assert "error:" in plain(result.stderr)


def test_different_suites(tmp_path: Path) -> None:
    base = save(tmp_path / "a.json", make_run(BASE_ID, {"A": {"m": [1.0]}}, suite="one"))
    head = save(tmp_path / "b.json", make_run(HEAD_ID, {"A": {"m": [1.0]}}, suite="two"))

    result = runner.invoke(app, ["compare", str(base), str(head)])

    assert result.exit_code == 1
    assert "'one' and 'two'" in plain(result.stderr)


def test_example_suite_run_twice_and_compared(tmp_path: Path) -> None:
    config = str(EXAMPLE / "magistrate.python.yaml")
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    for out in (first, second):
        run = runner.invoke(app, ["run", "-c", config, "-o", str(out), "--json"])
        assert run.exit_code == 0, run.output

    result = runner.invoke(app, ["compare", str(first), str(second), "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    names = [metric["name"] for metric in data["metrics"]]
    assert names == ["tool_correct", "answer_correct", "no_error", "cost", "latency"]
    by_name = {metric["name"]: metric for metric in data["metrics"]}
    assert by_name["tool_correct"]["method"] == "mcnemar"
    assert by_name["tool_correct"]["verdict"] == "inconclusive"
    assert by_name["latency"]["method"] == "paired_bootstrap"
    artifact = RunArtifact.model_validate_json(first.read_bytes())
    assert all(
        aggregate.ci is not None and aggregate.ci.level == 0.95
        for aggregate in artifact.aggregates.values()
    )


def test_config_without_the_dataset_file(tmp_path: Path) -> None:
    """Review regression: --config required the dataset file, which compare never reads."""
    base, head = runs(tmp_path)
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\ntarget: {kind: shell, command: [agent]}\ndataset: {path: missing.jsonl}\n"
        "metrics: [{name: m, kind: builtin.no_error}]\nstats: {seed: 3}\n",
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["stats"]["seed"] == 3


def test_unreadable_run_exits_with_1(tmp_path: Path) -> None:
    """Review regression: an OSError escaped as a traceback."""
    base, _ = runs(tmp_path)
    (tmp_path / "dangling.json").symlink_to(tmp_path / "gone")
    folder = tmp_path / "run-dir"
    folder.mkdir()
    (folder / "run.json").mkdir()  # a directory where the file should be

    result = runner.invoke(app, ["compare", str(base), str(folder / "run.json")])

    assert result.exit_code == 1
    assert "error:" in plain(result.stderr)


def test_p_value_is_not_rounded_to_zero(tmp_path: Path) -> None:
    """Review regression: 6-decimal rounding printed an impossible p of 0."""
    metrics = {"success": definition("binary")}
    base = save(
        tmp_path / "a.json",
        make_run(BASE_ID, {f"c{i}": {"success": [1.0]} for i in range(30)}, metrics=metrics),
    )
    head = save(
        tmp_path / "b.json",
        make_run(HEAD_ID, {f"c{i}": {"success": [0.0]} for i in range(30)}, metrics=metrics),
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    p_value = json.loads(result.stdout)["metrics"][0]["p_value"]
    assert 0 < p_value < 1e-8


def test_header_shows_the_exact_confidence_level(tmp_path: Path) -> None:
    """Review regression: 0.995 was shown as a 100% CI."""
    base, head = runs(tmp_path)
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\ntarget: {kind: shell, command: [agent]}\ndataset: {path: x.jsonl}\n"
        "metrics: [{name: m, kind: builtin.no_error}]\nstats: {confidence: 0.995}\n",
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config)])

    assert "99.5% CI" in plain(result.output)


def test_gate_fails_on_a_critical_regression(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head), "--fail-on-regression"])

    assert result.exit_code == 3
    assert "success *" in plain(result.stdout)
    assert "gate failed: critical metric regressed: success" in plain(result.stderr)


def test_without_the_gate_a_regression_exits_with_zero(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head)])

    assert result.exit_code == 0
    assert "gate failed" not in result.stderr


def test_gate_ignores_non_critical_regressions(tmp_path: Path) -> None:
    metrics = {"latency": definition("continuous", "lower_is_better")}
    base_scores = {f"c{i:02}": {"latency": [1.0 + i / 100]} for i in range(30)}
    head_scores = {f"c{i:02}": {"latency": [2.0 + i / 100]} for i in range(30)}
    base = save(tmp_path / "base.json", make_run(BASE_ID, base_scores, metrics=metrics))
    head = save(tmp_path / "head.json", make_run(HEAD_ID, head_scores, metrics=metrics))

    result = runner.invoke(app, ["compare", str(base), str(head), "--fail-on-regression", "--json"])

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["metrics"][0]["verdict"] == "regressed"
    assert data["critical_regressions"] == []


def test_json_lists_the_critical_regressions(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head), "--json", "--fail-on-regression"])

    assert result.exit_code == 3
    assert json.loads(result.stdout)["critical_regressions"] == ["success"]


def gate_runs(
    tmp_path: Path,
    base_metrics: dict[str, MetricDefinition],
    head_metrics: dict[str, MetricDefinition],
) -> tuple[Path, Path]:
    base_scores = {f"c{i:02}": {name: [1.0] for name in base_metrics} for i in range(30)}
    head_scores = {
        f"c{i:02}": {name: [0.0 if i < 12 else 1.0] for name in head_metrics} for i in range(30)
    }
    return (
        save(tmp_path / "b.json", make_run(BASE_ID, base_scores, metrics=base_metrics)),
        save(tmp_path / "h.json", make_run(HEAD_ID, head_scores, metrics=head_metrics)),
    )


def test_critical_in_the_base_still_gates_when_the_head_drops_the_flag(tmp_path: Path) -> None:
    base, head = gate_runs(
        tmp_path,
        {"success": definition("binary", critical=True)},
        {"success": definition("binary", critical=False)},
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "--json", "--fail-on-regression"])

    assert result.exit_code == 3
    assert json.loads(result.stdout)["critical_regressions"] == ["success"]


def test_critical_metric_missing_from_the_head_fails_the_gate(tmp_path: Path) -> None:
    base, head = gate_runs(
        tmp_path,
        {"success": definition("binary", critical=True)},
        {"renamed": definition("binary")},
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "--json", "--fail-on-regression"])

    assert result.exit_code == 3
    data = json.loads(result.stdout)
    assert data["critical_regressions"] == []
    assert data["critical_uncompared"] == ["success"]
    assert "gate failed: critical metric not compared: success" in plain(result.stderr)


def test_new_critical_metric_in_the_head_does_not_fail_the_gate(tmp_path: Path) -> None:
    base, head = gate_runs(
        tmp_path,
        {"other": definition("binary")},
        {"other": definition("binary"), "fresh": definition("binary", critical=True)},
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "--json", "--fail-on-regression"])

    data = json.loads(result.stdout)
    assert data["critical_uncompared"] == []
    assert result.exit_code == 0, result.output


def test_different_modes_are_warned_about(tmp_path: Path) -> None:
    base, head = runs(tmp_path)
    replay = RunArtifact.model_validate_json(base.read_text(encoding="utf-8"))
    save(base, replay.model_copy(update={"mode": ExecutionMode.REPLAY}))

    result = runner.invoke(app, ["compare", str(base), str(head)])

    assert result.exit_code == 0, result.output
    assert "different execution modes (base replay, head live)" in plain(result.stderr)


def test_same_mode_is_not_warned_about(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    result = runner.invoke(app, ["compare", str(base), str(head)])

    assert "execution modes" not in plain(result.stderr)


def hybrid_runs(tmp_path: Path, *, baseline_run_id: str | None) -> tuple[Path, Path]:
    base, head = runs(tmp_path)
    head_run = RunArtifact.model_validate_json(head.read_text(encoding="utf-8"))
    trace = TraceRef(system="chronicle", id="t")
    cases = [
        case.model_copy(update={"baseline_trace_ref": trace if i < 20 else None})
        for i, case in enumerate(head_run.cases)
    ]
    save(
        head,
        head_run.model_copy(
            update={
                "mode": ExecutionMode.HYBRID,
                "baseline_run_id": baseline_run_id,
                "cases": cases,
            }
        ),
    )
    return base, head


def test_hybrid_head_against_the_base_is_marked(tmp_path: Path) -> None:
    base, head = hybrid_runs(tmp_path, baseline_run_id=BASE_ID)

    table = runner.invoke(app, ["compare", str(base), str(head)])
    as_json = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    assert table.exit_code == 0, table.output
    assert "hybrid comparison" in plain(table.stdout)
    assert "20 of 30 head pairs had a baseline trace" in plain(table.stdout)
    assert "execution modes" not in plain(table.stderr)
    data = json.loads(as_json.stdout)
    assert data["hybrid"] is True
    assert data["head_baseline_run_id"] == BASE_ID


def test_hybrid_head_against_another_run_is_warned_about(tmp_path: Path) -> None:
    other = "01M8EM32Q91XSQ9NGZPGQ48JPX"
    base, head = hybrid_runs(tmp_path, baseline_run_id=other)

    result = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    assert f"head ran in hybrid against run {other}, not against base {BASE_ID}" in plain(
        result.stderr
    )
    data = json.loads(result.stdout)
    assert data["hybrid"] is False


def test_live_runs_have_no_hybrid_marker_in_json(tmp_path: Path) -> None:
    base, head = runs(tmp_path)

    data = json.loads(runner.invoke(app, ["compare", str(base), str(head), "--json"]).stdout)

    assert data["hybrid"] is False
    assert data["head_baseline_run_id"] is None


def test_hybrid_head_without_any_trace_is_not_a_hybrid_comparison(tmp_path: Path) -> None:
    """Review: a hybrid head that reused no trace ran live in all but name."""
    base, head = hybrid_runs(tmp_path, baseline_run_id=BASE_ID)
    head_run = RunArtifact.model_validate_json(head.read_text(encoding="utf-8"))
    cases = [case.model_copy(update={"baseline_trace_ref": None}) for case in head_run.cases]
    save(head, head_run.model_copy(update={"cases": cases}))

    result = runner.invoke(app, ["compare", str(base), str(head), "--json"])

    assert "no head pair received a baseline trace" in plain(result.stderr)
    data = json.loads(result.stdout)
    assert data["hybrid"] is False
    assert data["head_baseline_run_id"] == BASE_ID


def test_other_baseline_is_in_json_and_warned_once(tmp_path: Path) -> None:
    other = "01M8EM32Q91XSQ9NGZPGQ48JPX"
    base, head = hybrid_runs(tmp_path, baseline_run_id=other)

    as_json = runner.invoke(app, ["compare", str(base), str(head), "--json"])
    table = runner.invoke(app, ["compare", str(base), str(head)])

    assert json.loads(as_json.stdout)["head_baseline_run_id"] == other
    assert "not against base" in plain(table.stderr)
    assert "not against base" not in plain(table.stdout)


def test_bad_dataset_sample_does_not_break_compare(tmp_path: Path) -> None:
    base, head = runs(tmp_path)
    config = write(
        tmp_path / "magistrate.yaml",
        "suite: demo\n"
        "target: {kind: shell, command: [agent]}\n"
        "dataset: {path: cases.jsonl, sample: {strategy: stratified, n: 2}}\n"
        "metrics: [{name: success, kind: builtin.no_error}]\n"
        "stats: {seed: 7}\n",
    )

    result = runner.invoke(app, ["compare", str(base), str(head), "-c", str(config), "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["stats"]["seed"] == 7
