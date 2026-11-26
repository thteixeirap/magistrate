"""Done criterion of the change (PRD §12, change 4): an external package registers metrics by
entry point, `magistrate metrics list` shows them with their package, and `magistrate run` on
`examples/simple-agent` writes their scores and aggregates next to the built-in ones.
"""

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from magistrate.cli import app
from magistrate_contracts import RunArtifact

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "simple-agent"
PLUGIN = "magistrate-example-metrics"

CONFIG = """\
schema_version: 1
suite: simple-agent-plugin
target: { kind: python, entrypoint: "simple_agent.app:run" }
dataset: { path: datasets/cases.jsonl }
run: { concurrency: 8, retries: 0, timeout_s: 10 }
metrics:
  - { name: no_pii, kind: example.no_pii, critical: true }
  - { name: mentions_order, kind: example.keyword_coverage, keywords: [order], output_path: tool }
  - { name: tool_correct, kind: builtin.exact_match, output_path: tool, expected_path: tool }
  - { name: cost, kind: builtin.cost }
"""

runner = CliRunner()


def test_metrics_list_shows_the_plugin_metrics() -> None:
    result = runner.invoke(app, ["metrics", "list", "--json"])

    assert result.exit_code == 0, result.output
    rows = {row["kind"]: row for row in json.loads(result.stdout)}
    assert rows["example.no_pii"] == {
        "kind": "example.no_pii",
        "types": ["binary"],
        "default_type": "binary",
        "default_direction": "higher_is_better",
        "distribution": PLUGIN,
        "status": "ok",
    }
    assert rows["example.keyword_coverage"]["distribution"] == PLUGIN
    assert rows["example.keyword_coverage"]["status"] == "ok"


def test_run_scores_with_the_plugin_metrics(tmp_path: Path) -> None:
    suite = tmp_path / "simple-agent"
    shutil.copytree(EXAMPLE, suite, ignore=shutil.ignore_patterns("__pycache__"))
    (suite / "magistrate.plugin.yaml").write_text(CONFIG, encoding="utf-8")
    out = tmp_path / "run.json"

    result = runner.invoke(
        app, ["run", "-c", str(suite / "magistrate.plugin.yaml"), "-o", str(out)]
    )

    assert result.exit_code == 0, result.output
    artifact = RunArtifact.model_validate_json(out.read_text(encoding="utf-8"))
    assert artifact.metrics["no_pii"].kind == "example.no_pii"
    assert artifact.metrics["no_pii"].critical is True
    assert artifact.metrics["mentions_order"].type == "continuous"
    with_email = {
        case.case_id
        for case in artifact.cases
        if case.outcome is not None and "email" in json.dumps(case.outcome.output)
    }
    assert with_email, "reset_password cases answer with the e-mail address"
    for case in artifact.cases:
        assert set(case.scores) == {"no_pii", "mentions_order", "tool_correct", "cost"}
        assert case.scores["no_pii"] == (0.0 if case.case_id in with_email else 1.0)
        assert case.score_errors == {}
    assert artifact.aggregates["no_pii"].n == 50
    assert artifact.aggregates["no_pii"].mean == (50 - len(with_email)) / 50
    assert artifact.aggregates["mentions_order"].n == 50
    assert artifact.aggregates["mentions_order"].mean is not None
    assert 0 < artifact.aggregates["mentions_order"].mean < 1
    assert "no_pii" in result.stdout
