"""Validating the judge's answer (llm-judge D6, spec "Saída estruturada do juiz")."""

import pytest
from pydantic import JsonValue

from magistrate.judge.verdict import InvalidJudgeResponse, Verdict, parse_verdict
from magistrate_contracts import RubricScale

SCALE = RubricScale(min=1, max=5)


def test_valid_verdict() -> None:
    raw = {"score": 4, "rationale": "Escolheu a ferramenta certa, mas omitiu o prazo."}

    assert parse_verdict(raw, SCALE) == Verdict(4, raw["rationale"])  # type: ignore[arg-type]


def test_extra_fields_are_ignored() -> None:
    assert parse_verdict({"score": 1, "rationale": "x", "confidence": 0.9}, SCALE).score == 1


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ({"score": 7, "rationale": "ótimo"}, "outside the rubric scale 1..5"),
        ({"score": 0, "rationale": "x"}, "outside the rubric scale 1..5"),
        ({"score": 4.0, "rationale": "x"}, "score: Input should be a valid integer"),
        ({"score": True, "rationale": "x"}, "score: Input should be a valid integer"),
        ({"score": "4", "rationale": "x"}, "score: Input should be a valid integer"),
        ({"score": 4, "rationale": ""}, "rationale"),
        ({"score": 4, "rationale": "   "}, "rationale: is blank"),
        ({"rationale": "x"}, "score: Field required"),
        (None, "no structured verdict"),
        ("free text 5/5", "got a str"),
    ],
)
def test_invalid_verdicts(raw: JsonValue, fragment: str) -> None:
    with pytest.raises(InvalidJudgeResponse, match=fragment):
        parse_verdict(raw, SCALE)
