"""The baseline of a `hybrid` run: the traces of the base run, by case (RUN-11, ADR-0011 D3)."""

from collections.abc import Mapping
from dataclasses import dataclass

from magistrate_contracts import RunArtifact, TraceRef

__all__ = ["Baseline", "BaselineError"]


class BaselineError(ValueError):
    """The baseline cannot be used by this run (another suite)."""


@dataclass(frozen=True, slots=True)
class Baseline:
    run_id: str
    suite: str
    traces: Mapping[tuple[str, int], TraceRef]
    """The `trace_ref` of each (`case_id`, `repetition`) of the baseline that has one."""

    @classmethod
    def from_run(cls, run: RunArtifact) -> "Baseline":
        traces = {
            (result.case_id, result.repetition): result.outcome.trace_ref
            for result in run.cases
            if result.outcome is not None and result.outcome.trace_ref is not None
        }
        return cls(run_id=run.run_id, suite=run.suite, traces=traces)

    def check_suite(self, suite: str) -> None:
        if self.suite != suite:
            msg = (
                f"the baseline run {self.run_id} belongs to suite {self.suite!r}, not to {suite!r}"
            )
            raise BaselineError(msg)

    def trace_for(self, case_id: str, repetition: int) -> TraceRef | None:
        """The trace of the same repetition or, failing that, of the lowest repetition of the
        case that has one; `None` when the baseline has no trace for the case.
        """
        exact = self.traces.get((case_id, repetition))
        if exact is not None:
            return exact
        repetitions = sorted(rep for (case, rep) in self.traces if case == case_id)
        return self.traces[(case_id, repetitions[0])] if repetitions else None
