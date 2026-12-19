"""`magistrate rescore`, on suites written to `tmp_path` with shell agents."""

import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import RunArtifact
from tests.datasets.helpers import write, write_jsonl
from tests.test_cli import plain

runner = CliRunner()

AGENT = """
import json, sys
request = json.load(sys.stdin)
print(json.dumps({"output": "echo " + request["case"]["id"]}))
"""

EXACT = "{name: exact, kind: builtin.exact_match}"
CONTAINS = "{name: has_echo, kind: builtin.contains, value: echo}"


def make_suite(root: Path, *, metrics: str = EXACT, target: str | None = None) -> Path:
    write(root / "agent.py", AGENT)
    write_jsonl(
        root / "cases.jsonl",
        [{"id": name, "input": {"q": name}, "expected": f"echo {name}"} for name in ("a", "b")],
    )
    command = target or f"[{json.dumps(sys.executable)}, agent.py]"
    return write(
        root / "magistrate.yaml",
        "suite: demo\n"
        f"target: {{kind: shell, command: {command}}}\n"
        "dataset: {path: cases.jsonl}\n"
        f"metrics: [{metrics}]\n",
    )


def record(config: Path, out: Path) -> RunArtifact:
    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])
    assert result.exit_code == 0, result.output
    return RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))


def test_rescore_completed(tmp_path: Path) -> None:
    config = make_suite(tmp_path, metrics=f"{EXACT}, {CONTAINS}")
    source = record(config, tmp_path / "source.json")
    out = tmp_path / "out" / "rescored.json"

    result = runner.invoke(
        app,
        ["rescore", str(tmp_path / "source.json"), "-c", str(config), "--metrics", "exact",
         "-o", str(out)],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    derived = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert derived.derived_from == source.run_id
    assert f"run_id        {derived.run_id}" in result.stdout
    assert "exact" in result.stdout


def test_json_summary_with_comma_and_repeated_metrics(tmp_path: Path) -> None:
    config = make_suite(tmp_path, metrics=f"{EXACT}, {CONTAINS}")
    source = record(config, tmp_path / "source.json")

    result = runner.invoke(
        app,
        ["rescore", source.run_id, "-c", str(config), "--metrics", "exact,has_echo",
         "-o", str(tmp_path / "r.json"), "--json"],
        env={},
    )  # fmt: skip

    # the run_id is not under .magistrate/runs, so it is not found
    assert result.exit_code == 1
    result = runner.invoke(
        app,
        ["rescore", str(tmp_path / "source.json"), "-c", str(config), "--metrics", "exact",
         "--metrics", "has_echo", "-o", str(tmp_path / "r.json"), "--json"],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert set(summary) == {"run_id", "run_path", "derived_from", "results", "rescored", "metrics"}
    assert summary["rescored"] == ["exact", "has_echo"]
    assert summary["derived_from"] == source.run_id
    assert summary["results"] == 2


def test_unknown_metric_is_a_usage_error(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    record(config, tmp_path / "source.json")
    out = tmp_path / "r.json"

    result = runner.invoke(
        app,
        ["rescore", str(tmp_path / "source.json"), "-c", str(config), "--metrics", "nao_existe",
         "-o", str(out)],
    )  # fmt: skip

    assert result.exit_code == 2
    assert "exact" in result.stderr
    assert not out.exists()


def test_changed_dataset(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    record(config, tmp_path / "source.json")
    write_jsonl(tmp_path / "cases.jsonl", [{"id": "a", "input": {"q": "a"}, "expected": "x"}])
    out = tmp_path / "r.json"

    result = runner.invoke(
        app, ["rescore", str(tmp_path / "source.json"), "-c", str(config), "-o", str(out)]
    )

    assert result.exit_code == 1
    assert "--tag" in plain(result.stderr)
    assert not out.exists()


def test_out_exists(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    record(config, tmp_path / "source.json")
    out = write(tmp_path / "r.json", "keep")

    result = runner.invoke(
        app, ["rescore", str(tmp_path / "source.json"), "-c", str(config), "-o", str(out)]
    )

    assert result.exit_code == 1
    assert out.read_text(encoding="utf-8") == "keep"


def test_run_not_found(tmp_path: Path) -> None:
    config = make_suite(tmp_path)

    result = runner.invoke(app, ["rescore", str(tmp_path / "nope.json"), "-c", str(config)])

    assert result.exit_code == 1
    assert "no run found" in result.stderr


def test_the_target_is_never_called(tmp_path: Path) -> None:
    recorded = make_suite(tmp_path / "recorded")
    source = tmp_path / "source.json"
    record(recorded, source)
    marker = tmp_path / "marker.txt"
    write(
        tmp_path / "recorded" / "touch.py",
        f"import pathlib, sys\npathlib.Path({str(marker)!r}).write_text('called')\nsys.exit(1)\n",
    )
    config = make_suite(
        tmp_path / "recorded",
        metrics=f"{EXACT}, {CONTAINS}",
        target=f"[{json.dumps(sys.executable)}, touch.py]",
    )
    out = tmp_path / "r.json"

    result = runner.invoke(
        app, ["rescore", str(source), "-c", str(config), "--metrics", "has_echo", "-o", str(out)]
    )

    assert result.exit_code == 0, result.output
    derived = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert derived.aggregates["has_echo"].mean == 1
    assert not marker.exists()


def test_empty_metrics_is_a_usage_error(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    record(config, tmp_path / "source.json")
    out = tmp_path / "r.json"

    result = runner.invoke(
        app, ["rescore", str(tmp_path / "source.json"), "-c", str(config), "--metrics", ",",
              "-o", str(out)],
    )  # fmt: skip

    assert result.exit_code == 2
    assert "--metrics" in result.stderr
    assert not out.exists()


def test_warnings_only_for_rescored_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.metrics.helpers import entry_point

    plugin = entry_point("acme.picky", "tests.metrics.plugins:picky", "acme-metrics")
    monkeypatch.setattr("magistrate.metrics.registry._default_entry_points", lambda: [plugin])
    config = make_suite(tmp_path, metrics=f"{EXACT}, {{name: picky, kind: acme.picky}}")
    recorded = runner.invoke(app, ["run", "-c", str(config), "-o", str(tmp_path / "source.json")])
    assert "metric picky" in recorded.stderr

    result = runner.invoke(
        app, ["rescore", str(tmp_path / "source.json"), "-c", str(config), "--metrics", "exact",
              "-o", str(tmp_path / "r.json")],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    assert "metric picky" not in result.stderr


def test_interrupted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = make_suite(tmp_path)
    record(config, tmp_path / "source.json")

    async def interrupted(*_: object, **__: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("magistrate.cli_rescore.rescore_run", interrupted)
    out = tmp_path / "r.json"
    result = runner.invoke(
        app, ["rescore", str(tmp_path / "source.json"), "-c", str(config), "-o", str(out)]
    )

    assert result.exit_code == 130
    assert "interrupted" in result.stderr
    assert not out.exists()


TRACING_AGENT = """
import json, sys
request = json.load(sys.stdin)
case = request["case"]["id"]
print(json.dumps({"output": "echo " + case, "trace_ref": {"system": "chronicle", "id": case}}))
"""
JUDGE = (
    "{name: trajectory_quality, kind: builtin.judge, rubric: rubric.yaml,"
    " judge: {provider: anthropic, model: claude-sonnet-5-5, mode: fake}}"
)


def make_trajectory_suite(root: Path, resolvers: str) -> Path:
    config = make_suite(root, metrics=f"{EXACT}, {JUDGE}")
    write(root / "agent.py", TRACING_AGENT)
    write(
        root / "rubric.yaml",
        "criteria: Did the agent take a sensible path?\n"
        "scale: {min: 1, max: 5}\ninclude_trajectory: true\n",
    )
    for name in ("a", "b"):
        write(
            root / "traces" / f"{name}.json",
            json.dumps(
                {
                    "trace_ref": {"system": "chronicle", "id": name},
                    "steps": [{"kind": "tool_call", "name": "run_tests"}],
                }
            ),
        )
    text = config.read_text(encoding="utf-8")
    config.write_text(text + f"trace_resolvers: {resolvers}\n", encoding="utf-8")
    return config


def test_rescore_judges_trajectories_without_running_the_target(tmp_path: Path) -> None:
    good = "{chronicle: {kind: builtin.directory, params: {path: traces}}}"
    config = make_trajectory_suite(tmp_path, good)
    source = record_exact_only(config, tmp_path)
    (tmp_path / "agent.py").write_text("raise SystemExit('the target must not run')")
    out = tmp_path / "rescored.json"

    result = runner.invoke(
        app,
        ["rescore", str(source), "-c", str(config), "--metrics", "trajectory_quality",
         "-o", str(out)],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    derived = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert [case.scores["trajectory_quality"] is not None for case in derived.cases] == [True, True]


def record_exact_only(config: Path, root: Path) -> Path:
    text = config.read_text(encoding="utf-8")
    only_exact = text.replace(f", {JUDGE}", "").replace("trace_resolvers:", "# trace_resolvers:")
    plain_config = root / "exact.yaml"
    plain_config.write_text(only_exact, encoding="utf-8")
    record(plain_config, root / "source.json")
    return root / "source.json"


def test_rescore_with_a_misconfigured_resolver_exits_1(tmp_path: Path) -> None:
    good = "{chronicle: {kind: builtin.directory, params: {path: traces}}}"
    config = make_trajectory_suite(tmp_path, good)
    source = record_exact_only(config, tmp_path)
    broken = make_trajectory_suite(tmp_path, "{chronicle: {kind: builtin.directory}}")
    out = tmp_path / "rescored.json"

    result = runner.invoke(
        app,
        ["rescore", str(source), "-c", str(broken), "--metrics", "trajectory_quality",
         "-o", str(out)],
    )  # fmt: skip

    assert result.exit_code == 1
    assert "trace_resolvers.chronicle.params.path" in plain(result.output)
    assert not out.exists()
