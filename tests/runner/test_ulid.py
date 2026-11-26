"""ULID generation (design D10)."""

import random
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import TypeAdapter

from magistrate.runner.ulid import new_ulid
from magistrate_contracts._base import Ulid

ULID: TypeAdapter[str] = TypeAdapter(Ulid)
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def test_ulid_is_valid_for_the_contracts() -> None:
    value = new_ulid(NOW, random.Random(1))

    assert len(value) == 26
    assert ULID.validate_python(value) == value


def test_ulids_sort_by_time() -> None:
    rng = random.Random(1)
    values = [new_ulid(NOW + timedelta(milliseconds=ms), rng) for ms in (0, 1, 1000, 86_400_000)]

    assert values == sorted(values)


def test_same_seed_same_ulid() -> None:
    assert new_ulid(NOW, random.Random(7)) == new_ulid(NOW, random.Random(7))
    assert new_ulid(NOW, random.Random(7)) != new_ulid(NOW, random.Random(8))


def test_known_timestamp_prefix() -> None:
    # Millisecond 1 after the epoch: the ten timestamp digits are "0000000001".
    value = new_ulid(datetime(1970, 1, 1, 0, 0, 0, 1000, tzinfo=UTC), random.Random(0))

    assert value[:10] == "0000000001"


def test_timestamp_before_epoch_is_rejected() -> None:
    with pytest.raises(ValueError, match="ULID range"):
        new_ulid(datetime(1969, 12, 31, tzinfo=UTC), random.Random(0))
