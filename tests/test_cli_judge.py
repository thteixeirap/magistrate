"""`magistrate judge pairwise` and `magistrate judge calibrate`, with the judge in `fake` mode."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from magistrate import cli_judge
from magistrate.cli import app
from magistrate.judge import pairwise
from magistrate.judge.metric import JudgeScorer
from tests.datasets.helpers import write, write_jsonl
from tests.test_cli import plain

runner = CliRunner()

AGENT = """
import json, sys
request = json.load(sys.stdin)
print(json.dumps({"output": {"tool": "echo", "args": {"id": request["case"]["id"]}}}))
"""
JUDGE = (
    "{name: quality, kind: builtin.judge, rubric: rubric.yaml, "
    "judge: {provider: anthropic, model: claude-sonnet-5-5, mode: fake}}"
)
EXACT = "{name: exact, kind: builtin.exact_match}"
CASES = ("a", "b", "c", "d", "e", "f")


def make_suite(root: Path, *, script: dict[str, int] | None = None) -> Path:
    write(root / "agent.py", AGENT)
    write(
        root / "rubric.yaml",
        "criteria: Is it right?\nscale: {min: 1, max: 5}\ninclude_expected: true\n",
    )
    write_jsonl(
        root / "cases.jsonl",
        [
            {"id": name, "input": {"q": name}, "expected": {"tool": "echo", "args": {"id": name}}}
            for name in CASES
        ],
    )
    judge = JUDGE
    if script is not None:
        answers = {name: {"score": score} for name, score in script.items()}
        write(root / "script.yaml", json.dumps({"cases": answers}))
        judge = judge.replace("kind: builtin.judge,", "kind: builtin.judge, script: script.yaml,")
    return write(
        root / "magistrate.yaml",
        "suite: demo\n"
        f"target: {{kind: shell, command: [{json.dumps(sys.executable)}, agent.py]}}\n"
        "dataset: {path: cases.jsonl}\n"
        f"metrics: [{EXACT}, {judge}]\n",
    )


def record(config: Path, out: Path) -> Path:
    result = runner.invoke(app, ["run", "-c", str(config), "-o", str(out)])
    assert result.exit_code == 0, result.output
    return out


def two_runs(tmp_path: Path) -> tuple[Path, Path, Path]:
    config = make_suite(tmp_path)
    return config, record(config, tmp_path / "base.json"), record(config, tmp_path / "head.json")


def labels(root: Path, *scores: int, name: str = "labels.json") -> Path:
    items = [
        {
            "id": f"cal-{number:03d}",
            "input": {"q": "x"},
            "output": {"tool": "echo"},
            "expected": {"tool": "echo"},
            "label": score,
        }
        for number, score in enumerate(scores, start=1)
    ]
    path = root / name
    path.write_text(json.dumps({"items": items}), encoding="utf-8")
    return path


# ------------------------------------------------------------------ pairwise


def test_scorer_is_closed_in_the_loop_that_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A live HTTP client is bound to its loop: closing it from a second `asyncio.run` fails.
    config, base, head = two_runs(tmp_path)
    loops: dict[str, asyncio.AbstractEventLoop] = {}
    compare, close = pairwise.compare_runs, JudgeScorer.aclose

    async def spy_compare(*args: object, **kwargs: object) -> object:
        loops["judge"] = asyncio.get_running_loop()
        return await compare(*args, **kwargs)  # type: ignore[arg-type]

    async def spy_close(self: JudgeScorer) -> None:
        loops["close"] = asyncio.get_running_loop()
        await close(self)

    monkeypatch.setattr(cli_judge, "compare_runs", spy_compare)
    monkeypatch.setattr(JudgeScorer, "aclose", spy_close)

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality"],
    )

    assert result.exit_code == 0, result.output
    assert loops["close"] is loops["judge"]


def test_pairwise_summary(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality",
         "--judge-mode", "fake"],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    output = plain(result.stdout)
    for label in ("head wins", "ties", "head losses", "consistency", "preference", "verdict"):
        assert label in output
    assert "6 judged, 0 skipped, 0 errors" in output


def test_pairwise_json_and_out(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)
    out = tmp_path / "result.json"

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality",
         "--json", "--out", str(out)],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert {"verdict", "wins", "ties", "losses", "consistency", "pairs"} <= set(data)
    assert len(data["pairs"]) == 6
    assert data["wins"] + data["ties"] + data["losses"] == 6
    assert json.loads(out.read_text(encoding="utf-8"))["verdict"] == data["verdict"]


def test_pairwise_refuses_an_existing_out_before_judging(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)
    out = tmp_path / "result.json"
    out.write_text("keep", encoding="utf-8")

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality",
         "--out", str(out)],
    )  # fmt: skip

    assert result.exit_code == 1
    assert "already exists" in result.output
    assert out.read_text(encoding="utf-8") == "keep"


def test_pairwise_metric_that_is_not_a_judge_is_a_usage_error(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "exact"],
    )

    assert result.exit_code == 2
    assert "exact" in result.output
    assert "builtin.judge metrics of the config: quality" in plain(result.output)


def test_pairwise_unknown_run(tmp_path: Path) -> None:
    config, base, _ = two_runs(tmp_path)

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), "nope", "-c", str(config), "--metric", "quality"],
    )

    assert result.exit_code == 1
    assert "no run found" in result.output


def test_pairwise_runs_of_different_datasets(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)
    data = json.loads(head.read_text(encoding="utf-8"))
    data["dataset_hash"] = "sha256:" + "1" * 64
    head.chmod(0o644)
    head.write_text(json.dumps(data), encoding="utf-8")

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality"],
    )

    assert result.exit_code == 1
    assert "different datasets" in result.output


def test_pairwise_replay_without_recordings(tmp_path: Path) -> None:
    config, base, head = two_runs(tmp_path)

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", str(config), "--metric", "quality",
         "--judge-mode", "replay"],
    )  # fmt: skip

    assert result.exit_code == 1
    assert "recordings" in result.output


# ------------------------------------------------------------------ calibrate


def test_calibrate_passes_and_fails_on_the_threshold(tmp_path: Path) -> None:
    scores = [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
    judged = [1, 2, 3, 4, 4, 2, 2, 3, 5, 5]  # the judge: weighted kappa 34/37
    config = make_suite(
        tmp_path, script={f"cal-{n:03d}": score for n, score in enumerate(judged, start=1)}
    )
    file = labels(tmp_path, *scores)
    base = ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file)]

    easy = runner.invoke(app, base)
    hard = runner.invoke(app, [*base, "--min-kappa", "1"])

    assert easy.exit_code == 0, easy.output
    assert "passed          yes" in plain(easy.stdout)
    assert "0.9189" in plain(easy.stdout)
    assert hard.exit_code == 1
    output = plain(hard.stdout)
    assert "weighted kappa" in output
    assert "passed          no" in output
    assert "confusion" in output


def test_calibrate_json(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = labels(tmp_path, 1, 2, 3, 4, 5)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file),
         "--json", "--min-kappa", "1"],
    )  # fmt: skip

    assert result.exit_code == 1
    data = json.loads(result.stdout)
    assert data["items"] == 5
    assert data["passed"] is False
    assert {"weighted_kappa", "kappa", "spearman", "confusion", "results"} <= set(data)


def test_calibrate_invalid_labels_never_call_the_judge(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = tmp_path / "labels.json"
    file.write_text(
        json.dumps({"items": [{"id": "cal-001", "input": {}, "output": None, "expected": 1}]}),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file)],
    )

    assert result.exit_code == 1
    assert "labels.json" in result.output
    assert "cal-001" in result.output


def test_calibrate_label_outside_the_scale(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = labels(tmp_path, 3, 7)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file)],
    )

    assert result.exit_code == 1
    assert "cal-002" in result.output


def test_calibrate_min_kappa_out_of_range(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = labels(tmp_path, 3, 4)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file),
         "--min-kappa", "1.5"],
    )  # fmt: skip

    assert result.exit_code == 2


def test_calibrate_metric_that_is_not_a_judge(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = labels(tmp_path, 3, 4)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "exact", "--labels", str(file)],
    )

    assert result.exit_code == 2
    assert "builtin.judge" in plain(result.output)


def test_calibrate_reports_items_without_a_score(tmp_path: Path) -> None:
    config = make_suite(tmp_path)
    file = labels(tmp_path, 1, 2, 3, 4, 5)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", str(config), "--metric", "quality", "--labels", str(file),
         "--judge-mode", "replay"],
    )  # fmt: skip

    assert result.exit_code == 1
    assert "recordings" in result.output
