"""`python -m fake_chronicle eval-case`: the shell transport (CT-04 to CT-06).

stdin: one `CaseRequest`; stdout: one `CaseOutcome`; stderr: logs. Exit code 0 means the case
ran, even when the task failed (`error`); any other code is an infrastructure failure.
"""

import os
import sys
from pathlib import Path

from pydantic import ValidationError

from fake_chronicle.agent import UnknownVariantError, evaluate
from magistrate_contracts import CaseRequest

EXIT_USAGE = 2
EXIT_BAD_REQUEST = 3
EXIT_INFRA = 4


def main(argv: list[str]) -> int:
    if argv != ["eval-case"]:
        print("usage: python -m fake_chronicle eval-case", file=sys.stderr)
        return EXIT_USAGE
    try:
        request = CaseRequest.model_validate_json(sys.stdin.buffer.read())
    except ValidationError as exc:
        print(f"fake-chronicle: invalid CaseRequest: {exc}", file=sys.stderr)
        return EXIT_BAD_REQUEST
    print(f"fake-chronicle: case {request.case.id} in mode {request.mode}", file=sys.stderr)
    try:
        outcome = evaluate(request, Path.cwd(), os.environ)
    except (UnknownVariantError, OSError) as exc:
        print(f"fake-chronicle: {exc}", file=sys.stderr)
        return EXIT_INFRA
    sys.stdout.write(outcome.model_dump_json(exclude_none=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
