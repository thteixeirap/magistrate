"""A local event store: what the real Chronicle keeps for every task (PRD §7.2).

With `FAKE_CHRONICLE_STORE` set, `evaluate` writes `<store>/<task_id>.json` for each case: the
task, its input and output, and the ordered events (`seq`, `type`, `payload`) derived from the
same numbers as the outcome. The reference resolver and importer in `plugins.py` read it back.
The event payloads hold no task id, so two runs of the same case have the same steps.
"""

import json
from pathlib import Path

from pydantic import JsonValue

__all__ = ["STORE_ENV", "build_events", "record_task"]

STORE_ENV = "FAKE_CHRONICLE_STORE"
MODEL = "claude-sonnet-5-5"


def build_events(
    *,
    task_input: JsonValue,
    iterations: int,
    input_tokens: int,
    output_tokens: int,
    tests_passed: bool,
    failed: bool,
    patch_sha: str | None,
) -> list[dict[str, JsonValue]]:
    """The events of a task: started, an LLM call and a test run per iteration, then the end."""
    payloads: list[tuple[str, dict[str, JsonValue]]] = [("TaskStarted", {"input": task_input})]
    for iteration in range(1, iterations + 1):
        payloads.append(
            (
                "LlmCallCompleted",
                {
                    "iteration": iteration,
                    "model": MODEL,
                    "input_tokens": input_tokens // iterations,
                    "output_tokens": output_tokens // iterations,
                },
            )
        )
        passed = tests_passed and iteration == iterations
        payloads.append(
            ("ToolCalled", {"iteration": iteration, "tool": "run_tests", "passed": passed})
        )
    if failed:
        payloads.append(
            ("TaskFailed", {"reason": f"the tests still fail after {iterations} iterations"})
        )
    else:
        payloads.append(("TaskCompleted", {"patch_sha": patch_sha}))
    return [
        {"seq": seq, "type": kind, "payload": payload}
        for seq, (kind, payload) in enumerate(payloads, start=1)
    ]


def record_task(
    store: Path,
    *,
    task_id: str,
    case_id: str,
    task_input: JsonValue,
    output: JsonValue,
    status: str,
    events: list[dict[str, JsonValue]],
) -> Path:
    """Write the task to `<store>/<task_id>.json` (the directory is created)."""
    store.mkdir(parents=True, exist_ok=True)
    document = {
        "task_id": task_id,
        "case_id": case_id,
        "input": task_input,
        "output": output,
        "status": status,
        "events": events,
    }
    path = store / f"{task_id}.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path
