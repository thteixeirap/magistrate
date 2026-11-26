"""Token bucket (design D8), on a fake clock."""

import asyncio

import pytest

from magistrate.runner.ratelimit import TokenBucket
from tests.runner.helpers import FakeClock


async def start_times(bucket: TokenBucket, clock: FakeClock, count: int) -> list[float]:
    times: list[float] = []

    async def one() -> None:
        await bucket.acquire()
        times.append(clock.monotonic())

    await asyncio.gather(*(one() for _ in range(count)))
    return sorted(times)


def test_burst_then_steady_rate() -> None:
    clock = FakeClock()
    bucket = TokenBucket(5, clock)

    times = asyncio.run(start_times(bucket, clock, 20))

    assert bucket.burst == 5
    assert times[:5] == [0, 0, 0, 0, 0]
    assert times[5] == pytest.approx(0.2)
    # Scenario "Limite por segundo": 20 starts at 5/s span at least 3 s.
    assert times[-1] - times[0] >= 3 - 1e-9


def test_rate_below_one_has_a_burst_of_one() -> None:
    clock = FakeClock()
    bucket = TokenBucket(0.5, clock)

    times = asyncio.run(start_times(bucket, clock, 3))

    assert bucket.burst == 1
    assert times == pytest.approx([0, 2, 4])


def test_tokens_refill_while_idle() -> None:
    clock = FakeClock()
    bucket = TokenBucket(2, clock)

    async def scenario() -> list[float]:
        await start_times(bucket, clock, 2)
        clock.now += 10
        return await start_times(bucket, clock, 2)

    assert asyncio.run(scenario()) == [10, 10]


def test_rate_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        TokenBucket(0, FakeClock())
