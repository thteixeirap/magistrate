"""The target port (design D1)."""

import pytest

from magistrate.runner.targets import TargetSetupError


def test_setup_error_keeps_every_problem() -> None:
    error = TargetSetupError(["command not found: agent", "cwd does not exist: x"])

    assert error.problems == ("command not found: agent", "cwd does not exist: x")
    assert str(error) == "command not found: agent\ncwd does not exist: x"


def test_setup_error_needs_a_problem() -> None:
    with pytest.raises(ValueError, match="at least one"):
        TargetSetupError([])
