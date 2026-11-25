"""Shared helpers for the contract tests."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS_DIR = REPO_ROOT / "schemas"
EXAMPLES_DIR = SCHEMAS_DIR / "examples"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

VALID_ULID = "01JDX3M4Q8Z5K7N2P9R6T0VWYB"
VALID_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def load_example(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))
    return data


def error_locations(excinfo: pytest.ExceptionInfo[ValidationError]) -> list[str]:
    """Dotted location of every error, e.g. `usage.cost_usd`."""
    return [".".join(str(part) for part in error["loc"]) for error in excinfo.value.errors()]
