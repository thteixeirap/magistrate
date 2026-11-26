"""Make `examples/simple-agent` importable as `simple_agent`, as the Python target does."""

import sys
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "simple-agent"

if str(EXAMPLE) not in sys.path:
    sys.path.insert(0, str(EXAMPLE))
