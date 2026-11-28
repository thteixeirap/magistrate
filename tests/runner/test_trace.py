"""W3C Trace Context per attempt (RUN-05, ADR-0010)."""

import asyncio
import itertools
import random
from collections.abc import Iterator

import httpx
import pytest

from magistrate.runner.execute import run_suite
from magistrate.runner.targets import HttpTarget
from magistrate.runner.targets.shell import trace_environment
from magistrate.runner.trace import RunTrace, parse_traceparent
from magistrate_contracts import (
    CaseRequest,
    InfraFailure,
    RequestCase,
    TargetResult,
    TraceContext,
)
from magistrate_contracts import HttpTarget as HttpTargetConfig
from tests.contracts.helpers import VALID_ULID
from tests.runner.helpers import FakeClock, FakeTarget, echo, fake_factory, make_cases, make_suite

CI_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def parts(context: TraceContext | None) -> tuple[str, str, str]:
    assert context is not None
    parsed = parse_traceparent(context.traceparent)
    assert parsed is not None, context.traceparent
    return parsed


def run_requests(environ: dict[str, str], **run: object) -> list[CaseRequest]:
    def flaky_once(request: CaseRequest, attempt: int) -> TargetResult:
        if request.case.id == "c0" and attempt == 1:
            return InfraFailure("target exited with code 1", exit_code=1)
        return echo(request, attempt)

    target = FakeTarget(flaky_once)
    suite = make_suite(make_cases(3), run={"retries": 1, **run})
    asyncio.run(
        run_suite(
            suite,
            environ=environ,
            clock=FakeClock(),
            rng=random.Random(0),
            target_factory=fake_factory(target),
        )
    )
    return target.requests


def test_one_trace_per_run_and_one_span_per_attempt() -> None:
    requests = run_requests({})

    assert len(requests) == 4  # 3 cases, one retry
    traces = {parts(request.trace_context)[0] for request in requests}
    spans = {parts(request.trace_context)[1] for request in requests}
    assert len(traces) == 1
    assert len(spans) == 4
    assert all(parts(request.trace_context)[2] == "01" for request in requests)
    assert all(
        request.trace_context and request.trace_context.tracestate is None for request in requests
    )


def test_two_runs_have_different_traces() -> None:
    first, second = run_requests({}), run_requests({})

    assert parts(first[0].trace_context)[0] != parts(second[0].trace_context)[0]


def test_run_joins_the_trace_of_the_ci() -> None:
    requests = run_requests({"TRACEPARENT": CI_TRACEPARENT, "TRACESTATE": "vendor=abc"})

    for request in requests:
        assert request.trace_context is not None
        assert request.trace_context.traceparent.startswith("00-4bf92f3577b34da6a3ce929d0e0e4736-")
        assert request.trace_context.traceparent.endswith("-01")
        assert parts(request.trace_context)[1] != "00f067aa0ba902b7"
        assert request.trace_context.tracestate == "vendor=abc"


@pytest.mark.parametrize(
    "value",
    [
        "lixo",
        "00-00000000000000000000000000000000-00f067aa0ba902b7-01",
        "00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01",
        "00-4BF92F3577B34DA6A3CE929D0E0E4736-00f067aa0ba902b7-01",
        "ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra",
    ],
)
def test_invalid_traceparent_in_the_environment_is_ignored(value: str) -> None:
    requests = run_requests({"TRACEPARENT": value, "TRACESTATE": "vendor=abc"})

    trace_id = parts(requests[0].trace_context)[0]
    assert trace_id != "4bf92f3577b34da6a3ce929d0e0e4736"
    assert all(
        request.trace_context and request.trace_context.tracestate is None for request in requests
    )


def scripted(values: list[bytes]) -> Iterator[bytes]:
    return itertools.chain(values, itertools.repeat(b"\x07" * 16))


