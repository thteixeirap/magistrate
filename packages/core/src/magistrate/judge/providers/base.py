"""The provider port of the judge (llm-judge D10): one `live` call, provider-neutral."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import JsonValue

from magistrate.judge.prompt import JudgeRequest

__all__ = ["JudgeProvider", "JudgeProviderError", "ProviderReply"]


class JudgeProviderError(Exception):
    """The provider did not answer: retries exhausted, or a request it refuses (4xx)."""


@dataclass(frozen=True, slots=True)
class ProviderReply:
    verdict: JsonValue | None
    """The arguments of the verdict tool call, raw; `None` when the model did not call it."""
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None


class JudgeProvider(Protocol):
    name: str

    async def complete(self, request: JudgeRequest, /) -> ProviderReply: ...

    async def aclose(self) -> None: ...
