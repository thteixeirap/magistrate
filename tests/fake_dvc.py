"""A `DvcRunner` that records the calls; no `dvc`, no network."""

from collections.abc import Callable, Sequence
from pathlib import Path

from magistrate.dvc import DvcResult


class FakeDvc:
    def __init__(
        self,
        result: DvcResult | None = None,
        on_run: Callable[[Sequence[str], Path], None] | None = None,
    ) -> None:
        self.calls: list[tuple[tuple[str, ...], Path]] = []
        self.result = result or DvcResult(0)
        self.on_run = on_run

    def run(self, args: Sequence[str], cwd: Path) -> DvcResult:
        self.calls.append((tuple(args), cwd))
        if self.on_run is not None:
            self.on_run(args, cwd)
        return self.result
