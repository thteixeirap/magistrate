"""Where a judge's answer comes from, by mode (JDG-04, llm-judge D9).

- `live`: the provider answers, and the answer is recorded.
- `replay`: the recordings answer, by request hash; no network, no key.
- `fake`: a script answers by `case_id`, or, without one, a deterministic score from the
  request hash, inside the scale.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictInt

from magistrate.judge.prompt import JudgeRequest
from magistrate.judge.providers.base import JudgeProvider
from magistrate.judge.recordings import Recording, RecordingStore
from magistrate.metrics.base import Sample
from magistrate_contracts import RubricScale

__all__ = [
    "FakeClient",
    "FakeScript",
    "FakeScriptMiss",
    "JudgeClient",
    "JudgeReply",
    "LiveClient",
    "ReplayClient",
    "ReplayMiss",
]


class ReplayMiss(LookupError):  # noqa: N818 - the name starts the scoring error (spec)
    """No recorded answer for a request in `replay`."""


class FakeScriptMiss(LookupError):  # noqa: N818 - the name starts the scoring error
    """The fake script has no answer for the case and no `default`."""


@dataclass(frozen=True, slots=True)
class JudgeReply:
    verdict: JsonValue | None
    model: str | None
    source: Literal["live", "replay", "fake"]
    input_tokens: int | None = None
    output_tokens: int | None = None


class JudgeClient(Protocol):
    async def judge(self, request: JudgeRequest, sample: Sample, /) -> JudgeReply: ...

    async def aclose(self) -> None: ...


class LiveClient:
    def __init__(self, provider: JudgeProvider, store: RecordingStore) -> None:
        self.provider = provider
        self.store = store

    async def judge(self, request: JudgeRequest, sample: Sample, /) -> JudgeReply:
        reply = await self.provider.complete(request)
        await self.store.append(
            Recording(
                request_hash=request.hash,
                provider=request.provider,
                model=reply.model,
                prompt_version=request.prompt_version,
                verdict=reply.verdict,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
            )
        )
        return JudgeReply(
            verdict=reply.verdict,
            model=reply.model,
            source="live",
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )

    async def aclose(self) -> None:
        await self.provider.aclose()


class ReplayClient:
    def __init__(self, store: RecordingStore) -> None:
        self.store = store

    async def judge(self, request: JudgeRequest, sample: Sample, /) -> JudgeReply:
        recording = self.store.get(request.hash)
        if recording is None:
            msg = (
                f"no recorded judge response for {request.hash} in {self.store.shown}; "
                "record it with judge.mode: live"
            )
            raise ReplayMiss(msg)
        return JudgeReply(
            verdict=recording.verdict,
            model=recording.model,
            source="replay",
            input_tokens=recording.input_tokens,
            output_tokens=recording.output_tokens,
        )

    async def aclose(self) -> None:
        return None


class _FakeAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    score: StrictInt
    rationale: str = Field(default="scripted verdict", min_length=1)


class FakeScript(BaseModel):
    """The `script` file of `fake` mode: `{default?, cases: {<case_id>: {score, rationale?}}}`."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    default: _FakeAnswer | None = None
    cases: dict[str, _FakeAnswer] = Field(default_factory=dict)


FAKE_MODEL = "fake"


class FakeClient:
    def __init__(self, scale: RubricScale, script: FakeScript | None = None) -> None:
        self.scale = scale
        self.script = script

    async def judge(self, request: JudgeRequest, sample: Sample, /) -> JudgeReply:
        properties = request.response_schema.get("properties")
        if isinstance(properties, dict) and "winner" in properties:
            # The pairwise format: a winner from the hash; the script is for scores only.
            winner = ("A", "B", "tie")[int(request.hash[7:15], 16) % 3]
            verdict: JsonValue = {"winner": winner, "rationale": "fake verdict"}
        elif self.script is None:
            span = self.scale.max - self.scale.min + 1
            score = self.scale.min + int(request.hash[7:15], 16) % span
            verdict = {"score": score, "rationale": "fake verdict"}
        else:
            answer = self.script.cases.get(sample.case.id, self.script.default)
            if answer is None:
                msg = f"the fake script has no answer for case {sample.case.id!r} and no default"
                raise FakeScriptMiss(msg)
            verdict = answer.model_dump()
        return JudgeReply(verdict=verdict, model=FAKE_MODEL, source="fake")

    async def aclose(self) -> None:
        return None