def test_zero_and_repeated_ids_are_drawn_again() -> None:
    source = scripted(
        [b"\x00" * 16, b"\x01" * 16, b"\x00" * 8, b"\x02" * 8, b"\x02" * 8, b"\x03" * 8]
    )
    trace = RunTrace.start({}, id_bytes=lambda size: next(source)[:size])

    first, second = trace.new_context(), trace.new_context()

    assert trace.trace_id == "01" * 16
    assert parts(first)[1] == "02" * 8
    assert parts(second)[1] == "03" * 8


def test_inherited_parent_is_never_reused() -> None:
    source = scripted([bytes.fromhex("00f067aa0ba902b7"), b"\x05" * 8])
    trace = RunTrace.start(
        {"TRACEPARENT": CI_TRACEPARENT}, id_bytes=lambda size: next(source)[:size]
    )

    assert parts(trace.new_context())[1] == "05" * 8


def request_with(context: TraceContext | None) -> CaseRequest:
    return CaseRequest(
        run_id=VALID_ULID, case=RequestCase(id="c1", input={}), trace_context=context
    )


def test_shell_environment_carries_the_attempt_context() -> None:
    context = TraceContext(traceparent=CI_TRACEPARENT, tracestate="vendor=abc")
    env = {"PATH": "/bin", "TRACEPARENT": "x", "TRACESTATE": "stale"}

    assert trace_environment(env, request_with(context)) == {
        "PATH": "/bin",
        "TRACEPARENT": CI_TRACEPARENT,
        "TRACESTATE": "vendor=abc",
    }
    assert trace_environment(env, request_with(TraceContext(traceparent=CI_TRACEPARENT))) == {
        "PATH": "/bin",
        "TRACEPARENT": CI_TRACEPARENT,
    }
    assert trace_environment(env, request_with(None)) == {"PATH": "/bin"}


def test_http_headers_carry_the_attempt_context() -> None:
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"output": None})

    config = HttpTargetConfig.model_validate(
        {
            "kind": "http",
            "url": "http://agent.test",
            "headers": {"TraceParent": "fixed", "TRACESTATE": "stale", "X-Key": "k"},
        }
    )
    target = HttpTarget(config, concurrency=1, transport=httpx.MockTransport(handler))
    with_state = TraceContext(traceparent=CI_TRACEPARENT, tracestate="vendor=abc")
    without_state = TraceContext(traceparent=CI_TRACEPARENT)

    async def scenario() -> None:
        await target.prepare()
        try:
            await target.attempt(request_with(with_state))
            await target.attempt(request_with(without_state))
        finally:
            await target.aclose()

    asyncio.run(scenario())

    first, second = seen
    assert first.headers.get_list("traceparent") == [CI_TRACEPARENT]
    assert first.headers.get_list("tracestate") == ["vendor=abc"]
    assert first.headers["x-key"] == "k"
    assert second.headers.get_list("traceparent") == [CI_TRACEPARENT]
    assert "tracestate" not in second.headers


@pytest.mark.parametrize(
    "value",
    [
        "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-future-field",
    ],
)
def test_later_traceparent_version_is_joined_as_version_00(value: str) -> None:
    requests = run_requests({"TRACEPARENT": value})

    for request in requests:
        assert request.trace_context is not None
        assert request.trace_context.traceparent.startswith("00-4bf92f3577b34da6a3ce929d0e0e4736-")


@pytest.mark.parametrize("tracestate", ["vendor=abc\nx", "a=\u00e9", "x" * 513, "  "])
def test_invalid_tracestate_is_dropped(tracestate: str) -> None:
    requests = run_requests({"TRACEPARENT": CI_TRACEPARENT, "TRACESTATE": tracestate})

    assert all(r.trace_context and r.trace_context.tracestate is None for r in requests)
    assert parts(requests[0].trace_context)[0] == "4bf92f3577b34da6a3ce929d0e0e4736"


def test_valid_tracestate_is_kept_without_surrounding_spaces() -> None:
    requests = run_requests({"TRACEPARENT": CI_TRACEPARENT, "TRACESTATE": " a=1,b=2\n"})

    assert all(r.trace_context and r.trace_context.tracestate == "a=1,b=2" for r in requests)
