"""The shape of `action/action.yml` and of the demo workflow (spec github-action)."""

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
ACTION = REPO_ROOT / "action" / "action.yml"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "magistrate.yml"
PINNED = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def load(path: Path) -> dict[Any, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_action_is_composite_with_the_documented_interface() -> None:
    action = load(ACTION)

    assert action["runs"]["using"] == "composite"
    assert set(action["inputs"]) == {
        "config",
        "base-sha",
        "judge-mode",
        "max-cases",
        "comment",
        "fail-on-regression",
        "hybrid",
        "max-cost-usd",
        "reuse-baseline",
        "github-token",
        "comment-author",
        "artifact-name",
    }
    assert action["inputs"]["config"]["required"] is True
    assert action["inputs"]["max-cases"]["default"] == "20"
    assert action["inputs"]["comment"]["default"] == "true"
    assert action["inputs"]["fail-on-regression"]["default"] == "true"
    assert action["inputs"]["hybrid"]["default"] == "true"
    assert action["inputs"]["reuse-baseline"]["default"] == "true"
    assert action["inputs"]["max-cost-usd"]["default"] == ""
    assert set(action["outputs"]) == {"verdict", "report-md", "report-html", "comparison"}


def test_third_party_actions_are_pinned_by_sha() -> None:
    steps = load(ACTION)["runs"]["steps"]

    used = [step["uses"] for step in steps if "uses" in step]

    assert used, "the action uses setup-uv and upload-artifact"
    assert all(PINNED.match(uses) for uses in used), used


def test_every_run_step_declares_bash_and_calls_the_script() -> None:
    steps = load(ACTION)["runs"]["steps"]

    run_steps = [step for step in steps if "run" in step]

    assert all(step["shell"] == "bash" for step in run_steps)
    assert any('"$GITHUB_ACTION_PATH/run.sh"' in step["run"] for step in run_steps)


def test_inputs_reach_the_script_through_env_only() -> None:
    """No `${{ inputs.* }}` inside a `run:` body: inputs are untrusted text, never shell code."""
    for step in load(ACTION)["runs"]["steps"]:
        assert "${{" not in step.get("run", ""), step.get("name")


def test_demo_workflow_runs_the_local_action_on_the_example() -> None:
    workflow = load(WORKFLOW)
    on = workflow[True] if True in workflow else workflow["on"]  # YAML 1.1 reads `on` as True

    assert "examples/simple-agent/**" in on["pull_request"]["paths"]
    assert workflow["permissions"]["pull-requests"] == "write"
    steps = workflow["jobs"]["eval"]["steps"]
    local = next(step for step in steps if step.get("uses") == "./action")
    assert local["with"]["config"] == "examples/simple-agent/magistrate.shell.yaml"
    assert (REPO_ROOT / local["with"]["config"]).is_file()


def test_hybrid_input_reaches_the_script() -> None:
    gate = next(step for step in load(ACTION)["runs"]["steps"] if step.get("id") == "gate")

    assert gate["env"]["MAGISTRATE_HYBRID"] == "${{ inputs.hybrid }}"


def steps_by_name() -> dict[str, dict[str, Any]]:
    return {step["name"]: step for step in load(ACTION)["runs"]["steps"] if "name" in step}


def test_baseline_is_fetched_before_the_run_and_never_fails_the_job() -> None:
    names = [step["name"] for step in load(ACTION)["runs"]["steps"] if "name" in step]
    fetch = steps_by_name()["Find the baseline of the base commit"]

    assert names.index(fetch["name"]) < names.index("Run the suite and compare")
    assert "github fetch-run" in fetch["run"]
    assert "::warning::" in fetch["run"]
    assert "|| status=$?" in fetch["run"]  # a failed lookup is a warning, never a failed step
    assert "reuse-baseline" in fetch["if"]
    assert '--branch "$BASE_REF"' in fetch["run"]
    assert fetch["env"]["BASE_REF"] == "${{ github.base_ref }}"
    assert fetch["env"]["GITHUB_TOKEN"] == "${{ inputs.github-token }}"


def test_gate_step_gets_the_baseline_budget_and_publish_mode() -> None:
    env = steps_by_name()["Run the suite and compare"]["env"]

    assert env["MAGISTRATE_BASE_RUN"] == "${{ steps.baseline.outputs.run }}"
    assert env["MAGISTRATE_MAX_COST_USD"] == "${{ inputs.max-cost-usd }}"
    assert env["MAGISTRATE_PUBLISH"] == "${{ steps.install.outputs.publish }}"


def test_push_publishes_the_baseline_artifact_by_commit() -> None:
    steps = steps_by_name()
    publish = steps["Publish the baseline"]
    install = steps["Install the Magistrate CLI"]

    assert publish["with"]["name"] == "${{ steps.install.outputs.baseline-name }}"
    assert "publish == 'true'" in publish["if"]
    assert "magistrate-baseline-$slug-$mode$sha" in install["run"]
    assert install["env"]["JUDGE_MODE"] == "${{ inputs.judge-mode }}"
    assert '[ -z "$JUDGE_MODE" ] || mode=' in install["run"]  # empty judge mode: name unchanged
    assert 'sha="$GITHUB_SHA"' in install["run"]
    assert "publish != 'true'" in steps["Upload the runs and the reports"]["if"]


def test_gate_names_the_exceeded_budget() -> None:
    gate = steps_by_name()["Gate"]["run"]

    assert re.search(r'4\) echo "::error::the cost budget was exceeded', gate)


def test_demo_workflow_publishes_the_baseline_on_main_and_reads_artifacts() -> None:
    workflow = load(WORKFLOW)
    on = workflow[True] if True in workflow else workflow["on"]

    assert on["push"]["branches"] == ["main"]
    assert "paths" not in on["push"]  # every commit of main needs a baseline
    assert workflow["permissions"]["actions"] == "read"


def test_demo_workflow_does_not_cancel_the_runs_of_other_pushes() -> None:
    group = load(WORKFLOW)["concurrency"]["group"]

    assert "github.event_name == 'push' && github.sha || github.ref" in group
