"""The port every target adapter implements (design D1).

An adapter knows how to send one `CaseRequest` and classify the answer. It never raises for a
failure of the target: it returns a `TargetResult` from the contracts. The per-attempt timeout,
the retries and the timing belong to the orchestration, which cancels `attempt` on timeout;
adapters release what they hold (processes, connections) when cancelled.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from magistrate_contracts import CaseRequest, TargetResult

__all__ = ["Target", "TargetResponse", "TargetSetupError"]


@dataclass(frozen=True, slots=True)
class TargetResponse:
    """The classified answer of one attempt.

    `diagnostics` is for the person running the suite (the tail of the stderr, a traceback);
    it may contain anything the agent printed, so it never goes into `run.json` (NFR-05).
    """

    result: TargetResult
    diagnostics: str = ""


class TargetSetupError(Exception):
    """The target cannot run any case (missing command, module or function)."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = tuple(problems)
        if not self.problems:
            msg = "TargetSetupError needs at least one problem"
            raise ValueError(msg)
        super().__init__("\n".join(self.problems))


class Target(Protocol):
    """A way of running cases: in process, as a command or over HTTP."""

    async def prepare(self) -> None:
        """Check that the target can run, before the first case; raise `TargetSetupError`."""
        ...

    async def attempt(self, request: CaseRequest) -> TargetResponse:
        """Run one attempt of one case and classify the answer."""
        ...

    async def aclose(self) -> None:
        """Release what `prepare` acquired. Safe to call more than once."""
        ...
