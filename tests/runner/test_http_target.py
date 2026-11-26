"""HTTP target over `httpx.MockTransport` (design D5): no network is opened."""

import asyncio
import json
from collections.abc import Callable, Coroutine

import httpx
import pytest

from magistrate.runner.targets import HttpTarget
from magistrate_contracts import (
    CaseRequest,
    Executed,
    InfraFailure,
    ProtocolViolation,
    RequestCase,
    TargetResult,
)
from magistrate_contracts import HttpTarget as HttpTargetConfig
from tests.contracts.helpers import VALID_ULID

Handler = Callable[[httpx.Request], Coroutine[None, None, httpx.Response]]

REQUEST = CaseRequest(run_id=VALID_ULID, case=RequestCase(id="c1", input={"q": 1}))


def target(handler: Handler, url: str = "http://agent.test", **config: object) -> HttpTarget:
    return HttpTarget(
        HttpTargetConfig.model_validate({"kind": "http", "url": url, **config}),
        concurrency=4,
        transport=httpx.MockTransport(handler),
    )


def run_attempts(http_target: HttpTarget, count: int = 1) -> list[TargetResult]:
    async def scenario() -> list[TargetResult]:
        await http_target.prepare()
        try:
            return [(await http_target.attempt(REQUEST)).result for _ in range(count)]
        finally:
            await http_target.aclose()
            await http_target.aclose()  # idempotent

    return asyncio.run(scenario())


def test_case_executed_over_http() -> None:
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"output": {"text": "ok"}})

    [result] = run_attempts(target(handler, headers={"Authorization": "Bearer s3cr3t"}))

    assert isinstance(result, Executed)
    assert result.outcome.output == {"text": "ok"}
    assert result.outcome.case_id == "c1"
    [sent] = seen
    assert sent.method == "POST"
    assert str(sent.url) == "http://agent.test/v1/cases:run"
    assert sent.headers["content-type"] == "application/json"
    assert sent.headers["authorization"] == "Bearer s3cr3t"
    assert json.loads(sent.content)["case"]["id"] == "c1"


def test_trailing_slash_in_the_url() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    http_target = target(handler, url="http://localhost:8080/agent/")

    assert http_target.url == "http://localhost:8080/agent/v1/cases:run"


def test_overloaded_server_then_success() -> None:
    statuses = iter([503, 200])

    async def handler(request: httpx.Request) -> httpx.Response:
        status = next(statuses)
        return httpx.Response(status, json={"output": "second"} if status == 200 else None)

    first, second = run_attempts(target(handler), count=2)

    assert isinstance(first, InfraFailure)
    assert first.status == 503
    assert isinstance(second, Executed)
    assert second.outcome.output == "second"


def test_unexpected_status_is_a_protocol_violation() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404)

    [result] = run_attempts(target(handler))

    assert isinstance(result, ProtocolViolation)


def test_connection_refused_is_an_infrastructure_failure() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    [result] = run_attempts(target(handler))

    assert isinstance(result, InfraFailure)
    assert result.detail == "could not reach the target: ConnectError"


def test_slow_server_is_cancelled_by_the_caller_timeout() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200, json={})  # pragma: no cover

    http_target = target(handler)

    async def scenario() -> None:
        await http_target.prepare()
        try:
            async with asyncio.timeout(0.05):
                await http_target.attempt(REQUEST)
        finally:
            await http_target.aclose()

    with pytest.raises(TimeoutError):
        asyncio.run(scenario())


def test_attempt_requires_prepare() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)  # pragma: no cover

    with pytest.raises(RuntimeError, match="prepare"):
        asyncio.run(target(handler).attempt(REQUEST))
