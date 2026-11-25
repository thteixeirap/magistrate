"""Models and committed schemas agree on the repository's examples (CT-02).

- `schemas/examples/*.json`: public, valid examples; both validators accept them.
- `tests/contracts/fixtures/<contract>/invalid/`: both validators reject them.
- `tests/contracts/fixtures/<contract>/model_only/`: rules JSON Schema cannot express; the model
  rejects them and the schema accepts them. If a rule here becomes expressible, move it.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ValidationError

from magistrate_contracts.schemas import CONTRACTS, schema_filename
from tests.contracts.helpers import EXAMPLES_DIR, FIXTURES_DIR, SCHEMAS_DIR


def contract_of_example(path: Path) -> str:
    return path.name.split(".v", 1)[0]


def read(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def validators(contract: str) -> tuple[type[BaseModel], Draft202012Validator]:
    schema = read(SCHEMAS_DIR / schema_filename(contract))
    return CONTRACTS[contract], Draft202012Validator(schema)


def model_accepts(model: type[BaseModel], document: dict[str, Any]) -> bool:
    try:
        model.model_validate_json(json.dumps(document))
    except ValidationError:
        return False
    return True


EXAMPLES = sorted(EXAMPLES_DIR.glob("*.json"))
INVALID = sorted(FIXTURES_DIR.glob("*/invalid/*.json"))
MODEL_ONLY = sorted(FIXTURES_DIR.glob("*/model_only/*.json"))


def test_every_contract_has_an_example_and_invalid_fixtures() -> None:
    assert {contract_of_example(path) for path in EXAMPLES} == set(CONTRACTS)
    assert {path.parts[-3] for path in INVALID} == set(CONTRACTS)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.name)
def test_examples_are_accepted_by_model_and_schema(path: Path) -> None:
    model, schema = validators(contract_of_example(path))
    document = read(path)

    assert model_accepts(model, document)
    assert list(schema.iter_errors(document)) == []


@pytest.mark.parametrize("path", INVALID, ids=lambda path: f"{path.parts[-3]}/{path.stem}")
def test_invalid_fixtures_are_rejected_by_model_and_schema(path: Path) -> None:
    model, schema = validators(path.parts[-3])
    document = read(path)

    assert not model_accepts(model, document), "the model accepted it"
    assert not schema.is_valid(document), "the schema accepted it"


@pytest.mark.parametrize("path", MODEL_ONLY, ids=lambda path: f"{path.parts[-3]}/{path.stem}")
def test_model_only_fixtures_are_rejected_only_by_the_model(path: Path) -> None:
    model, schema = validators(path.parts[-3])
    document = read(path)

    assert not model_accepts(model, document), "the model accepted it"
    assert schema.is_valid(document), "the schema rejects it now: move it to invalid/"


PROTOCOL_DOC = SCHEMAS_DIR.parent / "docs" / "target-protocol.md"


def test_protocol_doc_cites_only_existing_and_valid_files() -> None:
    links = re.findall(
        r"\]\(\.\./(schemas/[^)]+\.json)\)", PROTOCOL_DOC.read_text(encoding="utf-8")
    )
    cited = [SCHEMAS_DIR.parent / link for link in links]
    examples = [path for path in cited if path.parent == EXAMPLES_DIR]

    assert {path.name for path in examples} >= {"case-request.v1.json", "case-outcome.v1.json"}
    assert all(path.is_file() for path in cited), [str(p) for p in cited if not p.is_file()]
    for path in examples:
        _, schema = validators(contract_of_example(path))
        assert schema.is_valid(read(path)), path.name
