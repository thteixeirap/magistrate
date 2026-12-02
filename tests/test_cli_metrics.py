"""`magistrate metrics list` (spec cli "Listagem de métricas pela CLI")."""

import json

import pytest
from typer.testing import CliRunner

from magistrate import cli_metrics
from magistrate.cli import app
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from tests.metrics.helpers import entry_point
from tests.test_cli import plain

runner = CliRunner()

PLUGINS = "tests.metrics.plugins"


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> MetricRegistry:
    registry = MetricRegistry(
        [
            entry_point("acme.no_pii", f"{PLUGINS}:no_pii", "acme-metrics"),
            entry_point("acme.threshold", f"{PLUGINS}:threshold", "acme-metrics"),
            entry_point("acme.broken", "tests.metrics.broken_plugin:metric", "acme-metrics"),
            entry_point("acme.twice", f"{PLUGINS}:no_pii", "one"),
            entry_point("acme.twice", f"{PLUGINS}:no_pii", "two"),
            entry_point("builtin.regex", f"{PLUGINS}:no_pii", "acme-metrics"),
        ]
    )
    monkeypatch.setattr(cli_metrics, "_registry", lambda: registry)
    return registry


def test_builtins_and_plugins(registry: MetricRegistry) -> None:
    result = runner.invoke(app, ["metrics", "list"])

    assert result.exit_code == 0, result.output
    lines = [line.split() for line in plain(result.stdout).splitlines()]
    assert lines[0] == ["kind", "types", "default", "type", "direction", "package", "status"]
    rows = {(line[0], line[4]): line for line in lines[1:]}
    for kind in BUILTINS:
        assert rows[kind, "magistrate"][5] == "ok"
    assert rows["acme.no_pii", "acme-metrics"][1:] == [
        "binary",
        "binary",
        "higher_is_better",
        "acme-metrics",
        "ok",
    ]
    assert rows["builtin.field", "magistrate"][1] == "binary,continuous,ordinal"
    assert rows["builtin.tool_steps", "magistrate"][1:4] == [
        "ordinal",
        "ordinal",
        "lower_is_better",
    ]


def test_broken_and_conflicting_plugins_are_marked(registry: MetricRegistry) -> None:
    result = runner.invoke(app, ["metrics", "list"])

    assert result.exit_code == 0
    output = plain(result.stdout)
    assert "acme.broken" in output
    assert "load_error: ImportError" in output
    assert "conflict: also registered by two" in output
    assert "conflict: the builtin. prefix is reserved" in output


def test_json_listing(registry: MetricRegistry) -> None:
    result = runner.invoke(app, ["metrics", "list", "--json"])

    assert result.exit_code == 0
    rows = json.loads(result.stdout)
    assert isinstance(rows, list)
    assert all(
        set(row) == {"kind", "types", "default_type", "default_direction", "distribution", "status"}
        for row in rows
    )
    assert [row["kind"] for row in rows] == sorted(row["kind"] for row in rows)
    broken = next(row for row in rows if row["kind"] == "acme.broken")
    assert broken == {
        "kind": "acme.broken",
        "types": [],
        "default_type": None,
        "default_direction": None,
        "distribution": "acme-metrics",
        "status": "load_error: ImportError",
    }
    threshold = next(row for row in rows if row["kind"] == "acme.threshold")
    assert threshold["types"] == ["binary"]


def test_real_environment_lists_the_builtins() -> None:
    result = runner.invoke(app, ["metrics", "list", "--json"])

    assert result.exit_code == 0
    kinds = {
        row["kind"] for row in json.loads(result.stdout) if row["distribution"] == "magistrate"
    }
    assert kinds == {*BUILTINS, JUDGE_KIND}
