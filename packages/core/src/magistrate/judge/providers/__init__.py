"""Judge providers for `live` mode."""

from collections.abc import Callable, Mapping
from types import MappingProxyType

from magistrate.judge.providers.anthropic import DEFAULT_API_KEY_ENV, AnthropicProvider
from magistrate.judge.providers.base import JudgeProvider, JudgeProviderError, ProviderReply
from magistrate.judge.providers.openai_compatible import (
    DEFAULT_API_KEY_ENV as OPENAI_KEY_ENV,
)
from magistrate.judge.providers.openai_compatible import OpenAICompatibleProvider

__all__ = [
    "DEFAULT_KEY_ENVS",
    "PROVIDERS",
    "AnthropicProvider",
    "JudgeProvider",
    "JudgeProviderError",
    "OpenAICompatibleProvider",
    "ProviderFactory",
    "ProviderReply",
]

ProviderFactory = Callable[..., JudgeProvider]

PROVIDERS: Mapping[str, ProviderFactory] = MappingProxyType(
    {"anthropic": AnthropicProvider, "openai-compatible": OpenAICompatibleProvider}
)
"""Provider name -> factory taking `api_key`, `timeout_s`, `retries` and `environ`."""

DEFAULT_KEY_ENVS: Mapping[str, str] = MappingProxyType(
    {"anthropic": DEFAULT_API_KEY_ENV, "openai-compatible": OPENAI_KEY_ENV}
)
