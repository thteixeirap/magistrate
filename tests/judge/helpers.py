"""Helpers for the judge tests. Nothing here opens a connection: providers are scripted."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from pydantic import JsonValue

from magistrate.judge.metric import JudgeMetric
from magistrate.judge.prompt import JudgeRequest
from magistrate.judge.providers import AnthropicProvider, JudgeProvider, ProviderReply
from magistrate.metrics.base import Sample
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.metrics.resolve import ResolvedMetric, resolve_metrics
from magistrate.metrics.scoring import score_result
from magistrate_contracts import Case, CaseOutcome, CaseResult
from tests.metrics.helpers import CONFIG_PATH, suite_config

RUBRIC_YAML = """\
name: tool-choice
criteria: Did the agent pick the right tool for the request?
scale: {min: 1, max: 5}
anchors:
  - {score: 1, description: Wrong tool.}
  - {score: 5, description: Right tool and arguments.}
"""

JUDGE = {"provider": "anthropic", "model": "claude-sonnet-5-5"}


def write_rubric(root: Path, text: str = RUBRIC_YAML, name: str = "rubric.yaml") -> str:
    (root / name).write_text(text, encoding="utf-8")
    return name


def judge_metric(name: str = "quality", **params: Any) -> dict[str, Any]:  # noqa: ANN401
    judge = JUDGE | params.pop("judge", {})
    return {"name": name, "kind": JUDGE_KIND, "rubric": "rubric.yaml", "judge": judge} | params


@dataclass
class ScriptedProvider:
    """A `JudgeProvider` answering from a function of the request."""

    answer: Callable[[JudgeRequest], ProviderReply]
    name: str = "anthropic"
    calls: list[JudgeRequest] = field(default_factory=list)
    closed: bool = False

    async def complete(self, request: JudgeRequest, /) -> ProviderReply:
        self.calls.append(request)
        return self.answer(request)

    async def aclose(self) -> None:
        self.closed = True


def constant(
    score: int, rationale: str = "ok", model: str = "claude-sonnet-5-5-x"
) -> ProviderReply:
    return ProviderReply(
        verdict={"score": score, "rationale": rationale},
        model=model,
        input_tokens=100,
        output_tokens=10,
    )


def registry_with(
    provider: JudgeProvider | None = None,
    *,
    environ: dict[str, str] | None = None,
) -> MetricRegistry:
    """The built-ins, with a judge whose `anthropic` provider is `provider`."""

    def factory(**_: object) -> JudgeProvider:
        assert provider is not None, "no provider given to the test registry"
        return provider

    metric = JudgeMetric(
        environ={"ANTHROPIC_API_KEY": "sk-test-123"} if environ is None else environ,
        providers={"anthropic": factory},
    )
    return MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: metric})


def resolve_in(
    root: Path, *metrics: dict[str, Any], registry: MetricRegistry | None = None
) -> tuple[ResolvedMetric, ...]:
    return resolve_metrics(
        suite_config(*metrics),
        config_path=CONFIG_PATH,
        root=root.resolve(),
        registry=registry or registry_with(),
    )


def case(
    case_id: str = "c1",
    *,
    input: dict[str, JsonValue] | None = None,
    expected: JsonValue = None,
) -> Case:
    return Case(id=case_id, input=input or {"message": "refund order 123"}, expected=expected)


def judge_sample(output: JsonValue, the_case: Case | None = None, repetition: int = 0) -> Sample:
    return Sample(
        case=the_case or case(),
        outcome=CaseOutcome(output=output),
        latency_ms=5,
        repetition=repetition,
    )


def score_pair(metric: ResolvedMetric, smp: Sample) -> CaseResult:
    result = CaseResult(
        case_id=smp.case.id,
        repetition=smp.repetition,
        outcome=smp.outcome,
        latency_ms=smp.latency_ms,
    )
    return asyncio.run(score_result(result, smp.case, [metric]))


def anthropic_body(verdict: JsonValue, model: str = "claude-sonnet-5-5-20261015") -> bytes:
    return json.dumps(
        {
            "id": "msg_1",
            "type": "message",
            "model": model,
            "content": [
                {"type": "text", "text": "Evaluating."},
                {"type": "tool_use", "id": "t1", "name": "record_verdict", "input": verdict},
            ],
            "usage": {"input_tokens": 812, "output_tokens": 64},
        }
    ).encode()


def anthropic_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    retries: int = 2,
    environ: dict[str, str] | None = None,
) -> tuple[AnthropicProvider, list[float]]:
    """A provider over `httpx.MockTransport`, recording the backoff waits instead of sleeping."""
    waits: list[float] = []

    async def sleep(delay: float) -> None:
        waits.append(delay)

    provider = AnthropicProvider(
        api_key="sk-test-123",
        timeout_s=5,
        retries=retries,
        environ=environ or {},
        transport=httpx.MockTransport(handler),
        sleep=sleep,
    )
    return provider, waits
