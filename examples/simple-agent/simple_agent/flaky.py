"""Injected transient failures, to exercise the runner's retries (design D12).

With `SIMPLE_AGENT_FLAKY_DIR` and `SIMPLE_AGENT_FLAKY_RATE` set, the first attempt of a fraction
of the (case, repetition) pairs fails as an infrastructure failure; the next attempt runs. The
choice comes from a hash of the pair, so it is the same in every run; a marker file in the
directory is what tells the first attempt from the next ones, even across processes.
"""

import hashlib
import os
from collections.abc import Mapping
from pathlib import Path

__all__ = ["DIR_VARIABLE", "RATE_VARIABLE", "is_chosen", "should_fail"]

DIR_VARIABLE = "SIMPLE_AGENT_FLAKY_DIR"
RATE_VARIABLE = "SIMPLE_AGENT_FLAKY_RATE"


def is_chosen(case_id: str, repetition: int, rate: float) -> bool:
    """Whether the pair is one of the `rate` fraction that fails once."""
    digest = hashlib.sha256(f"{case_id}:{repetition}".encode()).digest()
    return int.from_bytes(digest[:8]) / 2**64 < rate


def should_fail(case_id: str, repetition: int, environ: Mapping[str, str] | None = None) -> bool:
    """True on the first attempt of a chosen pair; records the attempt in the marker directory."""
    environ = os.environ if environ is None else environ
    directory = environ.get(DIR_VARIABLE)
    rate = float(environ.get(RATE_VARIABLE, "0"))
    if not directory or not is_chosen(case_id, repetition, rate):
        return False
    marker = Path(directory) / f"{case_id}.{repetition}.failed"
    try:
        marker.touch(exist_ok=False)  # atomic: only one attempt creates it
    except FileExistsError:
        return False
    return True
