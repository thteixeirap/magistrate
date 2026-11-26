"""Target adapters: Python in process, shell command and HTTP (RUN-01)."""

from collections.abc import Mapping
from pathlib import Path

from magistrate.runner.targets.base import Target, TargetResponse, TargetSetupError
from magistrate.runner.targets.http import HttpTarget
from magistrate.runner.targets.python import PythonTarget, classify_python
from magistrate.runner.targets.shell import ShellTarget
from magistrate_contracts import HttpTarget as HttpTargetConfig
from magistrate_contracts import PythonTarget as PythonTargetConfig
from magistrate_contracts import ShellTarget as ShellTargetConfig
from magistrate_contracts import TargetConfig

__all__ = [
    "HttpTarget",
    "PythonTarget",
    "ShellTarget",
    "Target",
    "TargetResponse",
    "TargetSetupError",
    "classify_python",
    "create_target",
]


def create_target(
    config: TargetConfig,
    root: Path,
    *,
    concurrency: int,
    environ: Mapping[str, str] | None = None,
) -> Target:
    """The adapter for `config`, which must already be interpolated (`resolve_target`)."""
    match config:
        case ShellTargetConfig():
            return ShellTarget(config, root, environ=environ)
        case HttpTargetConfig():
            return HttpTarget(config, concurrency=concurrency)
        case PythonTargetConfig():
            return PythonTarget(config, root)
