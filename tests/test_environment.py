"""The suite runs without LLM provider credentials."""

import os

import pytest


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "OPENAI_API_KEY"])
def test_provider_api_key_is_unset_during_the_suite(name: str) -> None:
    assert name not in os.environ, f"{name} is visible to tests; conftest must remove it"
