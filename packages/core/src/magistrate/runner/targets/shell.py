"""Shell transport: `CaseRequest` on stdin, `CaseOutcome` on stdout (CT-04, CT-06, design D4).

The target runs in a process group of its own, and the whole group is terminated when the
attempt ends for any reason (success, timeout, cancellation), so that no descendant of the
target outlives its attempt and keeps spending tokens. Like `subprocess.communicate`, stdout is
read until EOF: a descendant that keeps the pipe open holds the attempt until the timeout.
"""

import asyncio
import contextlib
import os
import shutil
import signal
from collections.abc import Mapping
from pathlib import Path

from magistrate.runner.targets.base import TargetResponse, TargetSetupError
from magistrate_contracts import CaseRequest, ProtocolViolation, TargetResult, classify_shell
from magistrate_contracts import ShellTarget as ShellTargetConfig

__all__ = [
    "KILL_GRACE_S",
    "STDERR_TAIL_BYTES",
    "STDOUT_LIMIT_BYTES",
    "ShellTarget",
    "trace_environment",
]

STDOUT_LIMIT_BYTES = 16 * 1024 * 1024
STDERR_TAIL_BYTES = 4096
KILL_GRACE_S = 5.0
_CHUNK = 64 * 1024
_POLL_S = 0.02
_TAIL_WAIT_S = 0.5


def trace_environment(env: Mapping[str, str], request: CaseRequest) -> dict[str, str]:
    """`env` with `TRACEPARENT`/`TRACESTATE` of the attempt on top (RUN-05, ADR-0010).

    Without a `tracestate`, `TRACESTATE` is removed: a stale one would not match the parent.
    """
    result = {
        name: value for name, value in env.items() if name not in {"TRACEPARENT", "TRACESTATE"}
    }
    context = request.trace_context
    if context is not None:
        result["TRACEPARENT"] = context.traceparent
        if context.tracestate is not None:
            result["TRACESTATE"] = context.tracestate
    return result


class ShellTarget:
    """Runs `target.command` once per attempt. `config` must already be interpolated."""

    def __init__(
        self,
        config: ShellTargetConfig,
        root: Path,
        *,
        environ: Mapping[str, str] | None = None,
        stdout_limit: int = STDOUT_LIMIT_BYTES,
        kill_grace_s: float = KILL_GRACE_S,
    ) -> None:
        self._config = config
        self._root = root
        self._environ = dict(os.environ if environ is None else environ)
        self._stdout_limit = stdout_limit
        self._kill_grace_s = kill_grace_s
        self._argv: list[str] = []
        self._cwd = root
        self._env: dict[str, str] = {}

    async def prepare(self) -> None:
        if not hasattr(os, "killpg"):
            raise TargetSetupError(["the shell target needs POSIX process groups (macOS or Linux)"])
        cwd = self._root / self._config.cwd if self._config.cwd is not None else self._root
        if not cwd.is_dir():
            raise TargetSetupError([f"target.cwd is not a directory: {cwd}"])
        env = self._environ | self._config.env
        executable = self._resolve_executable(self._config.command[0], cwd, env)
        self._cwd = cwd
        self._env = env
        self._argv = [executable, *self._config.command[1:]]

    @staticmethod
    def _resolve_executable(name: str, cwd: Path, env: Mapping[str, str]) -> str:
        if "/" in name:
            path = cwd / name
            if not path.is_file() or not os.access(path, os.X_OK):
                raise TargetSetupError([f"target command is not an executable file: {path}"])
            # Absolute, but symlinks kept: a venv's `python` is a symlink, and following it to
            # the base interpreter would run the target outside its venv.
            return os.path.abspath(path)
        found = shutil.which(name, path=env.get("PATH"))
        if found is None:
            raise TargetSetupError([f"target command not found on PATH: {name}"])
        return found

    async def attempt(self, request: CaseRequest) -> TargetResponse:
        if not self._argv:
            msg = "prepare() must run before attempt()"
            raise RuntimeError(msg)
        process = await asyncio.create_subprocess_exec(
            *self._argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self._cwd,
            env=trace_environment(self._env, request),
            start_new_session=True,
        )
        stderr = bytearray()
        writer = asyncio.create_task(_write_stdin(process, request.model_dump_json().encode()))
        drainer = asyncio.create_task(_drain_tail(process, stderr))
        try:
            stdout = await _read_limited(process, self._stdout_limit)
            if stdout is None:
                result: TargetResult = ProtocolViolation(
                    f"stdout exceeds {self._stdout_limit} bytes; "
                    "stdout must contain only the CaseOutcome JSON"
                )
            else:
                result = classify_shell(request, await process.wait(), stdout)
        finally:
            await self._terminate_group(process)
            # The pipes close with the group; give stderr a moment to deliver its last bytes.
            await asyncio.wait({drainer}, timeout=_TAIL_WAIT_S)
            for task in (writer, drainer):
                task.cancel()
            await asyncio.gather(writer, drainer, return_exceptions=True)
        return TargetResponse(result, diagnostics=bytes(stderr).decode("utf-8", "replace"))

    async def _terminate_group(self, process: asyncio.subprocess.Process) -> None:
        """SIGTERM to the group, SIGKILL after the grace period; then reap the leader."""
        pgid = process.pid
        if _group_alive(pgid):
            _signal_group(pgid, signal.SIGTERM)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + self._kill_grace_s
            # No event tells when a process group is gone: polling is the only way.
            while _group_alive(pgid) and loop.time() < deadline:  # noqa: ASYNC110
                await asyncio.sleep(_POLL_S)
            if _group_alive(pgid):
                _signal_group(pgid, signal.SIGKILL)
        await process.wait()

    async def aclose(self) -> None:
        return None


async def _write_stdin(process: asyncio.subprocess.Process, data: bytes) -> None:
    stdin = process.stdin
    if stdin is None:  # pragma: no cover - always a pipe here
        return
    try:
        stdin.write(data)
        await stdin.drain()
    except (BrokenPipeError, ConnectionResetError):
        pass  # The target closed its stdin early: its answer decides the result.
    finally:
        stdin.close()


async def _read_limited(process: asyncio.subprocess.Process, limit: int) -> bytes | None:
    """The whole stdout, or `None` as soon as it exceeds `limit` bytes."""
    stdout = process.stdout
    if stdout is None:  # pragma: no cover - always a pipe here
        return b""
    data = bytearray()
    while chunk := await stdout.read(_CHUNK):
        data += chunk
        if len(data) > limit:
            return None
    return bytes(data)


async def _drain_tail(process: asyncio.subprocess.Process, tail: bytearray) -> None:
    """Read stderr to the end, so the target never blocks on a full pipe; keep the tail."""
    stderr = process.stderr
    if stderr is None:  # pragma: no cover - always a pipe here
        return
    while chunk := await stderr.read(_CHUNK):
        tail += chunk
        del tail[:-STDERR_TAIL_BYTES]


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover - the pgid was reused by another user
        return False
    return True


def _signal_group(pgid: int, signum: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, signum)
