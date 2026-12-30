"""Chat Completions judge. Only a forced verdict tool call can supply a score."""

import asyncio
import contextlib
import json
import random
from collections.abc import Mapping
from typing import Final

import httpx

from magistrate.judge.prompt import VERDICT_TOOL, JudgeRequest
from magistrate.judge.providers.base import JudgeProviderError, ProviderReply
from magistrate.runner.retry import RetryPolicy

DEFAULT_API_KEY_ENV: Final = "OPENAI_API_KEY"


def _reply(body: object) -> ProviderReply:
    if not isinstance(body, dict):
        return ProviderReply(None, None)
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    calls = message.get("tool_calls") if isinstance(message, dict) else None
    verdict = None
    for call in calls if isinstance(calls, list) else []:
        if not isinstance(call, dict) or call.get("type") != "function":
            continue
        fn = call.get("function")
        if isinstance(fn, dict) and fn.get("name") == VERDICT_TOOL:
            args = fn.get("arguments")
            if isinstance(args, str):
                with contextlib.suppress(ValueError):
                    verdict = json.loads(args)
            break

    usage = body.get("usage")

    def tokens(key: str) -> int | None:
        value = usage.get(key) if isinstance(usage, dict) else None
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    model = body.get("model")
    return ProviderReply(
        verdict,
        model if isinstance(model, str) and model else None,
        tokens("prompt_tokens"),
        tokens("completion_tokens"),
    )


class OpenAICompatibleProvider:
    name = "openai-compatible"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_s: float,
        retries: int,
        environ: Mapping[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        base = environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self._http = httpx.AsyncClient(
            base_url=base,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )
        self._policy = RetryPolicy(retries)
        self._rng = random.Random()  # noqa: S311 - backoff jitter

    async def complete(self, request: JudgeRequest, /) -> ProviderReply:
        payload = {
            "model": request.model,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": VERDICT_TOOL,
                        "description": "Record the score and the rationale of the evaluation.",
                        "parameters": request.response_schema,
                    },
                }
            ],
            "tool_choice": {"type": "function", "function": {"name": VERDICT_TOOL}},
        }
        attempt = 0
        while True:
            attempt += 1
            retry_after = 0.0
            try:
                response = await self._http.post("chat/completions", json=payload)
            except httpx.TransportError as exc:
                if attempt >= self._policy.max_attempts:
                    raise JudgeProviderError(f"{self.name}: {type(exc).__name__}") from None
            else:
                if response.is_success:
                    try:
                        return _reply(response.json())
                    except ValueError:
                        return ProviderReply(None, None)
                status = response.status_code
                if (status != 429 and status < 500) or attempt >= self._policy.max_attempts:
                    # A gateway may echo credentials or private evaluation data in its body.
                    raise JudgeProviderError(f"{self.name} returned {status}")
                with contextlib.suppress(ValueError):
                    retry_after = float(response.headers.get("retry-after", "0"))
            delay = self._policy.delay(attempt, self._rng)
            await asyncio.sleep(max(delay, min(retry_after, self._policy.cap)))

    async def aclose(self) -> None:
        await self._http.aclose()
