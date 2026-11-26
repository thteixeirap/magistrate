"""`builtin.json_schema` (design D7, spec "Validação por JSON Schema")."""

import json
import socket
from pathlib import Path

import pytest

from magistrate.metrics.resolve import MetricConfigError
from tests.metrics.helpers import one, sample, score, scored

TOOL_SCHEMA = {
    "type": "object",
    "required": ["tool"],
    "properties": {"tool": {"type": "string"}},
}


def config_error(metric: dict[str, object], root: Path = Path()) -> tuple[str | None, str]:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.json_schema"} | metric, root=root)
    [issue] = excinfo.value.issues
    return issue.field, issue.message


def test_output_conforms() -> None:
    metric = one({"kind": "builtin.json_schema", "schema": TOOL_SCHEMA})

    assert score(metric, sample({"tool": "create_refund", "args": {}})) == 1
    assert score(metric, sample({"args": {}})) == 0
    assert score(metric, sample({"tool": 1})) == 0


def test_json_inside_text() -> None:
    metric = one({"kind": "builtin.json_schema", "schema": TOOL_SCHEMA, "parse_json": True})

    assert score(metric, sample('{"tool": "create_refund"}')) == 1
    assert score(metric, sample("not json")) == 0
    assert score(metric, sample({"tool": "already parsed"})) == 1


def test_text_is_not_parsed_by_default() -> None:
    metric = one({"kind": "builtin.json_schema", "schema": TOOL_SCHEMA})

    assert score(metric, sample('{"tool": "create_refund"}')) == 0


def test_missing_output_field() -> None:
    metric = one({"kind": "builtin.json_schema", "schema": True, "output_path": "args"})

    assert score(metric, sample({})) == 0
    assert score(metric, sample({"args": None})) == 1


def test_malformed_schema() -> None:
    field, message = config_error({"schema": {"type": "objeto"}})

    assert field == "metrics[0].schema"
    assert message.startswith("metric 'm': invalid JSON Schema")


def test_schema_that_is_not_an_object() -> None:
    field, message = config_error({"schema": "object"})

    assert field == "metrics[0].schema"
    assert "must be an object or a boolean" in message


@pytest.mark.parametrize("metric", [{}, {"schema": TOOL_SCHEMA, "schema_file": "s.json"}])
def test_exactly_one_schema(metric: dict[str, object]) -> None:
    field, message = config_error(metric)

    assert field == "metrics[0]"
    assert "exactly one of `schema` and `schema_file`" in message


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("tool.json", json.dumps(TOOL_SCHEMA)),
        (
            "tool.yaml",
            "type: object\nrequired: [tool]\nproperties:\n  tool: {type: string}\n",
        ),
    ],
)
def test_schema_file(tmp_path: Path, name: str, content: str) -> None:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / name).write_text(content, encoding="utf-8")

    metric = one({"kind": "builtin.json_schema", "schema_file": f"schemas/{name}"}, root=tmp_path)

    assert score(metric, sample({"tool": "x"})) == 1
    assert score(metric, sample({})) == 0


def test_schema_file_outside_the_config_directory(tmp_path: Path) -> None:
    (tmp_path / "outside.json").write_text("{}", encoding="utf-8")
    (tmp_path / "suite").mkdir()

    field, message = config_error({"schema_file": "../outside.json"}, root=tmp_path / "suite")

    assert field == "metrics[0].schema_file"
    assert "outside the config directory" in message


@pytest.mark.parametrize(
    ("name", "content", "problem"),
    [
        ("missing.json", None, "not found"),
        ("schema.txt", "{}", "must be a .json, .yaml or .yml file"),
        ("bad.json", '{"type": ', "invalid JSON"),
        ("bad.yaml", "a: [", "bad.yaml"),
        ("empty.yaml", "", "must be an object or a boolean"),
        ("latin.json", None, "cannot read"),
    ],
)
def test_schema_file_problems(tmp_path: Path, name: str, content: str | None, problem: str) -> None:
    if content is not None:
        (tmp_path / name).write_text(content, encoding="utf-8")
    if name == "latin.json":
        (tmp_path / name).write_bytes(b'{"title": "\xe7"}')

    field, message = config_error({"schema_file": name}, root=tmp_path)

    assert field == "metrics[0].schema_file"
    assert problem in message


def test_remote_ref_is_a_scoring_error_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        pytest.fail("the metric tried to open a connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    metric = one(
        {
            "kind": "builtin.json_schema",
            "schema": {"$ref": "https://schemas.example.com/tool.json"},
        }
    )

    result = scored(metric, sample({"tool": "x"}))

    assert result.scores == {"m": None}
    assert "https://schemas.example.com/tool.json" in result.score_errors["m"]


def test_local_ref_resolves() -> None:
    schema = {
        "$defs": {"tool": {"type": "string"}},
        "properties": {"tool": {"$ref": "#/$defs/tool"}},
    }
    metric = one({"kind": "builtin.json_schema", "schema": schema})

    assert score(metric, sample({"tool": "x"})) == 1
    assert score(metric, sample({"tool": 1})) == 0
