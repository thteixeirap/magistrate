"""The `anthropic` judge provider: the Messages API over httpx, no SDK (llm-judge D10).

The verdict comes from a forced tool call (`tool_choice` on the verdict tool), read
defensively: the first `tool_use` block with the tool's name. 429, 5xx, timeouts and connection
failures are retried with exponential backoff and full jitter (`retry-after` respected when
longer); any other 4xx is a `JudgeProviderError` at once. The key lives only in the request
headers, never in a message or a `repr`.
"""

import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping
from typing import Final

import httpx
from pydantic import JsonValue

from magistrate.judge.prompt import VERDICT_TOOL, JudgeRequest
from magistrate.judge.providers.base import JudgeProviderError, ProviderReply
from magistrate.runner.retry import RetryPolicy

__all__ = [
    "API_VERSION",
    "BASE_URL_ENV",
    "DEFAULT_API_KEY_ENV",
    "DEFAULT_BASE_URL",
    "AnthropicProvider",
]

DEFAULT_API_KEY_ENV: Final = "ANTHROPIC_API_KEY"
BASE_URL_ENV: Final = "ANTHROPIC_BASE_URL"
DEFAULT_BASE_URL: Final = "https://api.anthropic.com"
API_VERSION: Final = "2023-06-01"
_MAX_DETAIL = 160


def _retryable(status: int) -> bool:
    return status == 429 or status >= 500


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        detail = f"{error.get('type', 'error')}: {error.get('message', '')}".strip(": ")
    elif error is not None:
        detail = str(error)
    else:
        detail = response.text
    detail = " ".join(detail.split())
    return detail if len(detail) <= _MAX_DETAIL else detail[: _MAX_DETAIL - 1] + "…"


def _reply(body: object) -> ProviderReply:
    if not isinstance(body, dict):
        return ProviderReply(verdict=None, model=None)
    verdict: JsonValue | None = None
    for block in body.get("content") or []:
        is_verdict = isinstance(block, dict) and block.get("type") == "tool_use"
        if is_verdict and block.get("name") == VERDICT_TOOL:
            verdict = block.get("input")
            break
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    assert isinstance(usage, dict)

    def tokens(key: str) -> int | None:
        value = usage.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    model = body.get("model")
    return ProviderReply(
        verdict=verdict,
        model=model if isinstance(model, str) and model else None,
        input_tokens=tokens("input_tokens"),
        output_tokens=tokens("output_tokens"),
    )


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_s: float,
        retries: int,
        environ: Mapping[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
        rng: random.Random | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._headers = {
            "x-api-key": api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        self._base_url = environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL
        self._timeout = timeout_s
        self._policy = RetryPolicy(retries)
        self._transport = transport
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not a secret
        self._sleep = sleep or asyncio.sleep
        self._client: httpx.AsyncClient | None = None

    def __repr__(self) -> str:
        return f"AnthropicProvider(base_url={self._base_url!r})"

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            )
        return self._client

    @staticmethod
    def payload(request: JudgeRequest) -> dict[str, JsonValue]:
        return {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "system": request.system,
            "messages": [{"role": "user", "content": request.user}],
            "tools": [
                {
                    "name": VERDICT_TOOL,
                    "description": "Record the score and the rationale of the evaluation.",
                    "input_schema": request.response_schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": VERDICT_TOOL},
        }

    async def complete(self, request: JudgeRequest, /) -> ProviderReply:
        payload = self.payload(request)
        attempt = 0
        while True:
            attempt += 1
            try:
                response = await self._http().post(
                    "/v1/messages", json=payload, headers=self._headers
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt >= self._policy.max_attempts:
                    msg = f"anthropic: {type(exc).__name__} after {attempt} attempt(s)"
                    raise JudgeProviderError(msg) from None
                await self._wait(attempt, None)
                continue
            if response.is_success:
                try:
                    return _reply(response.json())
                except ValueError:
                    return ProviderReply(verdict=None, model=None)
            status = response.status_code
            if _retryable(status) and attempt < self._policy.max_attempts:
                await self._wait(attempt, _retry_after(response))
                continue
            suffix = f" after {attempt} attempts" if attempt > 1 else ""
            msg = f"anthropic returned {status}{suffix}: {_error_detail(response)}"
            raise JudgeProviderError(msg)

    async def _wait(self, failed_attempt: int, retry_after: float | None) -> None:
        delay = self._policy.delay(failed_attempt, self._rng)
        if retry_after is not None:
            delay = max(delay, min(retry_after, self._policy.cap))
        await self._sleep(delay)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
