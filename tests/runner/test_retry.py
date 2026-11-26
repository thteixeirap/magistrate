"""Retry policy: what is retried and how long to wait (design D7)."""

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.runner.retry import RetryPolicy
from magistrate_contracts import CaseOutcome, Executed, InfraFailure, ProtocolViolation


@given(attempt=st.integers(min_value=1, max_value=60), seed=st.integers())
def test_delay_is_within_the_capped_exponential_ceiling(attempt: int, seed: int) -> None:
    delay = RetryPolicy(retries=5).delay(attempt, random.Random(seed))

    assert 0 <= delay <= min(30, 2 ** (attempt - 1))


def test_ceilings_double_up_to_the_cap() -> None:
    policy = RetryPolicy(retries=10)

    assert [policy.ceiling(n) for n in range(1, 8)] == [1, 2, 4, 8, 16, 30, 30]


def test_attempts_are_one_based() -> None:
    with pytest.raises(ValueError, match="1-based"):
        RetryPolicy(retries=1).ceiling(0)


def test_only_infrastructure_failures_are_retried() -> None:
    policy = RetryPolicy(retries=2)

    assert policy.should_retry(InfraFailure("exit 1", exit_code=1), attempt=1)
    assert not policy.should_retry(ProtocolViolation("bad json"), attempt=1)
    assert not policy.should_retry(Executed(CaseOutcome(case_id="c1")), attempt=1)


def test_retries_stop_after_the_last_attempt() -> None:
    policy = RetryPolicy(retries=2)
    failure = InfraFailure("exit 1", exit_code=1)

    assert policy.max_attempts == 3
    assert policy.should_retry(failure, attempt=2)
    assert not policy.should_retry(failure, attempt=3)
    assert not RetryPolicy(retries=0).should_retry(failure, attempt=1)
