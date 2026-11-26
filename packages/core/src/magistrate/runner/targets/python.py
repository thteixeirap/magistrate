"""Python target: an `async def` called in process with the `CaseRequest` (design D6).

The function follows the same classification rules as the transports: an invalid return value
is a protocol violation, and an exception is an infrastructure failure (the in-process
equivalent of a crash), eligible for retry.
"""

import importlib
import inspect
import os
import sys
import traceback
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

from pydantic import ValidationError

from magistrate.runner.targets.base import TargetResponse, TargetSetupError
from magistrate_contracts import (
    CaseOutcome,
    CaseRequest,
    Executed,
    InfraFailure,
    ProtocolViolation,
    TargetResult,
)
from magistrate_contracts import PythonTarget as PythonTargetConfig

__all__ = ["PythonTarget", "TargetFunction", "classify_python"]

TargetFunction = Callable[[CaseRequest], Awaitable[object]]


def classify_python(request: CaseRequest, value: object) -> TargetResult:
    """`Executed` for a valid `CaseOutcome` of this case, else `ProtocolViolation`."""
    if isinstance(value, CaseOutcome):
        outcome = value
    else:
        try:
            outcome = CaseOutcome.model_validate(value)
        except ValidationError as exc:
            # Only locations and messages: the input values may hold data of the case.
            errors = "; ".join(
                f"{'.'.join(str(part) for part in error['loc']) or '(root)'}: {error['msg']}"
                for error in exc.errors()
            )
            return ProtocolViolation(
                f"target returned a {type(value).__name__} that is not a valid CaseOutcome: "
                f"{errors}"
            )
    expected = request.case.id
    if outcome.case_id is None:
        return Executed(outcome.model_copy(update={"case_id": expected}))
    if outcome.case_id != expected:
        return ProtocolViolation(
            f"outcome case_id {outcome.case_id!r} does not match the request case {expected!r}"
        )
    return Executed(outcome)


class PythonTarget:
    """Imports `module:attribute` with the config directory importable."""

    def __init__(self, config: PythonTargetConfig, root: Path) -> None:
        self._entrypoint = config.entrypoint
        self._root = os.fspath(root)
        self._added_to_path = False
        self._function: TargetFunction | None = None

    async def prepare(self) -> None:
        module_name, attribute = self._entrypoint.split(":")
        if self._root not in sys.path:
            sys.path.insert(0, self._root)
            self._added_to_path = True
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            raise TargetSetupError(
                [f"cannot import target.entrypoint {self._entrypoint}: {type(exc).__name__}: {exc}"]
            ) from exc
        function = getattr(module, attribute, None)
        if function is None:
            raise TargetSetupError(
                [f"target.entrypoint {self._entrypoint}: module has no attribute {attribute!r}"]
            )
        if not inspect.iscoroutinefunction(function):
            raise TargetSetupError(
                [
                    f"target.entrypoint {self._entrypoint} must be an async function "
                    "(`async def`); run synchronous agents with a shell target"
                ]
            )
        self._function = cast("TargetFunction", function)

    async def attempt(self, request: CaseRequest) -> TargetResponse:
        if self._function is None:
            msg = "prepare() must run before attempt()"
            raise RuntimeError(msg)
        try:
            value = await self._function(request)
        except Exception as exc:
            # The type only: the message may hold data of the case. The traceback is shown to
            # the person running the suite, never written to run.json.
            return TargetResponse(
                InfraFailure(f"target raised {type(exc).__name__}"),
                diagnostics=traceback.format_exc(),
            )
        return TargetResponse(classify_python(request, value))

    async def aclose(self) -> None:
        if self._added_to_path:
            with_root = [entry for entry in sys.path if entry != self._root]
            sys.path[:] = with_root
            self._added_to_path = False
