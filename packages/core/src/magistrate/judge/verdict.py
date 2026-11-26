"""Validating what the judge answered (JDG-02, llm-judge D6).

A verdict is `{score, rationale}`: an integer inside the rubric scale and a non-empty text.
Anything else is an `InvalidJudgeResponse`: the score is never invented, rounded or clamped.
"""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictInt, ValidationError

from magistrate_contracts import RubricScale

__all__ = ["InvalidJudgeResponse", "Verdict", "parse_verdict"]


class InvalidJudgeResponse(ValueError):  # noqa: N818 - the name starts the scoring error (spec)
    """The judge answered, but not with a valid verdict."""


class _Verdict(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    score: StrictInt
    rationale: str = Field(min_length=1)


@dataclass(frozen=True, slots=True)
class Verdict:
    score: int
    rationale: str


def parse_verdict(raw: JsonValue | None, scale: RubricScale) -> Verdict:
    if not isinstance(raw, dict):
        shown = "no structured verdict" if raw is None else f"a {type(raw).__name__}"
        msg = f"expected a {{score, rationale}} object, got {shown}"
        raise InvalidJudgeResponse(msg)
    try:
        verdict = _Verdict.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, error['loc'])) or 'verdict'}: {error['msg']}"
            for error in exc.errors(include_url=False)
        )
        raise InvalidJudgeResponse(problems) from None
    if not verdict.rationale.strip():
        msg = "rationale: is blank"
        raise InvalidJudgeResponse(msg)
    if not scale.min <= verdict.score <= scale.max:
        msg = f"score {verdict.score} is outside the rubric scale {scale.min}..{scale.max}"
        raise InvalidJudgeResponse(msg)
    return Verdict(score=verdict.score, rationale=verdict.rationale.strip())
