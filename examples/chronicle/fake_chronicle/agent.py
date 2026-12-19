"""The deterministic "agents": what a Chronicle task would measure, derived from hashes.

Everything is a pure function of the request, the fixture content, the variant and the
`TRACEPARENT`, so a recorded request always gives the same outcome (contract tests) and a
`replay` run is free of noise (A vs A sanity, PRD §7.1 NF-1).
"""

import hashlib
from collections.abc import Mapping
from pathlib import Path

from pydantic import JsonValue

from fake_chronicle.store import STORE_ENV, build_events, record_task
from magistrate_contracts import (
    CaseError,
    CaseOutcome,
    CaseRequest,
    ExecutionMode,
    TraceRef,
    Usage,
)

__all__ = ["REGRESSION_DROP", "VARIANTS", "UnknownVariantError", "evaluate", "fixture_digest"]

VARIANTS = ("baseline", "reviewer-regression")
REGRESSION_DROP = 0.25
"""How much `reviewer-regression` lowers the reviewer score, clipped at 0: every case drops by
at least 0.2 (an impossible task scores at most 0.2) and at most this much."""

TIME_TRAVEL_URL = "http://localhost:3000/tasks/"
_NOISE = 0.05  # half-width of the live noise on the reviewer score
_PRICE_IN, _PRICE_OUT, _PRICE_CACHED = 3e-6, 15e-6, 0.3e-6  # USD per token


class UnknownVariantError(ValueError):
    """`FAKE_CHRONICLE_VARIANT` is not one of `VARIANTS`."""


def _unit(*parts: object) -> float:
    """A number in [0, 1) that depends only on `parts`."""
    digest = hashlib.sha256("\x1f".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def fixture_digest(path: Path) -> str:
    """SHA-256 of every file under `path` (relative name and content), in a stable order."""
    hasher = hashlib.sha256()
    files = sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    for file in files:
        hasher.update(file.relative_to(path).as_posix().encode() + b"\0")
        hasher.update(file.read_bytes() + b"\0")
    return hasher.hexdigest()


def _trace_id(environ: Mapping[str, str]) -> str | None:
    parts = environ.get("TRACEPARENT", "").split("-")
    return parts[1] if len(parts) == 4 and len(parts[1]) == 32 else None


def evaluate(request: CaseRequest, root: Path, environ: Mapping[str, str]) -> CaseOutcome:
    """Run the "task" of `request`. Raises `UnknownVariantError` and `OSError` (infra)."""
    variant = environ.get("FAKE_CHRONICLE_VARIANT", "baseline")
    if variant not in VARIANTS:
        msg = f"unknown FAKE_CHRONICLE_VARIANT {variant!r}; expected one of {', '.join(VARIANTS)}"
        raise UnknownVariantError(msg)
    case = request.case
    task = case.input if isinstance(case.input, dict) else {}
    relative = task.get("fixture")
    if not isinstance(relative, str) or not relative:
        msg = f"case {case.id} has no input.fixture"
        raise FileNotFoundError(msg)
    fixture = root / relative
    if not fixture.is_dir():
        msg = f"fixture is not a directory: {fixture}"
        raise FileNotFoundError(msg)
    digest = fixture_digest(fixture)
    difficulty = task.get("difficulty", 1)
    difficulty = difficulty if isinstance(difficulty, int) else 1
    impossible = task.get("impossible") is True
    mode = request.mode

    base = 0.55 + 0.4 * _unit("reviewer", case.id, digest)
    noisy = mode in {ExecutionMode.LIVE, ExecutionMode.HYBRID}
    noise = (2 * _unit("noise", case.id, request.repetition) - 1) * _NOISE if noisy else 0.0
    drop = REGRESSION_DROP if variant == "reviewer-regression" else 0.0
    reviewer = min(0.2 if impossible else 1.0, base + noise)
    reviewer = max(0.0, reviewer - drop)
    passed = 0 if impossible else int(_unit("tests", case.id, digest) < 0.85)
    iterations = (
        5 if impossible else 1 + int(_unit("iterations", case.id, digest) * 3) + difficulty - 1
    )

    input_tokens = 8000 + int(_unit("in", case.id, digest) * 12000) * difficulty
    output_tokens = 1500 + int(_unit("out", case.id, digest) * 1500) * difficulty
    # Replay serves every call from the event store: all input is a cache read.
    cached = input_tokens if mode is ExecutionMode.REPLAY else input_tokens // 2
    if mode is ExecutionMode.FAKE:
        usage = Usage(input_tokens=0, output_tokens=0, cache_read_tokens=0, cost_usd=0.0)
    else:
        cost = (
            (input_tokens - cached) * _PRICE_IN
            + cached * _PRICE_CACHED
            + output_tokens * _PRICE_OUT
        )
        usage = Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cached,
            cost_usd=round(cost, 6),
        )

    task_id = (
        "task_"
        + hashlib.sha256(f"{request.run_id}/{case.id}/{request.repetition}".encode()).hexdigest()[
            :20
        ]
    )
    output: dict[str, JsonValue] = {
        "status": "failed" if impossible else "completed",
        "patch_sha": None
        if impossible
        else hashlib.sha256(f"{task_id}{digest}".encode()).hexdigest()[:7],
        "mode": mode.value,
        "trace_id": _trace_id(environ),
    }
    store = environ.get(STORE_ENV)
    if store:
        failed = impossible
        record_task(
            root / store,
            task_id=task_id,
            case_id=case.id,
            task_input=case.input,
            output=output,
            status="failed" if failed else "completed",
            events=build_events(
                task_input=case.input,
                iterations=iterations,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                tests_passed=bool(passed),
                failed=failed,
                patch_sha=output["patch_sha"] if isinstance(output["patch_sha"], str) else None,
            ),
        )
    if mode is ExecutionMode.HYBRID and request.baseline_trace_ref is not None:
        # Without CH-2 there is nothing to reuse: the task runs live from the first call.
        output["baseline_task"] = request.baseline_trace_ref.id
    return CaseOutcome(
        case_id=case.id,
        output=output,
        usage=usage,
        measurements={
            "tests_passed": passed,
            "reviewer_score": round(reviewer, 4),
            "iterations": iterations,
        },
        trace_ref=TraceRef(system="chronicle", id=task_id, url=TIME_TRAVEL_URL + task_id),
        error=CaseError(type="task_failed", message="the tests still fail after 5 iterations")
        if impossible
        else None,
    )
