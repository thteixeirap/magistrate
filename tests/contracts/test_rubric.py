"""Judge rubric (`Rubric`)."""

from typing import Any

import pytest
from pydantic import ValidationError

from magistrate_contracts import Rubric
from tests.contracts.helpers import error_locations, load_example


def test_example_rubric_round_trips() -> None:
    rubric = Rubric.model_validate(load_example("rubric.v1.json"))

    assert Rubric.model_validate_json(rubric.model_dump_json()) == rubric
    assert rubric.anchors[-1].score == 5


def test_minimal_rubric_defaults() -> None:
    rubric = Rubric.model_validate(
        {"criteria": "A resposta resolve o pedido do cliente?", "scale": {"min": 1, "max": 5}}
    )

    assert rubric.schema_version == 1
    assert rubric.anchors == []
    assert rubric.include_input is True
    assert rubric.include_expected is False


def test_unknown_field_is_an_error() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Rubric.model_validate({"criterias": "x", "criteria": "x", "scale": {"min": 1, "max": 5}})

    assert "criterias" in error_locations(excinfo)


@pytest.mark.parametrize("scale", [{"min": 3, "max": 3}, {"min": 5, "max": 1}])
def test_empty_or_inverted_scale(scale: dict[str, int]) -> None:
    with pytest.raises(ValidationError) as excinfo:
        Rubric.model_validate({"criteria": "x", "scale": scale})

    assert "scale" in error_locations(excinfo)
    assert "less than max" in str(excinfo.value)


def test_anchor_outside_the_scale() -> None:
    data: dict[str, Any] = {
        "criteria": "x",
        "scale": {"min": 1, "max": 5},
        "anchors": [{"score": 7, "description": "x"}],
    }

    with pytest.raises(ValidationError, match=r"anchors \[7\] are outside the scale 1\.\.5"):
        Rubric.model_validate(data)


def test_repeated_anchor() -> None:
    anchor = {"score": 2, "description": "x"}
    data = {"criteria": "x", "scale": {"min": 1, "max": 5}, "anchors": [anchor, anchor]}

    with pytest.raises(ValidationError, match=r"anchors \[2\] appear more than once"):
        Rubric.model_validate(data)


def test_boolean_scale_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Rubric.model_validate({"criteria": "x", "scale": {"min": False, "max": True}})


def test_include_trajectory_defaults_to_false_and_accepts_true() -> None:
    base = {"criteria": "x", "scale": {"min": 1, "max": 5}}

    assert Rubric.model_validate(base).include_trajectory is False
    assert Rubric.model_validate({**base, "include_trajectory": True}).include_trajectory is True


def test_include_trajectory_is_strict() -> None:
    with pytest.raises(ValidationError) as excinfo:
        Rubric.model_validate(
            {"criteria": "x", "scale": {"min": 1, "max": 5}, "include_trajectory": "yes"}
        )

    assert "include_trajectory" in error_locations(excinfo)
