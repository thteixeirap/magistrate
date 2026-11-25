"""Committed JSON Schemas and OpenAPI document: valid, deterministic and in sync with the models."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validate_openapi

from magistrate_contracts.schemas import (
    CONTRACTS,
    OPENAPI_FILENAME,
    build_schemas,
    main,
    schema_filename,
    write_schemas,
)
from tests.contracts.helpers import SCHEMAS_DIR

JSON_SCHEMA_FILES = [schema_filename(name) for name in CONTRACTS]


def committed(filename: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SCHEMAS_DIR / filename).read_text(encoding="utf-8"))
    return data


def drift(directory: Path) -> list[str]:
    """Files that differ between `directory` and what the models generate."""
    expected = build_schemas()
    on_disk = {path.name: path.read_text(encoding="utf-8") for path in directory.glob("*.json")}
    problems = [f"missing {name}" for name in expected.keys() - on_disk.keys()]
    problems += [f"unexpected {name}" for name in on_disk.keys() - expected.keys()]
    problems += [
        f"outdated {name}"
        for name in expected.keys() & on_disk.keys()
        if expected[name] != on_disk[name]
    ]
    return sorted(problems)


def test_committed_schemas_match_the_models() -> None:
    problems = drift(SCHEMAS_DIR)

    assert not problems, "schemas/ is out of sync with the models; run `make schemas`:\n" + (
        "\n".join(problems)
    )


def test_drift_check_names_a_hand_edited_file(tmp_path: Path) -> None:
    write_schemas(tmp_path)
    path = tmp_path / "case.v1.schema.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"Case"', '"Kase"'), encoding="utf-8")

    assert drift(tmp_path) == ["outdated case.v1.schema.json"]


def test_generation_is_deterministic() -> None:
    assert build_schemas() == build_schemas()


def test_write_is_idempotent_and_removes_stale_files(tmp_path: Path) -> None:
    (tmp_path / "old-contract.v1.schema.json").write_text("{}", encoding="utf-8")
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples" / "keep.json").write_text("{}", encoding="utf-8")

    first = write_schemas(tmp_path)
    second = write_schemas(tmp_path)

    assert "removed old-contract.v1.schema.json" in first
    assert second == []
    assert (tmp_path / "examples" / "keep.json").exists()
    assert drift(tmp_path) == []


def test_main_writes_and_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path)]) == 0
    assert "wrote case.v1.schema.json" in capsys.readouterr().out

    assert main([str(tmp_path)]) == 0
    assert "schemas are up to date" in capsys.readouterr().out


def test_main_without_directory_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "usage:" in capsys.readouterr().err


@pytest.mark.parametrize("filename", JSON_SCHEMA_FILES)
def test_schema_is_valid_draft_2020_12(filename: str) -> None:
    schema = committed(filename)

    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


@pytest.mark.parametrize("name", list(CONTRACTS))
def test_schema_id_names_contract_and_version(name: str) -> None:
    schema = committed(schema_filename(name))

    assert schema["$id"] == f"urn:magistrate:schema:{name}:v1"
    assert schema["title"] == CONTRACTS[name].__name__


@pytest.mark.parametrize(
    ("filename", "rule"),
    [
        ("suite-config.v1.schema.json", "metric names are unique"),
        ("run.v1.schema.json", "pair appears once"),
        ("run.v1.schema.json", "low <= high"),
    ],
)
def test_model_only_rules_are_described_in_the_schema(filename: str, rule: str) -> None:
    assert rule in json.dumps(committed(filename))


def test_openapi_is_valid_and_declares_the_operation() -> None:
    spec = committed(OPENAPI_FILENAME)

    validate_openapi(spec, base_uri=SCHEMAS_DIR.as_uri() + "/")
    assert spec["openapi"] == "3.1.0"
    assert spec["paths"]["/v1/cases:run"]["post"]["operationId"] == "runCase"


def test_http_payloads_are_the_shell_payloads() -> None:
    operation = committed(OPENAPI_FILENAME)["paths"]["/v1/cases:run"]["post"]
    request_ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    response_ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]

    assert request_ref == "case-request.v1.schema.json"
    assert response_ref == "case-outcome.v1.schema.json"
    assert (SCHEMAS_DIR / request_ref).is_file()
    assert (SCHEMAS_DIR / response_ref).is_file()
