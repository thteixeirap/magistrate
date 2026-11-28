"""Make the examples importable as the Python target does: `simple_agent` and `fake_chronicle`."""

import sys
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

for example in (EXAMPLES / "simple-agent", EXAMPLES / "chronicle"):
    if str(example) not in sys.path:
        sys.path.insert(0, str(example))
