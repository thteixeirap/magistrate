"""A thin wrapper over the external `dvc` CLI (DS-05, design D1 and D2, ADR-0013).

DVC is not a dependency of the package: it is looked up in the `PATH` when needed. Everything
goes through the `DvcRunner` port so tests inject a fake and never need DVC nor the network.
The remote lives in the DVC config of the repository; this module only forwards `--remote`.
"""

import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

__all__ = [
    "DvcFailed",
    "DvcNotInstalled",
    "DvcResult",
    "DvcRunner",
    "SubprocessDvc",
    "add",
    "find_repo_root",
    "get_revision",
    "pull",
    "push",
]

INSTALL_HINT = 'install it with `uv tool install "dvc[s3]"` or `uv tool install "dvc[gs]"`'


class DvcNotInstalled(Exception):  # noqa: N818 - names fixed by the design
    """The `dvc` executable is not in the `PATH`."""

    def __init__(self) -> None:
        super().__init__(f"DVC is not installed (`dvc` not found in PATH): {INSTALL_HINT}")


class DvcFailed(Exception):  # noqa: N818 - names fixed by the design
    """`dvc` exited with a non-zero code; `stderr` is what it said (already echoed)."""

    def __init__(self, args: Sequence[str], code: int, stderr: str) -> None:
        self.command = tuple(args)
        self.code = code
        self.stderr = stderr.strip()
        # stderr was already echoed by the runner; repeating it here would print it twice.
        super().__init__(f"`dvc {' '.join(args)}` failed with exit code {code}")


@dataclass(frozen=True, slots=True)
class DvcResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class DvcRunner(Protocol):
    def run(self, args: Sequence[str], cwd: Path) -> DvcResult:
        """Run `dvc <args>` in `cwd`; raises `DvcNotInstalled` when there is no `dvc`."""
        ...


class SubprocessDvc:
    """Runs the real `dvc`. Its output goes to stderr, so a command's `--json` stays clean."""

    def run(self, args: Sequence[str], cwd: Path) -> DvcResult:
        executable = shutil.which("dvc")
        if executable is None:
            raise DvcNotInstalled
        completed = subprocess.run(  # noqa: S603 - fixed executable, no shell
            [executable, *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        for text in (completed.stdout, completed.stderr):
            if text:
                sys.stderr.write(text if text.endswith("\n") else text + "\n")
        return DvcResult(completed.returncode, completed.stdout, completed.stderr)


def _run(runner: DvcRunner, args: Sequence[str], cwd: Path) -> None:
    result = runner.run(args, cwd)
    if result.returncode != 0:
        raise DvcFailed(args, result.returncode, result.stderr)


def add(runner: DvcRunner, root: Path, paths: Sequence[str]) -> None:
    """`dvc add <paths>` in `root` (the config directory); paths are relative to it."""
    _run(runner, ["add", *paths], root)


def _transfer(
    verb: str, runner: DvcRunner, root: Path, paths: Sequence[str], remote: str | None
) -> None:
    remote_args = ["--remote", remote] if remote else []
    _run(runner, [verb, *remote_args, *paths], root)


def push(runner: DvcRunner, root: Path, paths: Sequence[str], remote: str | None = None) -> None:
    """`dvc push [--remote R] <paths>`."""
    _transfer("push", runner, root, paths, remote)


def pull(runner: DvcRunner, root: Path, paths: Sequence[str], remote: str | None = None) -> None:
    """`dvc pull [--remote R] <paths>`."""
    _transfer("pull", runner, root, paths, remote)


def get_revision(runner: DvcRunner, repo_root: Path, path: str, rev: str, dest: Path) -> None:
    """Materialize `path` (relative to the git root) as of `rev` into `dest`, via `dvc get`.

    Works for files kept in git and in DVC; the DVC error (e.g. a missing remote) is raised.
    """
    _run(runner, ["get", ".", path, "--rev", rev, "-o", str(dest)], repo_root)


def find_repo_root(start: Path) -> Path | None:
    """The nearest directory at or above `start` with a `.git` entry, or `None`."""
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None
