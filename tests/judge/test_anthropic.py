"""The `anthropic` provider over `httpx.MockTransport` (llm-judge D10, spec "Provider Anthropic").

No test opens a connection: every request goes to a handler in this file.
"""

import asyncio
import json
import re

import httpx
import pytest
from pydantic import JsonValue

from magistrate.judge.providers import JudgeProviderError
from magistrate.judge.providers.anthropic import API_VERSION, DEFAULT_BASE_URL
from tests.judge.helpers import anthropic_body, anthropic_provider
from tests.judge.test_prompt import request

VERDICT: dict[str, JsonValue] = {"score": 4, "rationale": "ok"}


def ok(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=anthropic_body(VERDICT))


def complete(handler: object, **kwargs: object) -> object:
    provider, _ = anthropic_provider(handler, **kwargs)  # type: ignore[arg-type]

    async def go() -> object:
        try:
            return await provider.complete(request("x"))
        finally:
            await provider.aclose()

    return asyncio.run(go())


def test_request_shape() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return ok(req)

    reply = complete(handler)

    [sent] = seen
    body = json.loads(sent.content)
    assert str(sent.url) == f"{DEFAULT_BASE_URL}/v1/messages"
    assert sent.headers["x-api-key"] == "sk-test-123"
    assert sent.headers["anthropic-version"] == API_VERSION
    assert body["tool_choice"] == {"type": "tool", "name": "record_verdict"}
    assert body["tools"][0]["input_schema"]["properties"]["score"]["maximum"] == 5
    assert body["temperature"] == 0
    assert body["messages"][0]["role"] == "user"
    assert reply.verdict == VERDICT  # type: ignore[attr-defined]
    assert reply.model == "claude-sonnet-5-5-20261015"  # type: ignore[attr-defined]
    assert (reply.input_tokens, reply.output_tokens) == (812, 64)  # type: ignore[attr-defined]


def test_base_url_from_the_environment() -> None:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return ok(req)

    complete(handler, environ={"ANTHROPIC_BASE_URL": "http://proxy.local:8080"})

    assert seen == ["http://proxy.local:8080/v1/messages"]


def test_transient_rate_limit_is_retried() -> None:
    statuses = iter([429, 200])

    def handler(req: httpx.Request) -> httpx.Response:
        status = next(statuses)
        if status == 429:
            return httpx.Response(429, headers={"retry-after": "3"}, json={"error": {}})
        return ok(req)

    provider, waits = anthropic_provider(handler)
    reply = asyncio.run(provider.complete(request("x")))

    assert reply.verdict == VERDICT
    assert len(waits) == 1
    assert waits[0] >= 3


@pytest.mark.parametrize("status", [500, 503, 529])
def test_server_errors_are_retried_until_exhausted(status: int) -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            status, json={"error": {"type": "overloaded_error", "message": "busy"}}
        )

    with pytest.raises(JudgeProviderError, match=rf"anthropic returned {status} after 3 attempts"):
        complete(handler, retries=2)
    assert calls == 3


def test_permanent_error_is_not_retried() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        error = {"type": "invalid_request_error", "message": "max_tokens: too large"}
        return httpx.Response(400, json={"error": error})

    with pytest.raises(JudgeProviderError) as excinfo:
        complete(handler)

    assert calls == 1
    assert str(excinfo.value) == (
        "anthropic returned 400: invalid_request_error: max_tokens: too large"
    )


def test_connection_failures_are_retried() -> None:
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("refused", request=req)
        return ok(req)

    assert complete(handler).verdict == VERDICT  # type: ignore[attr-defined]


def test_exhausted_connection_failures() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(JudgeProviderError, match="anthropic: ReadTimeout after 2 attempt"):
        complete(handler, retries=1)


def test_answer_without_tool_use() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        body = {"model": "m", "content": [{"type": "text", "text": "5/5"}], "usage": {}}
        return httpx.Response(200, json=body)

    reply = complete(handler)

    assert reply.verdict is None  # type: ignore[attr-defined]
    assert reply.input_tokens is None  # type: ignore[attr-defined]


def test_non_json_success_body() -> None:
    reply = complete(lambda _: httpx.Response(200, content=b"<html>"))

    assert reply.verdict is None  # type: ignore[attr-defined]


def test_key_never_appears_in_errors_or_repr() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid x-api-key")

    provider, _ = anthropic_provider(handler)
    with pytest.raises(JudgeProviderError) as excinfo:
        asyncio.run(provider.complete(request("x")))

    assert "sk-test-123" not in str(excinfo.value)
    assert "sk-test-123" not in repr(provider)


@pytest.mark.parametrize(
    ("body", "detail"),
    [({"error": "forbidden"}, "forbidden"), (["denied"], '["denied"]'), ({"x": 1}, '{"x":')],
)
def test_error_body_that_is_not_an_object(body: object, detail: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json=body)

    with pytest.raises(JudgeProviderError, match=rf"anthropic returned 403: {re.escape(detail)}"):
        complete(handler)
