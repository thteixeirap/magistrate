"""Live records, replay reproduces; the key never leaves memory (spec "Modos do juiz", "Segredos").

The `anthropic` provider runs over `httpx.MockTransport`: real request and response handling,
no connection.
"""

import asyncio
from pathlib import Path

import httpx

from magistrate.judge.metric import JudgeMetric
from magistrate.judge.providers import AnthropicProvider, JudgeProvider
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.runner.execute import run_suite
from magistrate_contracts import RunArtifact
from tests.judge.helpers import anthropic_body, judge_metric, write_rubric
from tests.runner.helpers import FakeClock, FakeTarget, fake_factory, make_cases, make_suite

KEY = "sk-test-123"


def live_registry(calls: list[httpx.Request]) -> MetricRegistry:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        # Score from the case input, so each pair gets a known score: n=0 -> 1, n=1 -> 2...
        n = int(request.content.decode().split('\\"n\\":')[1][0])
        return httpx.Response(200, content=anthropic_body({"score": n + 1, "rationale": "r"}))

    def factory(**kwargs: object) -> JudgeProvider:
        return AnthropicProvider(transport=httpx.MockTransport(handler), **kwargs)  # type: ignore[arg-type]

    metric = JudgeMetric(environ={"ANTHROPIC_API_KEY": KEY}, providers={"anthropic": factory})
    return MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: metric})


def run(root: Path, mode: str, registry: MetricRegistry | None = None) -> RunArtifact:
    metric = judge_metric(recordings="rec/quality.jsonl", judge={"mode": mode})
    suite = make_suite(make_cases(3), root=root.resolve(), metrics=[metric])
    return asyncio.run(
        run_suite(
            suite,
            environ={},
            clock=FakeClock(),
            target_factory=fake_factory(FakeTarget()),
            registry=registry,
        )
    )


def test_live_records_and_replay_reproduces(tmp_path: Path) -> None:
    write_rubric(tmp_path)
    calls: list[httpx.Request] = []

    live = run(tmp_path, "live", live_registry(calls))
    replay = run(tmp_path, "replay")

    lines = (tmp_path / "rec" / "quality.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 3
    assert len(lines) == 3
    live_scores = [case.scores for case in live.cases]
    assert live_scores == [{"quality": 1}, {"quality": 2}, {"quality": 3}]
    assert [case.scores for case in replay.cases] == live_scores
    hashes = {case.score_details["quality"].judge.request_hash for case in live.cases}  # type: ignore[union-attr]
    assert all(any(h in line for line in lines) for h in hashes)
    assert {case.score_details["quality"].judge.source for case in replay.cases} == {"replay"}  # type: ignore[union-attr]
    assert replay.metrics["quality"].judge.mode == "replay"  # type: ignore[union-attr]
    assert live.config_hash != replay.config_hash  # the mode is part of the config


def test_key_is_absent_from_the_artifacts(tmp_path: Path) -> None:
    write_rubric(tmp_path)
    calls: list[httpx.Request] = []

    artifact = run(tmp_path, "live", live_registry(calls))

    assert calls[0].headers["x-api-key"] == KEY
    assert KEY not in artifact.model_dump_json()
    assert KEY not in (tmp_path / "rec" / "quality.jsonl").read_text(encoding="utf-8")
