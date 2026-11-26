"""`${NAME}` interpolation (design D9)."""

import pytest

from magistrate.runner.env import InterpolationError, interpolate, resolve_target
from magistrate_contracts import HttpTarget, PythonTarget, ShellTarget

ENVIRON = {"AGENT_TOKEN": "s3cr3t", "HOME": "/home/me", "EMPTY": ""}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Bearer ${AGENT_TOKEN}", "Bearer s3cr3t"),
        ("$${HOME}", "${HOME}"),
        ("$$${HOME}", "$${HOME}"),
        ("${HOME}/${HOME}", "/home/me//home/me"),
        ("no references", "no references"),
        ("$HOME and $", "$HOME and $"),
        ("${EMPTY}", ""),
    ],
)
def test_references_are_resolved(value: str, expected: str) -> None:
    assert interpolate(value, ENVIRON, "target.env.X") == expected


def test_missing_variable_is_named_with_the_field() -> None:
    with pytest.raises(InterpolationError) as excinfo:
        interpolate("${NAO_DEFINIDA}", ENVIRON, "target.env.KEY")

    assert excinfo.value.problems == (
        "target.env.KEY: environment variable NAO_DEFINIDA is not set",
    )


@pytest.mark.parametrize("value", ["${", "${HOME", "${1ABC}", "${A-B}", "x ${ y"])
def test_malformed_reference_is_an_error(value: str) -> None:
    with pytest.raises(InterpolationError, match=r"target\.env\.X: malformed reference"):
        interpolate(value, ENVIRON, "target.env.X")


def test_shell_env_is_resolved_and_the_rest_is_not() -> None:
    target = ShellTarget(
        kind="shell",
        command=["agent", "${HOME}"],
        cwd="${HOME}",
        env={"KEY": "${AGENT_TOKEN}", "TEMPLATE": "$${HOME}"},
    )

    resolved = resolve_target(target, ENVIRON)

    assert isinstance(resolved, ShellTarget)
    assert resolved.env == {"KEY": "s3cr3t", "TEMPLATE": "${HOME}"}
    assert resolved.command == ["agent", "${HOME}"]
    assert resolved.cwd == "${HOME}"
    assert target.env["KEY"] == "${AGENT_TOKEN}"


def test_http_headers_are_resolved_and_the_url_is_not() -> None:
    target = HttpTarget(
        kind="http",
        url="http://localhost/${HOME}",
        headers={"Authorization": "Bearer ${AGENT_TOKEN}"},
    )

    resolved = resolve_target(target, ENVIRON)

    assert isinstance(resolved, HttpTarget)
    assert resolved.headers == {"Authorization": "Bearer s3cr3t"}
    assert resolved.url == "http://localhost/${HOME}"


def test_python_target_is_unchanged() -> None:
    target = PythonTarget(kind="python", entrypoint="agent:run")

    assert resolve_target(target, {}) is target


def test_every_problem_is_reported_without_values() -> None:
    target = ShellTarget(
        kind="shell", command=["agent"], env={"A": "${MISSING_A}", "B": "${", "C": "${HOME}"}
    )

    with pytest.raises(InterpolationError) as excinfo:
        resolve_target(target, ENVIRON)

    problems = excinfo.value.problems
    assert len(problems) == 2
    assert problems[0] == "target.env.A: environment variable MISSING_A is not set"
    assert problems[1].startswith("target.env.B: malformed reference")
    assert all("/home/me" not in problem for problem in problems)


def test_error_needs_a_problem() -> None:
    with pytest.raises(ValueError, match="at least one"):
        InterpolationError([])
