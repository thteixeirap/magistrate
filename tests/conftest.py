"""Suite-wide fixtures."""

import pytest

# Provider keys a test could silently depend on. Tests never call a real LLM, so the suite
# runs without them locally exactly as it does in CI.
PROVIDER_API_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def _no_provider_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in PROVIDER_API_KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _journals_in_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The journal of every CLI run goes to a temporary directory, never to the checkout."""
    from magistrate import cli_run

    monkeypatch.setattr(cli_run, "JOURNAL_RUNS_DIR", tmp_path_factory.mktemp("journals"))
