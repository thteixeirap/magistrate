"""Judge calibration set (`CalibrationSet`)."""

from typing import Any

import pytest
from pydantic import ValidationError

from magistrate_contracts import CalibrationSet
from tests.contracts.helpers import error_locations, load_example


def item(item_id: str = "cal-001", **fields: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"id": item_id, "input": {"message": "oi"}, "output": {"tool": "answer"}, "label": 4} | (
        fields
    )


def test_example_round_trips() -> None:
    calibration = CalibrationSet.model_validate(load_example("calibration-set.v1.json"))

    assert CalibrationSet.model_validate_json(calibration.model_dump_json()) == calibration
    assert [entry.label for entry in calibration.items] == [5, 3]


def test_minimal_set() -> None:
    calibration = CalibrationSet.model_validate({"items": [item()]})

    assert calibration.schema_version == 1
    assert calibration.rubric is None
    assert calibration.items[0].expected is None
    assert calibration.items[0].note is None


def test_output_may_be_null() -> None:
    calibration = CalibrationSet.model_validate({"items": [item(output=None)]})

    assert calibration.items[0].output is None


def test_repeated_id_names_the_item() -> None:
    with pytest.raises(ValidationError, match="cal-001"):
        CalibrationSet.model_validate({"items": [item(), item()]})


@pytest.mark.parametrize("label", [3.5, True, "3"])
def test_label_must_be_an_integer(label: object) -> None:
    with pytest.raises(ValidationError) as excinfo:
        CalibrationSet.model_validate({"items": [item(label=label)]})

    assert "items.0.label" in error_locations(excinfo)


def test_missing_label() -> None:
    data = item()
    del data["label"]

    with pytest.raises(ValidationError) as excinfo:
        CalibrationSet.model_validate({"items": [data]})

    assert "items.0.label" in error_locations(excinfo)


def test_unknown_field_is_an_error() -> None:
    with pytest.raises(ValidationError) as excinfo:
        CalibrationSet.model_validate({"items": [item(lable=3)]})

    assert "items.0.lable" in error_locations(excinfo)


def test_empty_set() -> None:
    with pytest.raises(ValidationError):
        CalibrationSet.model_validate({"items": []})


def test_future_schema_version() -> None:
    with pytest.raises(ValidationError, match="unsupported schema_version"):
        CalibrationSet.model_validate({"schema_version": 2, "items": [item()]})
