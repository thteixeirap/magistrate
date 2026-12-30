"""Exercise the registered adapter without a model key or a network connection."""

import asyncio
import json

import httpx
import pytest
from pydantic import JsonValue

from magistrate.judge.providers import (
    DEFAULT_KEY_ENVS,
    PROVIDERS,
    JudgeProviderError,
    ProviderReply,
)
from tests.judge.test_prompt import request

NAME = "openai-compatible"
VERDICT: dict[str, JsonValue] = {"score": 4, "rationale": "ok"}


def run(responses: list[httpx.Response], seen: list[httpx.Request], base: str) -> ProviderReply:
    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return responses.pop(0)

    provider = PROVIDERS[NAME](
        api_key="fixture",
        timeout_s=2,
        retries=1,
        environ={"OPENAI_BASE_URL": base},
        transport=httpx.MockTransport(handle),
    )
    assert "fixture" not in repr(provider)

    async def complete() -> ProviderReply:
        try:
            return await provider.complete(request("🎨 文本" * 600, model="gpt-6.3-astra"))
        finally:
            await provider.aclose()

    return asyncio.run(complete())


def answer(arguments: str, name: str = "record_verdict") -> httpx.Response:
    call = {"type": "function", "function": {"name": name, "arguments": arguments}}
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"tool_calls": [call]}}],
            "model": "resolved",
            "usage": {"prompt_tokens": 42, "completion_tokens": 13},
        },
    )


@pytest.mark.parametrize(
    "base", ["https://api.deftrouter.com/v1", "http://127.0.0.1:8000/proxy/v1/"]
)
def test_forced_tool_and_usage(base: str) -> None:
    seen: list[httpx.Request] = []
    assert DEFAULT_KEY_ENVS[NAME] == "OPENAI_API_KEY"
    reply = run([answer(json.dumps(VERDICT))], seen, base)
    assert reply == ProviderReply(VERDICT, "resolved", 42, 13)
    [req] = seen
    assert str(req.url) == base.rstrip("/") + "/chat/completions"
    assert req.headers["authorization"] == "Bearer fixture"
    body = json.loads(req.content)
    expected = request("🎨 文本" * 600, model="gpt-6.3-astra")
    assert body["model"] == expected.model
    assert body["messages"] == [
        {"role": "system", "content": expected.system},
        {"role": "user", "content": expected.user},
    ]
    assert body["tool_choice"] == {"type": "function", "function": {"name": "record_verdict"}}
    assert body["tools"][0]["function"]["parameters"] == expected.response_schema


@pytest.mark.parametrize(
    "response",
    [
        answer("{"),
        answer("{}", "unrelated"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, text="invalid"),
    ],
)
def test_missing_or_invalid_call_is_unscored(response: httpx.Response) -> None:
    assert run([response], [], "https://example.org/v1").verdict is None


def test_rejected_key_is_never_retried_or_echoed() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(JudgeProviderError, match="401") as exc:
        run([httpx.Response(401, text="fixture")], seen, "https://example.org/v1")
    assert "fixture" not in str(exc.value)
    assert len(seen) == 1


def test_rate_limit_then_success() -> None:
    seen: list[httpx.Request] = []
    responses = [httpx.Response(429), answer(json.dumps(VERDICT))]
    assert run(responses, seen, "https://example.org/v1").verdict == VERDICT
    assert len(seen) == 2
