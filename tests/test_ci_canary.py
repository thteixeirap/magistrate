"""Deliberately failing test to prove CI goes red (bootstrap-monorepo task 5.3)."""


def test_ci_turns_red() -> None:
    assert 1 + 1 == 3
