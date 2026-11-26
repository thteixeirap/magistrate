"""Regenerate `judge-recordings/tool_choice.jsonl` without a model: `make judge-demo`.

The demo must run offline and without an API key, so its recordings are written by a scripted
provider instead of a real model: score 5 when the agent's tool is the expected one and the
arguments match, 3 when only the tool matches, 1 otherwise. Every line says
`"model": "scripted-demo"`. The code that writes the lines is the real `live` mode: the suite
runs with `--judge-mode live`, only the provider is replaced.

To record with a real model instead, set ANTHROPIC_API_KEY and run
`magistrate run -c examples/simple-agent/magistrate.judge.yaml --judge-mode live`.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

from magistrate.datasets import load_suite
from magistrate.judge.metric import JudgeMetric
from magistrate.judge.prompt import JudgeRequest
from magistrate.judge.providers import JudgeProvider, ProviderReply
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.runner.execute import run_suite

EXAMPLE = Path(__file__).resolve().parents[1]
CONFIG = EXAMPLE / "magistrate.judge.yaml"
RECORDINGS = EXAMPLE / "judge-recordings" / "tool_choice.jsonl"
MODEL = "scripted-demo"


def _block(user: str, tag: str) -> object:
    match = re.search(rf"<{tag}>\n(.*)\n</{tag}>", user, flags=re.DOTALL)
    if match is None:
        return None
    return json.loads(match.group(1))


class ScriptedDemoProvider:
    name = "anthropic"

    async def complete(self, request: JudgeRequest, /) -> ProviderReply:
        output, expected = _block(request.user, "output"), _block(request.user, "expected")
        same_tool = (
            isinstance(output, dict)
            and isinstance(expected, dict)
            and output.get("tool") == expected.get("tool")
        )
        if same_tool and output == expected:
            score, rationale = 5, "Right tool with the arguments the request needs."
        elif same_tool:
            score, rationale = 3, "Right tool, but the arguments differ from the expected ones."
        else:
            score, rationale = 1, "Wrong tool: the customer's request is not resolved."
        return ProviderReply(
            verdict={"score": score, "rationale": rationale},
            model=MODEL,
            input_tokens=len(request.system + request.user) // 4,
            output_tokens=len(rationale) // 4 + 8,
        )

    async def aclose(self) -> None:
        return None


def _provider(**_: object) -> JudgeProvider:
    return ScriptedDemoProvider()


async def _record() -> int:
    RECORDINGS.unlink(missing_ok=True)
    judge = JudgeMetric(
        environ={"ANTHROPIC_API_KEY": "unused-by-the-scripted-provider"},
        providers={"anthropic": _provider},
    )
    registry = MetricRegistry([], builtins={**BUILTINS, JUDGE_KIND: judge})
    artifact = await run_suite(load_suite(CONFIG), environ={}, registry=registry, judge_mode="live")
    errors = sum(1 for case in artifact.cases if case.score_errors)
    # Pairs finish in any order: sort by hash, and drop the timestamps, for stable diffs.
    records = [json.loads(line) for line in RECORDINGS.read_text(encoding="utf-8").splitlines()]
    for record in records:
        record.pop("recorded_at", None)
    records.sort(key=lambda record: record["request_hash"])
    RECORDINGS.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records),
        encoding="utf-8",
    )
    print(f"wrote {len(records)} recordings to {RECORDINGS.relative_to(EXAMPLE.parents[1])}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_record()))
