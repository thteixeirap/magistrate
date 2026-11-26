"""`${NAME}` interpolation in `target.env` and `target.headers` (design D9).

Only those two fields are interpolated. The resolved values are secrets: they only reach the
adapters, never the `config_hash`, the `run.json` or a message. Errors name the variable and the
field, never a value.
"""

import re
from collections.abc import Iterable, Mapping

from magistrate_contracts import HttpTarget, PythonTarget, ShellTarget, TargetConfig

__all__ = ["InterpolationError", "interpolate", "resolve_target"]

_TOKEN = re.compile(r"\$\$\{|\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)\}|\$\{")


class InterpolationError(Exception):
    """One or more references could not be resolved; `problems` has one line each."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = tuple(problems)
        if not self.problems:
            msg = "InterpolationError needs at least one problem"
            raise ValueError(msg)
        super().__init__("\n".join(self.problems))


def _interpolate(value: str, environ: Mapping[str, str], field: str) -> tuple[str, list[str]]:
    problems: list[str] = []

    def replace(match: re.Match[str]) -> str:
        text = match.group(0)
        if text == "$${":
            return "${"
        name = match.group("name")
        if name is None:
            problems.append(
                f"{field}: malformed reference at position {match.start() + 1}; "
                "write ${NAME} for a variable or $${ for a literal ${"
            )
            return text
        if name not in environ:
            problems.append(f"{field}: environment variable {name} is not set")
            return text
        return environ[name]

    return _TOKEN.sub(replace, value), problems


def interpolate(value: str, environ: Mapping[str, str], field: str) -> str:
    """Resolve every reference in `value`; raise `InterpolationError` naming `field`."""
    resolved, problems = _interpolate(value, environ, field)
    if problems:
        raise InterpolationError(problems)
    return resolved


def _resolve_mapping(
    values: Mapping[str, str], environ: Mapping[str, str], field: str, problems: list[str]
) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for key, value in values.items():
        resolved[key], found = _interpolate(value, environ, f"{field}.{key}")
        problems.extend(found)
    return resolved


def resolve_target(target: TargetConfig, environ: Mapping[str, str]) -> TargetConfig:
    """A copy of `target` with `env` and `headers` resolved; every problem raised together."""
    problems: list[str] = []
    resolved: TargetConfig
    match target:
        case ShellTarget():
            env = _resolve_mapping(target.env, environ, "target.env", problems)
            resolved = target.model_copy(update={"env": env})
        case HttpTarget():
            headers = _resolve_mapping(target.headers, environ, "target.headers", problems)
            resolved = target.model_copy(update={"headers": headers})
        case PythonTarget():
            resolved = target
    if problems:
        raise InterpolationError(problems)
    return resolved
