"""Judge providers for `live` mode. Only `anthropic` for now (llm-judge, out of scope: others)."""

from collections.abc import Callable, Mapping
from types import MappingProxyType

from magistrate.judge.providers.anthropic import DEFAULT_API_KEY_ENV, AnthropicProvider
from magistrate.judge.providers.base import JudgeProvider, JudgeProviderError, ProviderReply

__all__ = [
    "DEFAULT_KEY_ENVS",
    "PROVIDERS",
    "AnthropicProvider",
    "JudgeProvider",
    "JudgeProviderError",
    "ProviderFactory",
    "ProviderReply",
]

ProviderFactory = Callable[..., JudgeProvider]

PROVIDERS: Mapping[str, ProviderFactory] = MappingProxyType({"anthropic": AnthropicProvider})
"""Provider name -> factory taking `api_key`, `timeout_s`, `retries` and `environ`."""

DEFAULT_KEY_ENVS: Mapping[str, str] = MappingProxyType({"anthropic": DEFAULT_API_KEY_ENV})
