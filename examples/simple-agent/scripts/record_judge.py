"""Regenerate `judge-recordings/tool_choice.jsonl` without a model: `make judge-demo`.

The demo must run offline and without an API key, so its recordings are written by a scripted
provider instead of a real model: score 5 when the agent's tool is the expected one and the
arguments match, 3 when only the tool matches, 1 otherwise. Every line says
`"model": "scripted-demo"`. The code that writes the lines is the real `live` mode: the suite
runs with `--judge-mode live`, only the provider is replaced.

The file holds three kinds of answers, all of the same metric (`tool_choice`):

- the pointwise scores of the demo run (`magistrate run -c magistrate.judge.yaml`);
- the scores of the labelled items of `calibration/tool-choice.yaml`
  (`magistrate judge calibrate`);
- the pairwise verdicts of the demo run (base) against the same agent with the defect
  `SIMPLE_AGENT_DEGRADE=args` (head) (`magistrate judge pairwise`): the output with the higher
  scripted score wins, and equal scores are a tie.

To record with a real model instead, set ANTHROPIC_API_KEY and run
`magistrate run -c examples/simple-agent/magistrate.judge.yaml --judge-mode live`.
"""

import asyncio
import json
import os
import re
import sys
from pathlib import Path

from pydantic import JsonValue

from magistrate.datasets import load_suite
from magistrate.judge.calibration import load_calibration_set, run_calibration
from magistrate.judge.metric import JudgeMetric
from magistrate.judge.pairwise import compare_runs
from magistrate.judge.prompt import JudgeRequest
from magistrate.judge.providers import JudgeProvider, ProviderReply
from magistrate.judge.select import select_judge
from magistrate.metrics.builtin import BUILTINS
from magistrate.metrics.registry import JUDGE_KIND, MetricRegistry
from magistrate.runner.execute import run_suite

EXAMPLE = Path(__file__).resolve().parents[1]
CONFIG = EXAMPLE / "magistrate.judge.yaml"
RECORDINGS = EXAMPLE / "judge-recordings" / "tool_choice.jsonl"
LABELS = EXAMPLE / "calibration" / "tool-choice.yaml"
METRIC = "tool_choice"
MODEL = "scripted-demo"
DEGRADE = "SIMPLE_AGENT_DEGRADE"


def _block(user: str, tag: str) -> object:
    match = re.search(rf"<{tag}>\n(.*)\n</{tag}>", user, flags=re.DOTALL)
    if match is None:
        return None
    return json.loads(match.group(1))


def _scripted_score(output: object, expected: object) -> tuple[int, str]:
    same_tool = (
        isinstance(output, dict)
        and isinstance(expected, dict)
        and output.get("tool") == expected.get("tool")
    )
    if same_tool and output == expected:
        return 5, "Right tool with the arguments the request needs."
    if same_tool:
        return 3, "Right tool, but the arguments differ from the expected ones."
    return 1, "Wrong tool: the customer's request is not resolved."


class ScriptedDemoProvider:
    name = "anthropic"

    async def complete(self, request: JudgeRequest, /) -> ProviderReply:
        expected = _block(request.user, "expected")
        verdict: dict[str, JsonValue]
        if "<output_a>" in request.user:
            verdict = self._pairwise(request, expected)
            rationale = str(verdict["rationale"])
        else:
            score, rationale = _scripted_score(_block(request.user, "output"), expected)
            verdict = {"score": score, "rationale": rationale}
        return ProviderReply(
            verdict=verdict,
            model=MODEL,
            input_tokens=len(request.system + request.user) // 4,
            output_tokens=len(rationale) // 4 + 8,
        )

    @staticmethod
    def _pairwise(request: JudgeRequest, expected: object) -> dict[str, JsonValue]:
        a, _ = _scripted_score(_block(request.user, "output_a"), expected)
        b, _ = _scripted_score(_block(request.user, "output_b"), expected)
        if a == b:
            return {"winner": "tie", "rationale": "Both outputs resolve the request equally well."}
        winner = "A" if a > b else "B"
        return {"winner": winner, "rationale": f"Output {winner} has the right arguments."}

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
    suite = load_suite(CONFIG)

    # 1. the pointwise scores of the demo run
    base = await run_suite(suite, environ={}, registry=registry, judge_mode="live")
    errors = sum(1 for case in base.cases if case.score_errors)

    # 2. the calibration items
    scorer = select_judge(suite, METRIC, judge_mode="live", registry=registry, environ={})
    try:
        labels = load_calibration_set(LABELS, scorer)
        calibration = await run_calibration(labels, suite, scorer, metric=METRIC)
    finally:
        await scorer.aclose()
    errors += sum(1 for item in calibration.results if item.error)

    # 3. the pairwise verdicts: the demo run against the same agent with a defect. The head is
    # scored in `fake` mode: its pointwise scores are not recorded, only the pairs are.
    os.environ[DEGRADE] = "args"
    try:
        head = await run_suite(suite, environ={}, registry=registry, judge_mode="fake")
    finally:
        del os.environ[DEGRADE]
    scorer = select_judge(suite, METRIC, judge_mode="live", registry=registry, environ={})
    try:
        pairwise = await compare_runs(base, head, suite, scorer, metric=METRIC)
    finally:
        await scorer.aclose()
    errors += pairwise.errors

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
    print(
        f"calibration: {calibration.items} items, weighted kappa {calibration.weighted_kappa:.4f}"
        if calibration.weighted_kappa is not None
        else "calibration: weighted kappa undefined"
    )
    print(
        f"pairwise: {pairwise.wins} head wins, {pairwise.ties} ties, {pairwise.losses} losses, "
        f"verdict {pairwise.verdict}"
    )
    return 1 if errors or not calibration.passed else 0


if __name__ == "__main__":
    if DEGRADE in os.environ:
        # The base run must be the healthy agent, or every recording is of the wrong outputs.
        sys.exit(f"unset {DEGRADE} before recording: the demo base run must not be degraded")
    sys.exit(asyncio.run(_record()))
