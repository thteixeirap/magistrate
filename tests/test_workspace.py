"""The workspace members install, import and report consistent versions."""

import importlib
from importlib.metadata import version

import pytest


@pytest.mark.parametrize(
    ("module_name", "distribution"),
    [
        ("magistrate", "magistrate"),
        ("magistrate_contracts", "magistrate-contracts"),
        ("magistrate_api", "magistrate-api"),
    ],
)
def test_member_version_matches_distribution_metadata(module_name: str, distribution: str) -> None:
    module = importlib.import_module(module_name)

    assert module.__version__ == version(distribution)
