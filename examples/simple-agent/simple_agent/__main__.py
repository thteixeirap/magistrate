"""Shell target: `python -m simple_agent`, the shell transport with the standard library only.

Reads one `CaseRequest` from stdin and writes one `CaseOutcome` to stdout; logs go to stderr.
It imports nothing from Magistrate on purpose: this is what a target in another repository
(or another language) has to do.
"""

import json
import sys

from simple_agent import degrade, flaky, logic


def main() -> int:
    request = json.load(sys.stdin)
    case = request["case"]
    print(f"simple-agent: case {case['id']}", file=sys.stderr)
    if flaky.should_fail(case["id"], int(request.get("repetition", 0))):
        print("simple-agent: injected transient failure", file=sys.stderr)
        return 1
    outcome = {
        "case_id": case["id"],
        "output": degrade.apply(case["input"], logic.answer(case["input"])),
        "usage": logic.usage(case["input"]),
    }
    json.dump(outcome, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
