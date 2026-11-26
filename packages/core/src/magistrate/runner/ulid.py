"""ULID generation for `run_id` (design D10): 48 bits of milliseconds + 80 random bits."""

import random
from datetime import datetime

__all__ = ["new_ulid"]

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_ulid(now: datetime, rng: random.Random) -> str:
    """The canonical 26-character ULID for `now` (timezone-aware) with randomness from `rng`."""
    milliseconds = int(now.timestamp() * 1000)
    if not 0 <= milliseconds < 2**48:
        msg = f"timestamp out of the ULID range: {now.isoformat()}"
        raise ValueError(msg)
    value = (milliseconds << 80) | rng.getrandbits(80)
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))
