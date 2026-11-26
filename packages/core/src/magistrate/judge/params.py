"""Parameters of a `builtin.judge` metric (llm-judge D3).

Strict models, like every metric's parameters: `judge.temprature` is an unknown parameter, and
`temperature: "0"` is a type error. The judge is pinned (JDG-03): `provider` and `model` are
required, and a model alias that moves (`-latest`) is refused.
"""

from typing import Annotated

from pydantic import Field, field_validator

from magistrate.metrics.base import MetricParams
from magistrate.metrics.builtin._common import OutputParams
from magistrate_contracts import JudgeMode

__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_RETRIES",
    "DEFAULT_TIMEOUT_S",
    "JudgeParams",
    "JudgeSettings",
]

DEFAULT_MAX_TOKENS = 1024
DEFAULT_TIMEOUT_S = 60.0
DEFAULT_RETRIES = 2

_NonEmpty = Annotated[str, Field(min_length=1)]
_MOVING_SUFFIX = "-latest"


class JudgeSettings(MetricParams):
    """The `judge` object: which model judges, how, and where its answers come from."""

    provider: _NonEmpty
    model: _NonEmpty
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0.0
    max_tokens: Annotated[int, Field(gt=0)] = DEFAULT_MAX_TOKENS
    mode: JudgeMode = "live"
    timeout_s: Annotated[float, Field(gt=0, allow_inf_nan=False)] = DEFAULT_TIMEOUT_S
    retries: Annotated[int, Field(ge=0)] = DEFAULT_RETRIES
    api_key_env: _NonEmpty | None = None
    """Environment variable with the API key; `None` uses the provider's default."""

    @field_validator("model")
    @classmethod
    def _pinned(cls, value: str) -> str:
        if value.endswith(_MOVING_SUFFIX):
            msg = (
                f"model {value!r} is a moving alias; pin a model id "
                "(e.g. claude-sonnet-5-5) so runs stay comparable"
            )
            raise ValueError(msg)
        return value


class JudgeParams(OutputParams):
    """All parameters of `builtin.judge`. Paths are relative to the config directory."""

    rubric: _NonEmpty
    judge: JudgeSettings
    recordings: _NonEmpty | None = None
    """Recordings file; default `.magistrate/judge/<metric name>.jsonl`."""
    script: _NonEmpty | None = None
    """Fake mode only: scripted answers by `case_id`."""
