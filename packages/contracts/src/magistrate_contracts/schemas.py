"""JSON Schemas and the OpenAPI document of the HTTP target, generated from the models (CT-02).

`python -m magistrate_contracts.schemas <dir>` (or `make schemas`) writes them to `schemas/`;
the test suite fails when the committed files differ from what `build_schemas()` returns.
"""

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from magistrate_contracts.calibration import CalibrationSet
from magistrate_contracts.case import Case
from magistrate_contracts.config import SuiteConfig
from magistrate_contracts.protocol import CaseOutcome, CaseRequest
from magistrate_contracts.recorded import RecordedExecution
from magistrate_contracts.rubric import Rubric
from magistrate_contracts.run import RunArtifact
from magistrate_contracts.trajectory import Trajectory

__all__ = [
    "CONTRACTS",
    "OPENAPI_FILENAME",
    "build_schemas",
    "main",
    "schema_filename",
    "write_schemas",
]

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

CONTRACTS: dict[str, type[BaseModel]] = {
    "case": Case,
    "case-request": CaseRequest,
    "case-outcome": CaseOutcome,
    "suite-config": SuiteConfig,
    "run": RunArtifact,
    "rubric": Rubric,
    "calibration-set": CalibrationSet,
    "trajectory": Trajectory,
    "recorded-execution": RecordedExecution,
}
"""Published name of each contract, used in file names and `$id`s."""

PROTOCOL_VERSION = 1
OPENAPI_FILENAME = f"target-http.v{PROTOCOL_VERSION}.openapi.json"


def _schema_version(model: type[BaseModel]) -> int:
    supported: tuple[int, ...] | None = getattr(model, "SUPPORTED_SCHEMA_VERSIONS", None)
    if not supported:
        msg = f"{model.__name__} declares no SUPPORTED_SCHEMA_VERSIONS"
        raise TypeError(msg)
    return max(supported)


def schema_filename(name: str) -> str:
    return f"{name}.v{_schema_version(CONTRACTS[name])}.schema.json"


def _json_schema(name: str, model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema(mode="validation")
    return schema | {
        "$schema": JSON_SCHEMA_DIALECT,
        "$id": f"urn:magistrate:schema:{name}:v{_schema_version(model)}",
        "title": model.__name__,
    }


def _openapi() -> dict[str, Any]:
    def json_content(filename: str) -> dict[str, Any]:
        return {"application/json": {"schema": {"$ref": filename}}}

    return {
        "openapi": "3.1.0",
        "jsonSchemaDialect": JSON_SCHEMA_DIALECT,
        "info": {
            "title": "Magistrate target HTTP protocol",
            "version": str(PROTOCOL_VERSION),
            "description": (
                "HTTP transport of the target protocol. The payloads are the same as in the "
                "shell transport: a CaseRequest in, a CaseOutcome out. See docs/target-protocol.md."
            ),
        },
        "paths": {
            "/v1/cases:run": {
                "post": {
                    "operationId": "runCase",
                    "summary": "Run one case",
                    "requestBody": {
                        "required": True,
                        "content": json_content(schema_filename("case-request")),
                    },
                    "responses": {
                        "200": {
                            "description": (
                                "The case was executed. The agent may still have failed: "
                                "see `error`."
                            ),
                            "content": json_content(schema_filename("case-outcome")),
                        },
                        "408": {"description": "Infrastructure failure; the runner retries."},
                        "429": {"description": "Infrastructure failure; the runner retries."},
                        "5XX": {"description": "Infrastructure failure; the runner retries."},
                        "default": {
                            "description": "Any other status is a protocol violation; not retried."
                        },
                    },
                }
            }
        },
    }


def _dump(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def build_schemas() -> dict[str, str]:
    """Return `{file name: content}` for every published schema, deterministically."""
    files = {
        schema_filename(name): _dump(_json_schema(name, model)) for name, model in CONTRACTS.items()
    }
    files[OPENAPI_FILENAME] = _dump(_openapi())
    return files


def write_schemas(directory: Path) -> list[str]:
    """Write the schemas to `directory`, remove stale top-level `*.json`; return what changed."""
    directory.mkdir(parents=True, exist_ok=True)
    expected = build_schemas()
    changed = []
    for stale in sorted(directory.glob("*.json")):
        if stale.name not in expected:
            stale.unlink()
            changed.append(f"removed {stale.name}")
    for filename, content in expected.items():
        path = directory / filename
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.write_text(content, encoding="utf-8")
            changed.append(f"wrote {filename}")
    return changed


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m magistrate_contracts.schemas <directory>", file=sys.stderr)
        return 2
    changed = write_schemas(Path(args[0]))
    print("\n".join(changed) if changed else "schemas are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
