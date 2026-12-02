"""An injected defect, to give the pairwise judge something to find (pairwise-judge change).

With `SIMPLE_AGENT_DEGRADE=args`, the agent gets the `order_id` wrong in part of the refunds:
the id is replaced by the next order number. The choice comes from a hash of the message, so it
is the same in every run and in both transports (the shell target inherits the variable).
"""

import hashlib
import os
from collections.abc import Mapping

__all__ = ["VARIABLE", "apply", "is_chosen"]

VARIABLE = "SIMPLE_AGENT_DEGRADE"
RATE = 0.5


def is_chosen(message: str) -> bool:
    digest = hashlib.sha256(message.encode()).digest()
    return int.from_bytes(digest[:8]) / 2**64 < RATE


def apply(
    case_input: Mapping[str, object],
    output: dict[str, object],
    environ: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """`output`, with a wrong `order_id` when the defect is on and the message is chosen."""
    environ = os.environ if environ is None else environ
    args = output.get("args")
    if (
        environ.get(VARIABLE) != "args"
        or output.get("tool") != "create_refund"
        or not isinstance(args, dict)
        or "order_id" not in args
        or not is_chosen(str(case_input.get("message", "")))
    ):
        return output
    wrong = str(int(str(args["order_id"])) + 1)
    return {**output, "args": {**args, "order_id": wrong}}
