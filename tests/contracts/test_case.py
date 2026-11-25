"""Dataset case (`Case`) and the case embedded in a request (`RequestCase`)."""

import pytest
from pydantic import ValidationError

from magistrate_contracts.case import Case, RequestCase
from tests.contracts.helpers import error_locations, load_example


def test_prd_case_is_valid_and_keeps_its_values() -> None:
    raw = load_example("case.v1.json")

    case = Case.model_validate(raw)

    assert case.id == "refund-007"
    assert case.schema_version == 1
    assert case.expected == raw["expected"]
    assert case.tags == ["refund", "pt-br"]
    assert case.metadata == {"source": "prod-incident-42"}


def test_defaults() -> None:
    case = Case.model_validate({"id": "a", "input": {}})

    assert (case.expected, case.tags, case.metadata) == (None, [], {})


@pytest.mark.parametrize(
    ("override", "location"),
    [
        ({"id": "refund 007"}, "id"),
        ({"tags": ["py", "py"]}, "tags"),
        ({"input": "not an object"}, "input"),
    ],
)
def test_invalid_fields_are_pointed_at(override: dict[str, object], location: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        Case.model_validate({"id": "a", "input": {}} | override)

    assert error_locations(excinfo) == [location]


def test_unknown_field_is_rejected_in_a_dataset_case() -> None:
    with pytest.raises(ValidationError, match="expcted"):
        Case.model_validate({"id": "a", "input": {}, "expcted": 1})


def test_unknown_field_is_dropped_in_a_request_case() -> None:
    case = RequestCase.model_validate({"id": "a", "input": {}, "expcted": 1})

    assert "expcted" not in case.model_dump()


def test_request_case_keeps_the_other_rules() -> None:
    with pytest.raises(ValidationError):
        RequestCase.model_validate({"id": "refund 007", "input": {}})


def test_unsupported_schema_version() -> None:
    with pytest.raises(ValidationError, match=r"Case: unsupported schema_version 2"):
        Case.model_validate({"schema_version": 2, "id": "a", "input": {}})
