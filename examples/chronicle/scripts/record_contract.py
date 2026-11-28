"""Record the contract messages of `examples/chronicle/contract/` (`make chronicle-contract`).

Each scenario is a `CaseRequest` built from a case of the reference dataset, sent to the real
`fake_chronicle` process exactly as the runner does (stdin, `TRACEPARENT` from `trace_context`),
and the `CaseOutcome` it answers. The contract tests replay these files; the Chronicle can use the
same requests against its own `eval-case` (docs/chronicle-integration.md).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from magistrate.datasets import load_suite
from magistrate_contracts import CaseRequest, ExecutionMode, RequestCase, TraceContext, TraceRef

EXAMPLE = Path(__file__).resolve().parents[1]
CONTRACT_DIR = EXAMPLE / "contract"
RUN_ID = "01JDXQ7Y8M3N4P5R6S7T8V9W0X"
TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

# name -> (case id, mode, with trace context, baseline trace ref id)
SCENARIOS: dict[str, tuple[str, ExecutionMode, bool, str | None]] = {
    "hybrid-with-baseline": (
        "fizzbuzz-py-001",
        ExecutionMode.HYBRID,
        True,
        "task_0123456789abcdef0123",
    ),
    "live": ("word-count-py-001", ExecutionMode.LIVE, True, None),
    "replay": ("roman-numerals-py-001", ExecutionMode.REPLAY, False, None),
    "fake": ("slugify-py-001", ExecutionMode.FAKE, False, None),
    "task-failed": ("slugify-py-impossible", ExecutionMode.LIVE, True, None),
}


def target_environment(request: CaseRequest) -> dict[str, str]:
    """The environment the runner gives the target: no variant, `TRACEPARENT` of the request."""
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in {"TRACEPARENT", "TRACESTATE", "FAKE_CHRONICLE_VARIANT"}
    }
    if request.trace_context is not None:
        env["TRACEPARENT"] = request.trace_context.traceparent
    return env


def run_fake(request: CaseRequest) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "fake_chronicle", "eval-case"],
        input=request.model_dump_json(exclude_none=True).encode(),
        capture_output=True,
        cwd=EXAMPLE,
        env=target_environment(request),
        check=False,
        timeout=30,
    )


def requests() -> dict[str, CaseRequest]:
    cases = {case.id: case for case in load_suite(EXAMPLE / "magistrate.yaml").dataset.cases}
    built = {}
    for name, (case_id, mode, traced, baseline) in SCENARIOS.items():
        built[name] = CaseRequest(
            run_id=RUN_ID,
            case=RequestCase.model_validate(cases[case_id].model_dump()),
            mode=mode,
            trace_context=TraceContext(traceparent=TRACEPARENT) if traced else None,
            baseline_trace_ref=TraceRef(system="chronicle", id=baseline) if baseline else None,
        )
    return built


def dump(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> int:
    recorded: dict[str, str] = {}
    for name, request in requests().items():
        completed = run_fake(request)
        if completed.returncode != 0:
            sys.stderr.write(completed.stderr.decode())
            return completed.returncode
        recorded[f"{name}.request.json"] = dump(request.model_dump(mode="json", exclude_none=True))
        recorded[f"{name}.outcome.json"] = dump(json.loads(completed.stdout))
    # Only after every scenario ran: no half-regenerated set, no recording of a removed scenario.
    CONTRACT_DIR.mkdir(exist_ok=True)
    for stale in CONTRACT_DIR.glob("*.json"):
        stale.unlink()
    for filename, text in recorded.items():
        (CONTRACT_DIR / filename).write_text(text, encoding="utf-8")
    print(f"recorded {len(recorded) // 2} scenarios in {CONTRACT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
