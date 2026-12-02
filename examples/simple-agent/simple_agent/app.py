"""Python target: `target.entrypoint: simple_agent.app:run` in `magistrate.python.yaml`."""

from magistrate_contracts import CaseOutcome, CaseRequest
from simple_agent import degrade, flaky, logic

__all__ = ["run"]


async def run(request: CaseRequest) -> CaseOutcome:
    """Answer one case in process. An exception counts as an infrastructure failure."""
    if flaky.should_fail(request.case.id, request.repetition):
        msg = "injected transient failure"
        raise RuntimeError(msg)
    # The same dict the shell transport writes, validated by the contract.
    return CaseOutcome.model_validate(
        {
            "output": degrade.apply(request.case.input, logic.answer(request.case.input)),
            "usage": logic.usage(request.case.input),
        }
    )
