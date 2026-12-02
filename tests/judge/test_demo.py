"""The judge demo of examples/simple-agent runs offline (spec "Demo do juiz sem rede").

The network is blocked and no API key is set: every judge score must come from the committed
recordings. A `ReplayMiss` here means the prompt (or the agent) changed without regenerating
them: run `make judge-demo`.
"""

import json
import socket
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import RunArtifact

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "simple-agent"
runner = CliRunner()


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    attempts: list[object] = []

    def refuse(self: socket.socket, address: object) -> None:
        attempts.append(address)
        msg = f"network is blocked in this test (connect to {address!r})"
        raise OSError(msg)

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    return attempts


def test_judge_demo_runs_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_network: list[object]
) -> None:
    monkeypatch.chdir(EXAMPLE)
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", "magistrate.judge.yaml", "-o", str(out)])

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    errors = {
        case.case_id: case.score_errors["tool_choice"]
        for case in artifact.cases
        if "tool_choice" in case.score_errors
    }
    assert errors == {}, f"run `make judge-demo` to regenerate the recordings: {errors}"
    assert no_network == []
    assert len(artifact.cases) == 50
    assert all(case.scores["tool_choice"] in {1, 3, 5} for case in artifact.cases)
    judge = artifact.metrics["tool_choice"].judge
    assert judge is not None
    assert (judge.mode, judge.model) == ("replay", "claude-sonnet-5-5")
    sources = {case.score_details["tool_choice"].judge.source for case in artifact.cases}  # type: ignore[union-attr]
    assert sources == {"replay"}


def test_network_is_really_blocked(no_network: list[object]) -> None:
    with pytest.raises(OSError, match="network is blocked"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)


def test_prompt_change_without_recording_is_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_network: list[object]
) -> None:
    from magistrate.judge import prompt

    monkeypatch.setattr(prompt, "PROMPT_VERSION", prompt.PROMPT_VERSION + 1)
    monkeypatch.chdir(EXAMPLE)
    out = tmp_path / "run.json"

    result = runner.invoke(app, ["run", "-c", "magistrate.judge.yaml", "-o", str(out)])

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    errors = [case.score_errors.get("tool_choice", "") for case in artifact.cases]
    assert all(error.startswith("ReplayMiss") for error in errors)
    assert "warning: metric tool_choice: 50 pairs failed to score" in result.output


# ------------------------------------------------------------------ calibration and pairwise


def test_default_rubric_meets_the_kappa_target_offline(
    monkeypatch: pytest.MonkeyPatch, no_network: list[object]
) -> None:
    """The PRD section 11 target (weighted kappa >= 0.6) on the default rubric, in replay."""
    monkeypatch.chdir(EXAMPLE)

    result = runner.invoke(
        app,
        ["judge", "calibrate", "-c", "magistrate.judge.yaml", "--metric", "tool_choice",
         "--labels", "calibration/tool-choice.yaml", "--json"],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    unscored = [item["id"] for item in data["results"] if item["score"] is None]
    assert unscored == [], f"run `make judge-demo` to regenerate the recordings: {unscored}"
    assert data["items"] >= 30
    assert 0.6 <= data["weighted_kappa"] < 1
    assert data["passed"] is True
    assert {item["source"] for item in data["results"]} == {"replay"}
    assert no_network == []


def test_demo_labels_cover_every_anchor_and_are_marked_as_demo() -> None:
    from magistrate_contracts import CalibrationSet

    path = EXAMPLE / "calibration" / "tool-choice.yaml"
    text = path.read_text(encoding="utf-8")
    labels = CalibrationSet.model_validate(yaml.safe_load(text))

    assert len(labels.items) >= 30
    assert {1, 3, 5} <= {item.label for item in labels.items}
    assert {2, 4} & {item.label for item in labels.items}
    assert "DEMONSTRACAO" in text.splitlines()[0]


def test_pairwise_demo_runs_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, no_network: list[object]
) -> None:
    """The demo run against the same agent with `SIMPLE_AGENT_DEGRADE=args`, in replay."""
    monkeypatch.chdir(EXAMPLE)
    base, head = tmp_path / "base.json", tmp_path / "head.json"
    args = ["run", "-c", "magistrate.judge.yaml", "--judge-mode", "fake"]
    assert runner.invoke(app, [*args, "-o", str(base)]).exit_code == 0
    monkeypatch.setenv("SIMPLE_AGENT_DEGRADE", "args")
    assert runner.invoke(app, [*args, "-o", str(head)]).exit_code == 0
    monkeypatch.delenv("SIMPLE_AGENT_DEGRADE")

    result = runner.invoke(
        app,
        ["judge", "pairwise", str(base), str(head), "-c", "magistrate.judge.yaml",
         "--metric", "tool_choice", "--json"],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    errors = [pair["error"] for pair in data["pairs"] if pair["error"]]
    assert errors == [], f"run `make judge-demo` to regenerate the recordings: {errors[:1]}"
    assert data["mode"] == "replay"
    assert data["judged"] == 50
    assert data["losses"] >= 2  # the degraded head loses where it got the order wrong
    assert data["wins"] == 0
    assert data["consistency"] == 1
    assert data["verdict"] in {"regressed", "inconclusive"}
    assert no_network == []
